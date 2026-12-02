"""Conectar la cuenta de Instagram de un negocio.

Dos métodos (el negocio elige en el panel):
- **Instagram Login**: entra a Instagram y autoriza (integración/instagram.py).
- **Facebook Login**: autoriza con Facebook y elige la Página de Facebook cuya cuenta de
  Instagram quiere conectar, sin entrar a Instagram (integraciones/facebook.py).

En los dos casos el "state" (un texto aleatorio de un solo uso, guardado 10 minutos en
Redis) es la prueba de que quien vuelve es el mismo negocio que empezó: el callback de Meta
llega sin sesión. Y en los dos casos la cuenta queda como una instancia del canal Instagram
con el token cifrado y `settings.ig_user_id` (por ahí llegan los webhooks).
"""

import json
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import decrypt, encrypt
from app.db.session import SessionFactory, tenant_session
from app.integrations.facebook import FacebookClient, unified_authorize_url
from app.integrations.instagram import InstagramClient, authorize_url
from app.models import ChannelInstance
from app.models.enums import Channel, ChannelProvider, InstanceStatus, MembershipRole
from app.services import audit
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)
from app.services.numbers import MAX_NUMBERS_PER_TENANT

logger = logging.getLogger(__name__)

# El state vive 10 minutos: lo que tarde alguien en autorizar en Instagram o Facebook.
STATE_PREFIX = "saint:ig-state:"
STATE_TTL_SECONDS = 600


@dataclass(frozen=True)
class AccountInfo:
    id: uuid.UUID
    username: str | None  # "@usuario"
    status: InstanceStatus
    connected_at: datetime | None
    token_expires_at: datetime | None
    connect_method: str  # instagram | facebook


def require_manage(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite gestionar Instagram")


def _state_key(state: str) -> str:
    return f"{STATE_PREFIX}{state}"


def _expires_at(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def info(row: ChannelInstance) -> AccountInfo:
    settings = row.settings or {}
    return AccountInfo(
        id=row.id,
        username=row.display_identifier,
        status=row.status,
        connected_at=row.last_connected_at,
        token_expires_at=_expires_at(settings.get("token_expires_at")),
        connect_method=settings.get("connect_method", "instagram"),
    )


def username_of(username: str | None) -> str | None:
    if not username:
        return None
    return username if username.startswith("@") else f"@{username}"


async def save_account(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    ig_user_id: str,
    username: str | None,
    token: str,
    expires_at: datetime | None,
    connect_method: str,
    page_id: str | None = None,
) -> ChannelInstance:
    """Crea o actualiza la cuenta de Instagram del negocio y lo deja en la auditoría.

    La usan los dos métodos. `page_id` solo va con Facebook Login.
    """
    existing = await session.scalar(
        select(ChannelInstance).where(
            ChannelInstance.channel == Channel.INSTAGRAM,
            ChannelInstance.deleted_at.is_(None),
            ChannelInstance.settings["ig_user_id"].astext == ig_user_id,
        )
    )
    extra: dict[str, object] = {
        "ig_user_id": ig_user_id,
        "connect_method": connect_method,
        "token_expires_at": expires_at.isoformat() if expires_at else None,
    }
    if page_id:
        extra["page_id"] = page_id
    now = datetime.now(UTC)
    if existing is None:
        count = await session.scalar(
            select(func.count())
            .select_from(ChannelInstance)
            .where(ChannelInstance.deleted_at.is_(None))
        )
        if count >= MAX_NUMBERS_PER_TENANT:
            raise ConflictError(f"Un negocio puede tener hasta {MAX_NUMBERS_PER_TENANT} canales")
        instance = ChannelInstance(
            tenant_id=tenant_id,
            public_id=secrets.token_urlsafe(18),
            channel=Channel.INSTAGRAM,
            provider=ChannelProvider.META_CLOUD,
            display_identifier=username_of(username),
            status=InstanceStatus.OPEN,
            instance_token_encrypted=encrypt(token),
            settings=extra,
            last_connected_at=now,
        )
        session.add(instance)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise ConflictError(
                "Esta cuenta de Instagram ya está conectada en otro negocio."
            ) from exc
    else:
        instance = existing
        instance.display_identifier = username_of(username) or instance.display_identifier
        instance.status = InstanceStatus.OPEN
        instance.instance_token_encrypted = encrypt(token)
        instance.settings = {**(instance.settings or {}), **extra}
        instance.last_connected_at = now
    audit.record(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="instagram.connect",
        entity_type="channel_instance",
        entity_id=instance.id,
        diff={"username": username, "method": connect_method},
    )
    return instance


# --- Instagram Login ---------------------------------------------------------------


async def start_connect(member: Member, redis: Redis, *, settings: Settings | None = None) -> str:
    """Devuelve la dirección de Meta/Instagram a la que hay que mandar al negocio."""
    require_manage(member)
    settings = settings or get_settings()
    if not settings.instagram_configured:
        raise InvalidInputError(
            "Instagram no está configurado: faltan INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET "
            "o META_VERIFY_TOKEN (o META_APP_ID y META_APP_SECRET)"
        )
    state = await save_state(redis, member)
    if settings.unified_login_configured:
        return unified_authorize_url(
            settings.meta_app_id,
            settings.meta_redirect_uri,
            settings.meta_login_config_id,
            state,
            settings.meta_graph_version,
        )
    return authorize_url(settings.ig_app_id, settings.meta_redirect_uri, state)


async def save_state(redis: Redis, member: Member) -> str:
    state = secrets.token_urlsafe(24)
    payload = json.dumps({"tenant_id": str(member.tenant_id), "user_id": str(member.user_id)})
    await redis.set(_state_key(state), payload, ex=STATE_TTL_SECONDS)
    return state


async def consume_state(redis: Redis, state: str | None) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Lee y borra el state (un solo uso). None si no existe o venció."""
    if not state:
        return None
    key = _state_key(state)
    raw = await redis.get(key)
    if not raw:
        return None
    await redis.delete(key)
    try:
        data = json.loads(raw)
        return uuid.UUID(data["tenant_id"]), uuid.UUID(data["user_id"])
    except (ValueError, KeyError, TypeError):
        return None


async def complete_connect(
    ig: InstagramClient,
    redis: Redis,
    *,
    code: str,
    state: str | None,
    settings: Settings | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> tuple[uuid.UUID, AccountInfo]:
    """Termina la autorización de Instagram Login y guarda la cuenta.

    Devuelve (negocio, cuenta) para que la ruta pueda avisar al panel.
    """
    settings = settings or get_settings()
    consumed = await consume_state(redis, state)
    if consumed is None:
        raise InvalidInputError("La autorización venció o no es válida. Intenta de nuevo.")
    tenant_id, user_id = consumed

    short = await ig.exchange_code(code, settings.meta_redirect_uri)
    token = await ig.long_lived_token(short.access_token)
    account = await ig.me(token.access_token)
    # Se suscribe antes de guardar: si Meta falla, no queda una cuenta a medias.
    await ig.subscribe(token.access_token)

    expires_at = datetime.now(UTC) + timedelta(seconds=token.expires_in)
    async with tenant_session(tenant_id, user_id, factory=factory) as session:
        instance = await save_account(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            ig_user_id=account.user_id,
            username=account.username,
            token=token.access_token,
            expires_at=expires_at,
            connect_method="instagram",
        )
        return tenant_id, info(instance)


async def complete_unified_connect(
    fb: FacebookClient,
    redis: Redis,
    *,
    code: str,
    state: str | None,
    settings: Settings | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> tuple[uuid.UUID, AccountInfo]:
    """Termina la autorización de Inicio de sesión unificado (SUAT) y guarda la cuenta."""
    settings = settings or get_settings()
    consumed = await consume_state(redis, state)
    if consumed is None:
        raise InvalidInputError("La autorización venció o no es válida. Intenta de nuevo.")
    tenant_id, user_id = consumed

    token = await fb.exchange_code(code, settings.meta_redirect_uri)
    accounts = await fb.assigned_instagram_accounts(token)
    if not accounts:
        raise InvalidInputError(
            "No se encontró ninguna cuenta de Instagram asignada. "
            "Revisa que sea cuenta profesional y esté seleccionada al autorizar."
        )
    account = accounts[0]
    await fb.subscribe_instagram(account.ig_user_id, token)

    async with tenant_session(tenant_id, user_id, factory=factory) as session:
        instance = await save_account(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            ig_user_id=account.ig_user_id,
            username=account.username,
            token=token,
            expires_at=None,  # SUAT no caduca
            connect_method="unified",
        )
        return tenant_id, info(instance)


# --- Listar y desconectar ----------------------------------------------------------


async def _tell_meta_to_stop(row: ChannelInstance, ig: InstagramClient) -> None:
    """Avisa a Meta que ya no mande los mensajes de esa cuenta (mejor esfuerzo).

    Con Instagram Login se desuscribe la cuenta; con Facebook Login, la Página;
    con Inicio de sesión unificado, la cuenta de Instagram en graph.facebook.com.
    """
    token = decrypt(row.instance_token_encrypted)
    method = (row.settings or {}).get("connect_method", "instagram")
    page_id = (row.settings or {}).get("page_id")
    ig_user_id = (row.settings or {}).get("ig_user_id")
    try:
        if method == "facebook" and page_id:
            async with FacebookClient.from_settings() as fb:
                await fb.unsubscribe_page(str(page_id), token)
        elif method == "unified" and ig_user_id:
            async with FacebookClient.from_settings() as fb:
                await fb.unsubscribe_instagram(str(ig_user_id), token)
        else:
            await ig.unsubscribe(token)
    except Exception:  # noqa: BLE001 — el token pudo vencer; igual se desconecta aquí
        logger.warning("No se pudo avisar a Meta al desconectar %s", row.id)


async def list_accounts(
    member: Member, *, factory: async_sessionmaker[AsyncSession] = SessionFactory
) -> list[AccountInfo]:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        rows = await session.scalars(
            select(ChannelInstance)
            .where(
                ChannelInstance.channel == Channel.INSTAGRAM,
                ChannelInstance.deleted_at.is_(None),
            )
            .order_by(ChannelInstance.created_at)
        )
        return [info(r) for r in rows]


async def disconnect(
    member: Member,
    ig: InstagramClient,
    instance_id: uuid.UUID,
    *,
    ip: str | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> None:
    """Desconecta la cuenta de Instagram y borra el token (solo el dueño)."""
    if member.role is not MembershipRole.OWNER:
        raise PermissionDeniedError("Solo el dueño puede desconectar Instagram")
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        snapshot = await session.scalar(
            select(ChannelInstance).where(
                ChannelInstance.id == instance_id,
                ChannelInstance.channel == Channel.INSTAGRAM,
                ChannelInstance.deleted_at.is_(None),
            )
        )
        if snapshot is None:
            raise NotFoundError
    if snapshot.instance_token_encrypted is not None:
        await _tell_meta_to_stop(snapshot, ig)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        row = await session.scalar(
            select(ChannelInstance)
            .where(
                ChannelInstance.id == instance_id,
                ChannelInstance.channel == Channel.INSTAGRAM,
                ChannelInstance.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if row is None:
            return
        row.status = InstanceStatus.CLOSE
        row.status_changed_at = datetime.now(UTC)
        row.deleted_at = func.now()
        row.instance_token_encrypted = None
        audit.record(
            session,
            tenant_id=member.tenant_id,
            actor_user_id=member.user_id,
            action="instagram.disconnect",
            entity_type="channel_instance",
            entity_id=row.id,
            diff={"username": row.display_identifier},
            ip=ip,
        )


# --- Renovación del token -----------------------------------------------------------

# El token de Instagram Login dura ~60 días; se renueva cuando le quedan menos de estos.
TOKEN_REFRESH_MARGIN = timedelta(days=10)


async def refresh_due_tokens(
    ig: InstagramClient,
    *,
    within: timedelta = TOKEN_REFRESH_MARGIN,
    limit: int = 100,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> list[uuid.UUID]:
    """Renueva los tokens de Instagram que están por vencer. Devuelve los negocios tocados.

    Los que no se pueden renovar (token vencido o revocado) pasan a 'close', para que el
    panel avise que hay que volver a conectar la cuenta.
    """
    async with factory() as session, session.begin():
        rows = (
            await session.execute(
                text(
                    "SELECT id, tenant_id FROM instagram_tokens_to_refresh("
                    "make_interval(days => :days), :limit)"
                ),
                {"days": within.days, "limit": limit},
            )
        ).all()
    touched: list[uuid.UUID] = []
    for instance_id, tenant_id in rows:
        async with tenant_session(tenant_id, factory=factory) as session:
            row = await session.get(ChannelInstance, instance_id)
            if row is None or row.instance_token_encrypted is None:
                continue
            current_token = decrypt(row.instance_token_encrypted)
        try:
            renewed = await ig.refresh_token(current_token)
        except Exception:  # noqa: BLE001 — vencido o revocado: hay que reconectar
            renewed = None
            logger.warning("No se pudo renovar el token de Instagram %s", instance_id)
        async with tenant_session(tenant_id, factory=factory) as session:
            row = await session.get(ChannelInstance, instance_id, with_for_update=True)
            if row is None:
                continue
            if renewed is None:
                row.status = InstanceStatus.CLOSE
                row.status_changed_at = datetime.now(UTC)
            else:
                expires_at = datetime.now(UTC) + timedelta(seconds=renewed.expires_in)
                row.instance_token_encrypted = encrypt(renewed.access_token)
                row.settings = {
                    **(row.settings or {}),
                    "token_expires_at": expires_at.isoformat(),
                }
            touched.append(tenant_id)
    return touched
