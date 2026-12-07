"""Rutas del Panel Superadmin: /admin/... (solo personal con is_platform_admin=True)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.api.auth import Factory, current_claims
from app.core.auth_tokens import AccessClaims
from app.models import User
from app.models.enums import SubscriptionStatus
from app.services import admin, auth, members

router = APIRouter(prefix="/admin", tags=["superadmin"])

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


class AdminTenantOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    business_type: str | None
    country_code: str
    timezone: str
    is_active: bool
    subscription_status: str
    effective_status: str
    bot_allowed: bool
    plan: str | None
    trial_ends_at: datetime | None
    paid_until: datetime | None
    days_left: int | None
    demo_ai_limit: int
    ai_replies_total: int
    whatsapp_connected: int
    instagram_connected: int
    owner_name: str | None
    owner_email: str | None
    admin_notes: str | None
    created_at: datetime


class AdminTenantUpdateIn(BaseModel):
    subscription_status: SubscriptionStatus
    plan: str | None = Field(default=None, max_length=60)
    trial_ends_at: datetime | None = None
    paid_until: datetime | None = None
    demo_ai_limit: int = Field(default=150, ge=0, le=100_000)
    is_active: bool = True
    admin_notes: str | None = Field(default=None, max_length=1000)


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_platform_admin: bool
    last_login_at: datetime | None
    created_at: datetime
    tenant_names: str


class ResetPasswordOut(BaseModel):
    email: str
    temporary_password: str


class AddSuperadminIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)


class AddSuperadminOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    created: bool
    temporary_password: str | None = None


class SetAdminIn(BaseModel):
    is_platform_admin: bool


def _tenant_out(row: admin.AdminTenantRow) -> AdminTenantOut:
    return AdminTenantOut(
        id=row.id,
        name=row.name,
        slug=row.slug,
        business_type=row.business_type,
        country_code=row.country_code,
        timezone=row.timezone,
        is_active=row.is_active,
        subscription_status=row.subscription_status.value,
        effective_status=row.effective_status.value,
        bot_allowed=row.bot_allowed,
        plan=row.plan,
        trial_ends_at=row.trial_ends_at,
        paid_until=row.paid_until,
        days_left=row.days_left,
        demo_ai_limit=row.demo_ai_limit,
        ai_replies_total=row.ai_replies_total,
        whatsapp_connected=row.whatsapp_connected,
        instagram_connected=row.instagram_connected,
        owner_name=row.owner_name,
        owner_email=row.owner_email,
        admin_notes=row.admin_notes,
        created_at=row.created_at,
    )


@router.get("/tenants", response_model=list[AdminTenantOut])
async def list_tenants(_admin: Admin, factory: Factory) -> list[AdminTenantOut]:
    rows = await admin.list_tenants(factory=factory)
    return [_tenant_out(r) for r in rows]


@router.patch("/tenants/{tenant_id}", response_model=AdminTenantOut)
async def update_tenant(
    tenant_id: uuid.UUID,
    body: AdminTenantUpdateIn,
    _admin: Admin,
    factory: Factory,
) -> AdminTenantOut:
    try:
        row = await admin.update_tenant(
            tenant_id,
            subscription_status=body.subscription_status,
            plan=body.plan,
            trial_ends_at=body.trial_ends_at,
            paid_until=body.paid_until,
            demo_ai_limit=body.demo_ai_limit,
            is_active=body.is_active,
            admin_notes=body.admin_notes,
            factory=factory,
        )
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except members.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese negocio no existe") from exc
    return _tenant_out(row)


@router.get("/users", response_model=list[AdminUserOut])
async def list_users(
    _admin: Admin,
    factory: Factory,
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AdminUserOut]:
    rows = await admin.list_users(search=q, limit=limit, factory=factory)
    return [
        AdminUserOut(
            id=r.id,
            email=r.email,
            full_name=r.full_name,
            is_active=r.is_active,
            is_platform_admin=r.is_platform_admin,
            last_login_at=r.last_login_at,
            created_at=r.created_at,
            tenant_names=r.tenant_names,
        )
        for r in rows
    ]


@router.post("/users/{user_id}/reset-password", response_model=ResetPasswordOut)
async def reset_password(
    user_id: uuid.UUID, _admin: Admin, factory: Factory
) -> ResetPasswordOut:
    try:
        email, temp_password = await admin.reset_user_password(user_id, factory=factory)
    except members.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese usuario no existe") from exc
    return ResetPasswordOut(email=email, temporary_password=temp_password)


@router.post(
    "/users/superadmin",
    response_model=AddSuperadminOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_superadmin(
    body: AddSuperadminIn, _admin: Admin, factory: Factory
) -> AddSuperadminOut:
    try:
        res = await admin.add_superadmin(
            email=body.email, full_name=body.full_name, factory=factory
        )
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return AddSuperadminOut(
        user_id=res.user_id,
        email=res.email,
        full_name=res.full_name,
        created=res.created,
        temporary_password=res.temporary_password,
    )


@router.patch("/users/{user_id}/admin", status_code=status.HTTP_204_NO_CONTENT)
async def set_platform_admin(
    user_id: uuid.UUID, body: SetAdminIn, current_admin: Admin, factory: Factory
) -> Response:
    try:
        await admin.set_platform_admin(
            current_admin.id, user_id, body.is_platform_admin, factory=factory
        )
    except members.InvalidInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except members.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese usuario no existe") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
