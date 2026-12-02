"""Registro de un negocio nuevo desde un enlace de un solo uso (asistente de registro).

Nosotros generamos un enlace por cliente (`registration_links`). La persona lo abre, llena
el asistente y, al terminar, aquí se crean su cuenta y su negocio (dueña) y se abre la
sesión. El enlace queda usado.

Igual que las invitaciones, la base guarda solo la huella (SHA-256) del enlace, no el
enlace. Crear el negocio salta RLS (todavía no existe) con la función
`create_tenant_for_registration` de la migración 0008; después todo va con el negocio
activo y RLS.
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth_tokens import MIN_PASSWORD_LENGTH, REFRESH_TOKEN_DAYS, hash_password
from app.core.config import get_settings
from app.core.security import hash_secret, new_secret
from app.db.session import SessionFactory, set_request_context, tenant_session
from app.models import RegistrationLink, Tenant, User
from app.models.enums import SubscriptionStatus
from app.services import audit, hours
from app.services.auth import NewSession, open_session
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    PermissionDeniedError,
    can_edit_tenant,
)

Factory = async_sessionmaker[AsyncSession]

# Cuánto dura un enlace de registro antes de vencer.
LINK_DAYS = 30
NAME_MAX = 120
BUSINESS_TYPE_MAX = 80
DESCRIPTION_MAX = 500
LABEL_MAX = 60
DETAILS_MAX = 200
MAX_METHODS = 12

# Tipos de método de pago que ofrece el asistente (el "otro" es libre).
PAYMENT_KINDS = (
    "pago_movil",
    "transferencia",
    "zelle",
    "efectivo_usd",
    "efectivo_bs",
    "punto_venta",
    "binance",
    "paypal",
    "otro",
)
# Tipos de entrega/prestación que ofrece el asistente.
DELIVERY_KINDS = ("delivery", "retiro", "consumo", "otro")


class InvalidRegistrationLinkError(Exception):
    """El enlace no sirve: no existe, venció o ya se usó."""


class EmailAlreadyExistsError(Exception):
    """Ya hay una cuenta con ese correo: hay que iniciar sesión."""


@dataclass(frozen=True)
class RegistrationLinkInfo:
    id: uuid.UUID
    plan: str | None
    initial_status: SubscriptionStatus
    trial_days: int | None
    expires_at: datetime
    created_at: datetime
    used_at: datetime | None
    used_tenant_name: str | None = None


@dataclass(frozen=True)
class LinkPreview:
    plan: str | None


def _now() -> datetime:
    return datetime.now(UTC)


def slugify(name: str) -> str:
    """'Panadería La Espiga' -> 'panaderia-la-espiga' (sin acentos, en minúsculas)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60]


# --- Validaciones ---


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    local, at, domain = email.partition("@")
    if not (local and at and "." in domain) or " " in email or len(email) > 254:
        raise InvalidInputError("Ese correo no es válido")
    return email


def _clean_text(value: str | None, what: str, max_len: int, *, required: bool) -> str | None:
    text_value = " ".join((value or "").split())
    if not text_value:
        if required:
            raise InvalidInputError(f"Escribe {what}")
        return None
    if len(text_value) > max_len:
        raise InvalidInputError(f"{what.capitalize()} no puede pasar de {max_len} caracteres")
    return text_value


def _clean_coordinate(value: object, limit: float) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise InvalidInputError("La ubicación en el mapa no es válida") from exc
    if not -limit <= number <= limit:
        raise InvalidInputError("La ubicación en el mapa no es válida")
    return round(number, 7)


def _clean_location(location: dict | None) -> tuple[dict, str, str]:
    """Devuelve (location limpia, país de 2 letras, zona horaria)."""
    data = location or {}
    country = str(data.get("country_code") or "").strip().upper()
    if len(country) != 2 or not country.isascii() or not country.isalpha():
        raise InvalidInputError("Elige un país")
    timezone = str(data.get("timezone") or "").strip()
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidInputError("Elige una zona horaria válida") from exc
    clean = {
        "address": _clean_text(data.get("address"), "la dirección", 200, required=False),
        "city": _clean_text(data.get("city"), "la ciudad", 100, required=False),
        "state": _clean_text(data.get("state"), "el estado", 100, required=False),
        "lat": _clean_coordinate(data.get("lat"), 90),
        "lng": _clean_coordinate(data.get("lng"), 180),
        "place_id": _clean_text(data.get("place_id"), "el lugar", 300, required=False),
    }
    return clean, country, timezone


def _clean_hours(business_hours: dict | None) -> dict:
    """Valida el horario. Es obligatorio: al menos un día con un tramo."""
    data = business_hours or {}
    days = data.get("days") or {}
    if not any(ranges for ranges in days.values()):
        raise InvalidInputError("Marca al menos un día con su horario")
    return hours.validate(days, data.get("after_hours_message"))


def _clean_payment_methods(items: list | None) -> list[dict]:
    clean: list[dict] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip()
        if kind not in PAYMENT_KINDS:
            raise InvalidInputError("Método de pago no válido")
        label = _clean_text(item.get("label"), "el nombre del método", LABEL_MAX, required=False)
        details = _clean_text(
            item.get("details"), "los datos para pagar", DETAILS_MAX, required=False
        )
        clean.append({"kind": kind, "label": label, "details": details})
    if len(clean) > MAX_METHODS:
        raise InvalidInputError(f"No puedes poner más de {MAX_METHODS} métodos de pago")
    return clean


def _clean_delivery_methods(items: list | None) -> list[dict]:
    clean: list[dict] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip() or "otro"
        if kind not in DELIVERY_KINDS:
            kind = "otro"
        name = _clean_text(item.get("name"), "el nombre de la entrega", LABEL_MAX, required=True)
        details = _clean_text(item.get("details"), "las condiciones", DETAILS_MAX, required=False)
        cost = item.get("cost")
        if cost in ("", None):
            cost = None
        else:
            try:
                cost = float(cost)
            except (TypeError, ValueError) as exc:
                raise InvalidInputError("El costo de la entrega debe ser un número") from exc
            if cost < 0:
                raise InvalidInputError("El costo de la entrega no puede ser negativo")
        clean.append({"kind": kind, "name": name, "details": details, "cost": cost})
    if len(clean) > MAX_METHODS:
        raise InvalidInputError(f"No puedes poner más de {MAX_METHODS} formas de entrega")
    return clean


# --- Enlaces (lado admin) ---


def _link_info(link: RegistrationLink, tenant_name: str | None = None) -> RegistrationLinkInfo:
    return RegistrationLinkInfo(
        link.id,
        link.plan,
        link.initial_status,
        link.trial_days,
        link.expires_at,
        link.created_at,
        link.used_at,
        tenant_name,
    )


def link_url(token: str) -> str:
    # El token va después de '#': no viaja al servidor ni queda en los registros.
    return f"{get_settings().panel_url.rstrip('/')}/registro#{token}"


async def create_link(
    *,
    plan: str | None = None,
    initial_status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
    trial_days: int | None = None,
    created_by_user_id: uuid.UUID | None = None,
    expires_in_days: int = LINK_DAYS,
    factory: Factory = SessionFactory,
) -> tuple[RegistrationLinkInfo, str]:
    """Crea un enlace y devuelve (info, enlace con el token). El token se muestra una vez."""
    plan = _clean_text(plan, "el plan", 60, required=False)
    if initial_status is SubscriptionStatus.SUSPENDED:
        raise InvalidInputError("Un enlace de registro solo puede crear cuentas en demo o activas")
    if trial_days is not None and not 1 <= trial_days <= 365:
        raise InvalidInputError("Los días de demo deben estar entre 1 y 365")
    raw = new_secret()
    async with factory() as session, session.begin():
        link = RegistrationLink(
            token_hash=hash_secret(raw),
            plan=plan,
            initial_status=initial_status,
            trial_days=trial_days if initial_status is SubscriptionStatus.DEMO else None,
            created_by_user_id=created_by_user_id,
            expires_at=_now() + timedelta(days=expires_in_days),
        )
        session.add(link)
        await session.flush()
        await session.refresh(link)
        info = _link_info(link)
    return info, link_url(raw)


async def list_links(
    *, limit: int = 100, factory: Factory = SessionFactory
) -> list[RegistrationLinkInfo]:
    """Los enlaces creados, el más nuevo primero (con el negocio si ya se usó)."""
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT * FROM admin_list_registration_links(:lim)"),
                {"lim": min(max(limit, 1), 200)},
            )
        ).all()
        return [
            RegistrationLinkInfo(
                id=r.id,
                plan=r.plan,
                initial_status=SubscriptionStatus(r.initial_status),
                trial_days=r.trial_days,
                expires_at=r.expires_at,
                created_at=r.created_at,
                used_at=r.used_at,
                used_tenant_name=r.used_tenant_name,
            )
            for r in rows
        ]


async def revoke_link(link_id: uuid.UUID, *, factory: Factory = SessionFactory) -> None:
    """Anula un enlace que no se usó: vence en el acto."""
    async with factory() as session, session.begin():
        link = await session.scalar(
            select(RegistrationLink).where(RegistrationLink.id == link_id).with_for_update()
        )
        if link is None:
            raise InvalidRegistrationLinkError
        if link.used_at is None:
            link.expires_at = func.now()


async def preview_link(token: str, *, factory: Factory = SessionFactory) -> LinkPreview:
    """Lo que el panel ve al abrir el enlace, antes de registrarse."""
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT id, plan FROM open_registration_link(:h)"),
                {"h": hash_secret(token)},
            )
        ).first()
    if row is None:
        raise InvalidRegistrationLinkError
    return LinkPreview(row.plan)


# --- Registro (lado de la persona) ---


async def create_account(
    token: str | None = None,
    *,
    email: str,
    password: str,
    full_name: str,
    user_agent: str | None = None,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> NewSession:
    """Crea la cuenta (el usuario) desde el enlace y abre la sesión. Sin negocio todavía.

    Con `token`, se exige un enlace de registro válido y se marca usado. Sin `token`, es
    registro público (quien abra el formulario). El negocio se crea después, con los pasos.
    """
    email = _clean_email(email)
    name = _clean_text(full_name, "tu nombre", NAME_MAX, required=True)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidInputError(
            f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres"
        )

    async with factory() as session, session.begin():
        link = None
        if token:
            link = await session.scalar(
                select(RegistrationLink)
                .where(
                    RegistrationLink.token_hash == hash_secret(token),
                    RegistrationLink.used_at.is_(None),
                    RegistrationLink.expires_at > func.now(),
                )
                .with_for_update()
            )
            if link is None:
                raise InvalidRegistrationLinkError
        if await session.scalar(select(User.id).where(User.email == email)) is not None:
            raise EmailAlreadyExistsError

        user = User(email=email, full_name=name, password_hash=hash_password(password))
        session.add(user)
        await session.flush()
        if link is not None:
            link.used_at = func.now()
            link.used_by_user_id = user.id
        user.last_login_at = func.now()
        expires_at = _now() + timedelta(days=REFRESH_TOKEN_DAYS)
        raw = await open_session(session, user.id, expires_at, user_agent, ip)
    return NewSession(user, raw, expires_at)


async def create_business(
    user_id: uuid.UUID,
    *,
    business_name: str,
    business_type: str | None = None,
    description: str | None = None,
    factory: Factory = SessionFactory,
) -> uuid.UUID:
    """Crea el primer negocio del usuario (queda como dueño). Devuelve el id del negocio.

    - Si el usuario llegó por registro público, el negocio nace en Demo limitada
      (`default_demo_days` días y `default_demo_ai_limit` respuestas IA) y la cuenta solo
      puede crear 1 negocio propio.
    - Si llegó con un enlace creado desde Superadmin, hereda su `plan`, `initial_status`
      y `trial_days` y queda vinculado en `registration_links.used_tenant_id`.
    """
    business = _clean_text(business_name, "el nombre del negocio", NAME_MAX, required=True)
    business_type = _clean_text(
        business_type, "el tipo de negocio", BUSINESS_TYPE_MAX, required=False
    )
    description = _clean_text(description, "la descripción", DESCRIPTION_MAX, required=False)
    settings = get_settings()

    async with factory() as session, session.begin():
        user = await session.get(User, user_id)
        pending_link = await session.scalar(
            select(RegistrationLink)
            .where(
                RegistrationLink.used_by_user_id == user_id,
                RegistrationLink.used_tenant_id.is_(None),
            )
            .order_by(RegistrationLink.used_at.desc())
            .with_for_update()
        )
        owned_count = int(
            await session.scalar(
                text("SELECT count_user_owned_tenants(:u)"), {"u": str(user_id)}
            )
            or 0
        )
        if owned_count >= 1 and pending_link is None and not (user and user.is_platform_admin):
            raise ConflictError("Ya tienes un negocio creado en tu cuenta.")

        tenant_id = await session.scalar(
            text("SELECT create_tenant_for_registration(:u, :n, :s, :c, :t)"),
            {
                "u": str(user_id),
                "n": business,
                "s": slugify(business),
                "c": "VE",
                "t": "America/Caracas",
            },
        )
        # El negocio ya existe: se pone como activo para poder actualizarlo con RLS.
        await set_request_context(session, tenant_id, user_id)
        tenant = await session.get_one(Tenant, tenant_id)
        tenant.business_type = business_type
        tenant.description = description
        if pending_link is not None:
            pending_link.used_tenant_id = tenant_id
            tenant.plan = pending_link.plan
            tenant.subscription_status = pending_link.initial_status
            if pending_link.initial_status is SubscriptionStatus.DEMO:
                days = pending_link.trial_days or settings.default_demo_days
                tenant.trial_ends_at = _now() + timedelta(days=days)
                tenant.demo_ai_limit = settings.default_demo_ai_limit
        else:
            tenant.subscription_status = SubscriptionStatus.DEMO
            tenant.trial_ends_at = _now() + timedelta(days=settings.default_demo_days)
            tenant.demo_ai_limit = settings.default_demo_ai_limit
        audit.record(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            action="tenant.register",
            entity_type="tenant",
            entity_id=tenant_id,
            diff={"name": business, "status": tenant.subscription_status.value},
        )
    return tenant_id


async def save_location(
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    location: dict | None,
    member: Member | None = None,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> None:
    """Guarda la ubicación (dirección, ciudad, estado, país, coordenadas y zona horaria)."""
    if member is not None and not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite editar la ubicación del negocio")
    clean_location, country, timezone = _clean_location(location)
    if clean_location["lat"] is None or clean_location["lng"] is None:
        raise InvalidInputError("Marca la ubicación de tu negocio en el mapa")
    async with tenant_session(tenant_id, user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, tenant_id, with_for_update=True)
        tenant.location = clean_location
        tenant.country_code = country
        tenant.timezone = timezone
        audit.record(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            action="tenant.location",
            entity_type="tenant",
            entity_id=tenant_id,
            diff={"country_code": country, "timezone": timezone, "city": clean_location["city"]},
            ip=ip,
        )


async def save_commercial(
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    business_hours: dict | None,
    payment_methods: list | None,
    delivery_methods: list | None,
    member: Member | None = None,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> None:
    """Guarda el horario (obligatorio); pago y entrega solo si se envían."""
    if member is not None and not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite editar los datos comerciales")
    clean_hours = _clean_hours(business_hours)
    payments = _clean_payment_methods(payment_methods) if payment_methods is not None else None
    deliveries = _clean_delivery_methods(delivery_methods) if delivery_methods is not None else None
    async with tenant_session(tenant_id, user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, tenant_id, with_for_update=True)
        tenant.business_hours = clean_hours
        if payments is not None:
            tenant.payment_methods = payments
        if deliveries is not None:
            tenant.delivery_methods = deliveries
        audit.record(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            action="tenant.commercial",
            entity_type="tenant",
            entity_id=tenant_id,
            diff={"has_payments": payments is not None, "has_deliveries": deliveries is not None},
            ip=ip,
        )
