"""Rutas del negocio activo, sus miembros y sus invitaciones: /tenant/...

El negocio activo es el que la persona eligió al entrar (va en su pase de acceso).

- GET    /tenant                          datos del negocio y mi rol
- PATCH  /tenant                          cambiar nombre, país o zona horaria
- GET    /tenant/members                  quiénes tienen acceso y con qué rol
- PATCH  /tenant/members/{user_id}        cambiar el rol de alguien
- DELETE /tenant/members/{user_id}        quitarle el acceso (con mi propio id: salir)
- GET    /tenant/invitations              invitaciones sin usar
- POST   /tenant/invitations              invitar un correo con un rol -> enlace
- DELETE /tenant/invitations/{id}         anular una invitación

Qué puede hacer cada rol: ver services/members.py.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.api.auth import Factory, client_ip, current_member
from app.models.enums import MembershipRole
from app.services import members
from app.services.members import Member

router = APIRouter(prefix="/tenant", tags=["negocio y miembros"])

CurrentMember = Annotated[Member, Depends(current_member)]


# --- Lo que recibe y devuelve la API ---


class SubscriptionOut(BaseModel):
    effective_status: str
    subscription_status: str
    bot_allowed: bool
    plan: str | None = None
    trial_ends_at: datetime | None = None
    paid_until: datetime | None = None
    days_left: int | None = None
    ai_replies_used: int = 0
    demo_ai_limit: int = 150
    billing_contact_url: str | None = None


class TenantDetailOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    country_code: str
    timezone: str
    business_type: str | None = None
    description: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    payment_methods: list[dict] = Field(default_factory=list)
    delivery_methods: list[dict] = Field(default_factory=list)
    my_role: str
    # Lo que el panel puede mostrar u ocultar según el rol (la API lo vuelve a comprobar).
    can_edit: bool
    can_manage_members: bool
    subscription: SubscriptionOut | None = None


class TenantUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    country_code: str | None = Field(default=None, max_length=5)
    timezone: str | None = Field(default=None, max_length=64)
    business_type: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    payment_methods: list[dict] | None = None
    delivery_methods: list[dict] | None = None


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    joined_at: datetime
    last_login_at: datetime | None
    is_me: bool


class RoleIn(BaseModel):
    role: MembershipRole


class InvitationIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: MembershipRole = MembershipRole.AGENT


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    expires_at: datetime
    created_at: datetime
    expired: bool


class NewInvitationOut(InvitationOut):
    # El enlace se muestra solo esta vez: Saint guarda su huella, no el enlace.
    link: str


# --- Ayudantes ---


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, "No existe en este negocio")


SERVICE_ERRORS = (
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    members.NotFoundError,
)


def _detail(member: Member, tenant: members.TenantInfo) -> TenantDetailOut:
    sub = tenant.subscription
    return TenantDetailOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        country_code=tenant.country_code,
        timezone=tenant.timezone,
        business_type=tenant.business_type,
        description=tenant.description,
        address=tenant.address,
        city=tenant.city,
        state=tenant.state,
        payment_methods=tenant.payment_methods,
        delivery_methods=tenant.delivery_methods,
        my_role=member.role.value,
        can_edit=members.can_edit_tenant(member.role),
        can_manage_members=members.can_manage(member.role, MembershipRole.AGENT),
        subscription=(
            SubscriptionOut(
                effective_status=sub.effective_status.value,
                subscription_status=sub.subscription_status.value,
                bot_allowed=sub.bot_allowed,
                plan=sub.plan,
                trial_ends_at=sub.trial_ends_at,
                paid_until=sub.paid_until,
                days_left=sub.days_left,
                ai_replies_used=sub.ai_replies_used,
                demo_ai_limit=sub.demo_ai_limit,
                billing_contact_url=sub.billing_contact_url,
            )
            if sub is not None
            else None
        ),
    )


def _invitation_out(inv: members.InvitationInfo) -> dict:
    return {
        "id": inv.id,
        "email": inv.email,
        "role": inv.role.value,
        "expires_at": inv.expires_at,
        "created_at": inv.created_at,
        "expired": inv.expired,
    }


# --- Rutas ---


@router.get("", response_model=TenantDetailOut)
async def get_tenant(member: CurrentMember, factory: Factory) -> TenantDetailOut:
    return _detail(member, await members.get_tenant(member, factory=factory))


@router.patch("", response_model=TenantDetailOut)
async def update_tenant(
    body: TenantUpdateIn, member: CurrentMember, factory: Factory, request: Request
) -> TenantDetailOut:
    try:
        tenant = await members.update_tenant(
            member,
            name=body.name,
            country_code=body.country_code,
            timezone=body.timezone,
            business_type=body.business_type,
            description=body.description,
            address=body.address,
            city=body.city,
            state=body.state,
            payment_methods=body.payment_methods,
            delivery_methods=body.delivery_methods,
            ip=client_ip(request),
            factory=factory,
        )
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return _detail(member, tenant)


@router.get("/members", response_model=list[MemberOut])
async def list_members(member: CurrentMember, factory: Factory) -> list[MemberOut]:
    return [
        MemberOut(
            user_id=m.user_id,
            email=m.email,
            full_name=m.full_name,
            role=m.role.value,
            joined_at=m.joined_at,
            last_login_at=m.last_login_at,
            is_me=m.user_id == member.user_id,
        )
        for m in await members.list_members(member, factory=factory)
    ]


@router.patch("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def change_role(
    user_id: uuid.UUID, body: RoleIn, member: CurrentMember, factory: Factory, request: Request
) -> Response:
    try:
        await members.change_role(
            member, user_id, body.role, ip=client_ip(request), factory=factory
        )
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    user_id: uuid.UUID, member: CurrentMember, factory: Factory, request: Request
) -> Response:
    try:
        await members.remove_member(member, user_id, ip=client_ip(request), factory=factory)
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/invitations", response_model=list[InvitationOut])
async def list_invitations(member: CurrentMember, factory: Factory) -> list[InvitationOut]:
    try:
        rows = await members.list_invitations(member, factory=factory)
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return [InvitationOut(**_invitation_out(i)) for i in rows]


@router.post("/invitations", response_model=NewInvitationOut, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    body: InvitationIn, member: CurrentMember, factory: Factory, request: Request
) -> NewInvitationOut:
    try:
        invitation, token = await members.create_invitation(
            member, body.email, body.role, ip=client_ip(request), factory=factory
        )
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return NewInvitationOut(**_invitation_out(invitation), link=members.invitation_link(token))


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID, member: CurrentMember, factory: Factory, request: Request
) -> Response:
    try:
        await members.revoke_invitation(
            member, invitation_id, ip=client_ip(request), factory=factory
        )
    except SERVICE_ERRORS as exc:
        raise _http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
