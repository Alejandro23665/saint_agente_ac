"""Registro de un negocio nuevo desde un enlace, y los enlaces (pantalla de admin).

- POST   /auth/registration/preview        qué plan trae el enlace (antes de registrarse)
- POST   /auth/registration/register       crea la cuenta y el negocio, y entra
- GET    /admin/registration-links         los enlaces creados (solo personal de la plataforma)
- POST   /admin/registration-links         crear un enlace (el enlace se muestra una vez)
- DELETE /admin/registration-links/{id}    anular un enlace que no se usó

El enlace lleva el token después del '#' (`/registro#<token>`): no viaja al servidor ni
queda en los registros. La base guarda solo su huella (ver services/registration.py).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.api.auth import (
    SESSION_EXPIRED,
    Factory,
    SessionOut,
    _session_out,
    _set_refresh_cookie,
    client_ip,
    current_claims,
    current_member,
    get_redis,
)
from app.core.auth_tokens import AccessClaims
from app.core.rate_limit import enforce_rate_limit, redis_from
from app.models import User
from app.models.enums import SubscriptionStatus
from app.services import auth, members, registration
from app.services.members import Member

router = APIRouter(tags=["registro"])

INVALID_LINK = "Este enlace de registro ya no sirve. Pide uno nuevo."
EMAIL_EXISTS = "Ya tienes una cuenta con ese correo. Inicia sesión."
TOO_MANY = "Hubo muchos intentos seguidos. Vuelve a probar en unos minutos."
NOT_ADMIN = "Solo el personal de Saint puede ver esto."


async def current_platform_admin(
    claims: Annotated[AccessClaims, Depends(current_claims)], factory: Factory
) -> User:
    """Dependencia de las rutas de admin: exige ser personal de la plataforma."""
    user = await auth.get_active_user(claims.user_id, factory=factory)
    if user is None or not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_ADMIN)
    return user


Admin = Annotated[User, Depends(current_platform_admin)]


# --- Registro (la persona todavía no tiene sesión) ---


class RegistrationPreviewIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class RegistrationPreviewOut(BaseModel):
    plan: str | None


class AccountIn(BaseModel):
    # Con enlace de un solo uso va el token; sin él, es registro público.
    token: str | None = Field(default=None, min_length=20, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    full_name: str = Field(min_length=1, max_length=240)
    remember: bool = True


@router.post("/auth/registration/preview", response_model=RegistrationPreviewOut)
async def preview_registration(
    body: RegistrationPreviewIn, request: Request, factory: Factory
) -> RegistrationPreviewOut:
    await enforce_rate_limit(
        redis_from(request), scope="reg_preview", key=client_ip(request) or "unknown", limit=30
    )
    try:
        preview = await registration.preview_link(body.token, factory=factory)
    except registration.InvalidRegistrationLinkError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, INVALID_LINK) from exc
    return RegistrationPreviewOut(plan=preview.plan)


@router.post("/auth/registration/account", response_model=SessionOut)
async def create_account(
    body: AccountIn,
    request: Request,
    response: Response,
    factory: Factory,
    redis: Annotated[Redis, Depends(get_redis)],
) -> SessionOut:
    """Crea la cuenta (sin negocio todavía) y deja a la persona dentro."""
    ip = client_ip(request)
    limiter = auth.LoginLimiter(redis)
    signup_limiter = auth.SignupLimiter(redis)
    try:
        await limiter.check(body.email, ip)
        if body.token is None:
            await signup_limiter.check(ip)
        session = await registration.create_account(
            body.token,
            email=body.email,
            password=body.password,
            full_name=body.full_name,
            user_agent=request.headers.get("user-agent"),
            ip=ip,
            factory=factory,
        )
    except auth.TooManyAttemptsError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            TOO_MANY,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except registration.InvalidRegistrationLinkError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, INVALID_LINK) from exc
    except registration.EmailAlreadyExistsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_EXISTS) from exc
    except members.InvalidInputError as exc:
        await limiter.failed(body.email, ip)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await limiter.succeeded(body.email)
    if body.token is None:
        await signup_limiter.record(ip)

    _set_refresh_cookie(response, session, body.remember)
    return await _session_out(session.user, [], None)


# --- El negocio (asistente, ya con sesión) ---


class BusinessIn(BaseModel):
    business_name: str = Field(min_length=1, max_length=240)
    business_type: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class LocationIn(BaseModel):
    location: dict = Field(default_factory=dict)


class CommercialIn(BaseModel):
    business_hours: dict = Field(default_factory=dict)
    payment_methods: list | None = None
    delivery_methods: list | None = None


@router.post("/registration/business", response_model=SessionOut)
async def create_business(
    body: BusinessIn,
    claims: Annotated[AccessClaims, Depends(current_claims)],
    factory: Factory,
) -> SessionOut:
    """Crea el primer negocio del usuario (queda como dueño) y lo deja elegido."""
    user = await auth.get_active_user(claims.user_id, factory=factory)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_EXPIRED)
    try:
        tenant_id = await registration.create_business(
            claims.user_id,
            business_name=body.business_name,
            business_type=body.business_type,
            description=body.description,
            factory=factory,
        )
    except members.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    tenants = await auth.tenants_for(claims.user_id, factory=factory)
    active = next((t for t in tenants if t.id == tenant_id), None)
    return await _session_out(user, tenants, active)


@router.put("/registration/business/location", status_code=status.HTTP_204_NO_CONTENT)
async def save_location(
    body: LocationIn,
    member: Annotated[Member, Depends(current_member)],
    factory: Factory,
    request: Request,
) -> Response:
    try:
        await registration.save_location(
            member.user_id,
            member.tenant_id,
            location=body.location,
            member=member,
            ip=client_ip(request),
            factory=factory,
        )
    except members.PermissionDeniedError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/registration/business/commercial", status_code=status.HTTP_204_NO_CONTENT)
async def save_commercial(
    body: CommercialIn,
    member: Annotated[Member, Depends(current_member)],
    factory: Factory,
    request: Request,
) -> Response:
    try:
        await registration.save_commercial(
            member.user_id,
            member.tenant_id,
            business_hours=body.business_hours,
            payment_methods=body.payment_methods,
            delivery_methods=body.delivery_methods,
            member=member,
            ip=client_ip(request),
            factory=factory,
        )
    except members.PermissionDeniedError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Enlaces (lado admin) ---


class RegistrationLinkOut(BaseModel):
    id: uuid.UUID
    plan: str | None
    initial_status: str = "active"
    trial_days: int | None = None
    expires_at: datetime
    created_at: datetime
    used_at: datetime | None
    used_tenant_name: str | None


class NewRegistrationLinkOut(RegistrationLinkOut):
    link: str  # se muestra una sola vez


class CreateLinkIn(BaseModel):
    plan: str | None = Field(default=None, max_length=60)
    initial_status: SubscriptionStatus = SubscriptionStatus.ACTIVE
    trial_days: int | None = Field(default=None, ge=1, le=365)
    expires_in_days: int = Field(default=registration.LINK_DAYS, ge=1, le=365)


def _link_out(info: registration.RegistrationLinkInfo) -> RegistrationLinkOut:
    return RegistrationLinkOut(
        id=info.id,
        plan=info.plan,
        initial_status=info.initial_status.value,
        trial_days=info.trial_days,
        expires_at=info.expires_at,
        created_at=info.created_at,
        used_at=info.used_at,
        used_tenant_name=info.used_tenant_name,
    )


@router.get("/admin/registration-links", response_model=list[RegistrationLinkOut])
async def list_links(_admin: Admin, factory: Factory) -> list[RegistrationLinkOut]:
    return [_link_out(info) for info in await registration.list_links(factory=factory)]


@router.post(
    "/admin/registration-links",
    response_model=NewRegistrationLinkOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_link(body: CreateLinkIn, admin: Admin, factory: Factory) -> NewRegistrationLinkOut:
    try:
        info, link = await registration.create_link(
            plan=body.plan,
            initial_status=body.initial_status,
            trial_days=body.trial_days,
            created_by_user_id=admin.id,
            expires_in_days=body.expires_in_days,
            factory=factory,
        )
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return NewRegistrationLinkOut(**_link_out(info).model_dump(), link=link)


@router.delete("/admin/registration-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_link(link_id: uuid.UUID, _admin: Admin, factory: Factory) -> Response:
    try:
        await registration.revoke_link(link_id, factory=factory)
    except registration.InvalidRegistrationLinkError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese enlace no existe") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
