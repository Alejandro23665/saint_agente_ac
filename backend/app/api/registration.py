"""Registro público de cuenta y asistente inicial del negocio.

- POST /auth/registration/account       crea la cuenta (sin negocio todavía) y abre sesión
- POST /registration/business           crea el primer negocio del usuario
- PUT  /registration/business/location  guarda la ubicación del negocio
- PUT  /registration/business/commercial guarda horario, pagos y entregas
"""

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
from app.core.config import get_settings
from app.services import auth, members, registration
from app.services.members import Member

router = APIRouter(tags=["registro"])

EMAIL_EXISTS = "Ya tienes una cuenta con ese correo. Inicia sesión."
TOO_MANY = "Hubo muchos intentos seguidos. Vuelve a probar en unos minutos."


# --- Registro (la persona todavía no tiene sesión) ---


@router.get("/registration/trial")
async def trial_terms() -> dict[str, int]:
    """Límites públicos de la prueba que se asigna al crear el negocio."""
    settings = get_settings()
    return {"days": settings.default_demo_days, "replies": settings.default_demo_ai_limit}


class AccountIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    full_name: str = Field(min_length=1, max_length=240)
    remember: bool = True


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
        await signup_limiter.check(ip)
        session = await registration.create_account(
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
    except registration.EmailAlreadyExistsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_EXISTS) from exc
    except members.InvalidInputError as exc:
        await limiter.failed(body.email, ip)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await limiter.succeeded(body.email)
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
