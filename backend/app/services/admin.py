"""Servicios del Panel Superadmin (/admin): negocios, estados comerciales y usuarios.

Las lecturas y escrituras multi-tenant pasan por funciones SQL SECURITY DEFINER creadas
en la migración 0014, porque la conexión de la app (saint_app) tiene RLS forzado.
Solo las rutas protegidas por `current_platform_admin` llaman a este módulo.
"""

import secrets
import string
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth_tokens import hash_password
from app.db.session import SessionFactory
from app.models import User
from app.models.enums import SubscriptionStatus
from app.services import auth
from app.services.members import ConflictError, InvalidInputError, NotFoundError
from app.services.subscription import EffectiveSubscriptionStatus, compute_snapshot

Factory = async_sessionmaker[AsyncSession]

PLAN_MAX = 60
NOTES_MAX = 1000
MAX_DEMO_LIMIT = 100_000
TEMP_PASSWORD_ALPHABET = string.ascii_letters + string.digits


@dataclass(frozen=True)
class AdminTenantRow:
    id: uuid.UUID
    name: str
    slug: str
    business_type: str | None
    country_code: str
    timezone: str
    is_active: bool
    subscription_status: SubscriptionStatus
    effective_status: EffectiveSubscriptionStatus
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


@dataclass(frozen=True)
class AdminUserRow:
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_platform_admin: bool
    last_login_at: datetime | None
    created_at: datetime
    tenant_names: str


async def list_tenants(*, factory: Factory = SessionFactory) -> list[AdminTenantRow]:
    """Todos los negocios no borrados con su estado comercial efectivo y métricas clave."""
    now = datetime.now(UTC)
    async with factory() as session:
        rows = (await session.execute(text("SELECT * FROM admin_list_tenants()"))).all()

    result: list[AdminTenantRow] = []
    for r in rows:
        sub_status = SubscriptionStatus(r.subscription_status)
        snap = compute_snapshot(
            is_active=bool(r.is_active),
            subscription_status=sub_status,
            plan=r.plan,
            trial_ends_at=r.trial_ends_at,
            paid_until=r.paid_until,
            demo_ai_limit=int(r.demo_ai_limit),
            ai_replies_used=int(r.ai_replies_total or 0),
            now=now,
        )
        result.append(
            AdminTenantRow(
                id=r.id,
                name=r.name,
                slug=r.slug,
                business_type=r.business_type,
                country_code=r.country_code,
                timezone=r.timezone,
                is_active=bool(r.is_active),
                subscription_status=sub_status,
                effective_status=snap.effective_status,
                bot_allowed=snap.bot_allowed,
                plan=r.plan,
                trial_ends_at=r.trial_ends_at,
                paid_until=r.paid_until,
                days_left=snap.days_left,
                demo_ai_limit=int(r.demo_ai_limit),
                ai_replies_total=int(r.ai_replies_total or 0),
                whatsapp_connected=int(r.whatsapp_connected or 0),
                instagram_connected=int(r.instagram_connected or 0),
                owner_name=r.owner_name,
                owner_email=r.owner_email,
                admin_notes=r.admin_notes,
                created_at=r.created_at,
            )
        )
    return result


async def update_tenant(
    tenant_id: uuid.UUID,
    *,
    subscription_status: SubscriptionStatus,
    plan: str | None = None,
    trial_ends_at: datetime | None = None,
    paid_until: datetime | None = None,
    demo_ai_limit: int = 150,
    is_active: bool = True,
    admin_notes: str | None = None,
    factory: Factory = SessionFactory,
) -> AdminTenantRow:
    """Actualiza el estado comercial, plan, vigencia y bloqueo de un negocio."""
    clean_plan = " ".join((plan or "").split()) or None
    if clean_plan and len(clean_plan) > PLAN_MAX:
        raise InvalidInputError(f"El plan no puede superar {PLAN_MAX} caracteres")
    clean_notes = (admin_notes or "").strip() or None
    if clean_notes and len(clean_notes) > NOTES_MAX:
        raise InvalidInputError(f"Las notas no pueden superar {NOTES_MAX} caracteres")
    if not 0 <= demo_ai_limit <= MAX_DEMO_LIMIT:
        raise InvalidInputError(f"El límite de respuestas IA debe estar entre 0 y {MAX_DEMO_LIMIT}")

    async with factory() as session, session.begin():
        updated = await session.scalar(
            text(
                "SELECT admin_update_tenant("
                ":tid, CAST(:status AS subscription_status), :plan, "
                ":trial_ends_at, :paid_until, :demo_ai_limit, :is_active, :notes)"
            ),
            {
                "tid": str(tenant_id),
                "status": subscription_status.value,
                "plan": clean_plan,
                "trial_ends_at": trial_ends_at,
                "paid_until": paid_until,
                "demo_ai_limit": demo_ai_limit,
                "is_active": is_active,
                "notes": clean_notes,
            },
        )
    if not updated:
        raise NotFoundError

    for row in await list_tenants(factory=factory):
        if row.id == tenant_id:
            return row
    raise NotFoundError


async def list_users(
    *, search: str | None = None, limit: int = 100, factory: Factory = SessionFactory
) -> list[AdminUserRow]:
    clean = (search or "").strip() or None
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT * FROM admin_list_users(:q, :lim)"),
                {"q": clean, "lim": min(max(limit, 1), 200)},
            )
        ).all()
    return [
        AdminUserRow(
            id=r.id,
            email=r.email,
            full_name=r.full_name,
            is_active=bool(r.is_active),
            is_platform_admin=bool(r.is_platform_admin),
            last_login_at=r.last_login_at,
            created_at=r.created_at,
            tenant_names=r.tenant_names or "",
        )
        for r in rows
    ]


async def reset_user_password(
    user_id: uuid.UUID, *, factory: Factory = SessionFactory
) -> tuple[str, str]:
    """Asigna una contraseña temporal segura al usuario y cierra todas sus sesiones.

    Devuelve (correo, contraseña_temporal) para entregarla por canal seguro.
    """
    temp_password = "".join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(14))
    async with factory() as session, session.begin():
        user = await session.scalar(
            select(User).where(User.id == user_id, User.deleted_at.is_(None)).with_for_update()
        )
        if user is None:
            raise NotFoundError
        user.password_hash = hash_password(temp_password)
        email = user.email
    await auth.revoke_all(user_id, factory=factory)
    return email, temp_password


@dataclass(frozen=True)
class SuperadminResult:
    user_id: uuid.UUID
    email: str
    full_name: str
    created: bool
    temporary_password: str | None


async def add_superadmin(
    *,
    email: str,
    full_name: str,
    factory: Factory = SessionFactory,
) -> SuperadminResult:
    """Crea un nuevo Superadmin con clave temporal, o promueve un correo existente."""
    clean_email = email.strip().lower()
    local, at, domain = clean_email.partition("@")
    if not (local and at and "." in domain) or " " in clean_email or len(clean_email) > 254:
        raise InvalidInputError("Escribe un correo electrónico válido")
    clean_name = " ".join(full_name.split())
    if not clean_name or len(clean_name) > 120:
        raise InvalidInputError("Escribe el nombre del Superadmin (máx. 120 caracteres)")

    async with factory() as session, session.begin():
        existing = await session.scalar(
            select(User).where(User.email == clean_email).with_for_update()
        )
        if existing is not None:
            if existing.deleted_at is not None or not existing.is_active:
                raise ConflictError("Esa cuenta está desactivada o eliminada")
            existing.is_platform_admin = True
            return SuperadminResult(
                user_id=existing.id,
                email=existing.email,
                full_name=existing.full_name,
                created=False,
                temporary_password=None,
            )
        temp_password = "".join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(14))
        user = User(
            email=clean_email,
            full_name=clean_name,
            password_hash=hash_password(temp_password),
            is_platform_admin=True,
        )
        session.add(user)
        await session.flush()
        return SuperadminResult(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            created=True,
            temporary_password=temp_password,
        )


async def set_platform_admin(
    actor_user_id: uuid.UUID,
    target_user_id: uuid.UUID,
    is_platform_admin: bool,
    *,
    factory: Factory = SessionFactory,
) -> None:
    """Activa o quita el permiso de Superadmin a un usuario (nunca a uno mismo ni al último)."""
    if actor_user_id == target_user_id and not is_platform_admin:
        raise InvalidInputError("No puedes quitarte tu propio permiso de Superadmin")
    async with factory() as session, session.begin():
        user = await session.scalar(
            select(User)
            .where(User.id == target_user_id, User.deleted_at.is_(None))
            .with_for_update()
        )
        if user is None:
            raise NotFoundError
        if user.is_platform_admin == is_platform_admin:
            return
        if not is_platform_admin:
            total_admins = int(
                await session.scalar(
                    select(func.count())
                    .select_from(User)
                    .where(
                        User.is_platform_admin.is_(True),
                        User.is_active.is_(True),
                        User.deleted_at.is_(None),
                    )
                )
                or 0
            )
            if total_admins <= 1:
                raise ConflictError("La plataforma debe conservar al menos un Superadmin activo")
        user.is_platform_admin = is_platform_admin
