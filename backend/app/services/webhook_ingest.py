"""Recibir un aviso (webhook) de Evolution y guardarlo tal cual en webhook_events.

Aquí NO se procesa el mensaje: solo se comprueba que el aviso es auténtico y se guarda.
Así respondemos a Evolution en milisegundos y nunca perdemos un aviso aunque el resto
del sistema esté lento o caído. El procesamiento llega en los bloques 3.5 y 3.6.
"""

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import verify_secret
from app.db.session import SessionFactory, tenant_session
from app.models import ChannelInstance, WebhookEvent
from app.models.enums import WebhookEventStatus

logger = logging.getLogger(__name__)

# Eventos que pedimos a Evolution (en el formato con que llegan en el campo "event").
HANDLED_EVENTS = frozenset(
    {"messages.upsert", "messages.update", "send.message", "connection.update", "qrcode.updated"}
)

# Campos que nunca guardamos aunque Evolution los mande (credenciales).
SENSITIVE_KEYS = ("apikey",)


class UnknownInstanceError(Exception):
    """El public_id de la URL no corresponde a ningún número activo."""


class InvalidSecretError(Exception):
    """Falta la cabecera secreta o no coincide."""


@dataclass(frozen=True)
class StoredEvent:
    event_id: uuid.UUID | None  # None si era un duplicado
    tenant_id: uuid.UUID
    event_type: str
    status: WebhookEventStatus
    duplicate: bool


async def resolve_instance(
    public_id: str, factory: async_sessionmaker[AsyncSession] = SessionFactory
) -> tuple[uuid.UUID, uuid.UUID]:
    """Busca el número por su public_id y devuelve (channel_instance_id, tenant_id).

    Todavía no sabemos de qué negocio es el aviso, así que no podemos abrir una sesión
    de negocio (RLS no nos dejaría ver nada). Por eso usamos la función de la base
    resolve_channel_instance, que solo responde esta pregunta concreta.
    """
    async with factory() as session, session.begin():
        row = (
            await session.execute(
                text("SELECT id, tenant_id FROM resolve_channel_instance(:public_id)"),
                {"public_id": public_id},
            )
        ).first()
    if row is None:
        raise UnknownInstanceError(public_id)
    return row.id, row.tenant_id


def extract_external_id(event_type: str, data: Any) -> str | None:
    """Identificador del evento según Evolution, para detectar reintentos repetidos.

    - messages.upsert y send.message: el id del mensaje de WhatsApp (data.key.id).
    - messages.update: el id del mensaje más el estado nuevo, porque un mismo mensaje
      recibe varios avisos (entregado, leído...) y todos son distintos.
    - connection.update y qrcode.updated: no traen id; se guardan todos.
    """
    if not isinstance(data, dict):
        return None
    if event_type in ("messages.upsert", "send.message"):
        key = data.get("key")
        message_id = key.get("id") if isinstance(key, dict) else None
        return str(message_id) if message_id else None
    if event_type == "messages.update":
        message_id = data.get("keyId")
        status = data.get("status")
        return f"{message_id}:{status}" if message_id else None
    return None


def clean_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k not in SENSITIVE_KEYS}


async def store_webhook_event(
    public_id: str,
    secret: str | None,
    payload: dict[str, Any],
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> StoredEvent:
    """Valida el secreto y guarda el aviso. Lanza UnknownInstanceError o InvalidSecretError."""
    instance_id, tenant_id = await resolve_instance(public_id, factory)
    event_type = str(payload.get("event", ""))
    external_id = extract_external_id(event_type, payload.get("data"))
    status = (
        WebhookEventStatus.PENDING if event_type in HANDLED_EVENTS else WebhookEventStatus.IGNORED
    )

    async with tenant_session(tenant_id, factory=factory) as session:
        secret_hash = await session.scalar(
            select(ChannelInstance.webhook_secret_hash).where(ChannelInstance.id == instance_id)
        )
        if not secret or not secret_hash or not verify_secret(secret, secret_hash):
            raise InvalidSecretError(public_id)

        # ON CONFLICT DO NOTHING: si Evolution reintenta un aviso que ya teníamos,
        # la restricción única lo frena sin error y no se guarda dos veces.
        event_id = await session.scalar(
            insert(WebhookEvent)
            .values(
                tenant_id=tenant_id,
                channel_instance_id=instance_id,
                event_type=event_type,
                external_id=external_id,
                payload=clean_payload(payload),
                status=status,
            )
            .on_conflict_do_nothing(
                index_elements=["channel_instance_id", "event_type", "external_id"]
            )
            .returning(WebhookEvent.id)
        )
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == instance_id)
            .values(last_event_at=func.now())
        )

    return StoredEvent(
        event_id=event_id,
        tenant_id=tenant_id,
        event_type=event_type,
        status=status,
        duplicate=event_id is None,
    )


# --- Instagram (Meta) ---------------------------------------------------------------

# Tipos de aviso de Instagram que sabemos procesar.
META_HANDLED = frozenset({"meta:message", "meta:read", "meta:comment"})


def verify_meta_signature(body: bytes, header: str | None, app_secret: str) -> bool:
    """Comprueba la firma X-Hub-Signature-256 de Meta (HMAC-SHA256 con el App Secret)."""
    if not header or not app_secret or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", header)


async def resolve_instagram(
    ig_user_id: str, factory: async_sessionmaker[AsyncSession] = SessionFactory
) -> tuple[uuid.UUID, uuid.UUID]:
    """Busca la cuenta de Instagram por su id (el que Meta manda en el webhook)."""
    async with factory() as session, session.begin():
        row = (
            await session.execute(
                text("SELECT id, tenant_id FROM resolve_instagram_instance(:ig_user_id)"),
                {"ig_user_id": ig_user_id},
            )
        ).first()
    if row is None:
        raise UnknownInstanceError(ig_user_id)
    return row.id, row.tenant_id


def meta_event_type(messaging: dict[str, Any]) -> tuple[str, str] | None:
    """(tipo de aviso, id externo) de una entrada de `messaging`. None si no nos interesa."""
    message = messaging.get("message")
    if isinstance(message, dict) and message.get("mid"):
        return "meta:message", str(message["mid"])
    read = messaging.get("read")
    if isinstance(read, dict):
        sender = (messaging.get("sender") or {}).get("id")
        return "meta:read", f"{sender}:{read.get('watermark')}"
    return None


async def store_meta_events(
    payload: dict[str, Any], factory: async_sessionmaker[AsyncSession] = SessionFactory
) -> list[StoredEvent]:
    """Guarda los avisos de un webhook de Instagram (uno por cada mensaje o lectura)."""
    stored: list[StoredEvent] = []
    for entry in payload.get("entry") or []:
        ig_user_id = str(entry.get("id") or "") if isinstance(entry, dict) else ""
        if not ig_user_id:
            continue
        try:
            instance_id, tenant_id = await resolve_instagram(ig_user_id, factory)
        except UnknownInstanceError:
            logger.warning("Webhook de Instagram de una cuenta desconocida: %s", ig_user_id)
            continue
        for messaging in entry.get("messaging") or []:
            if not isinstance(messaging, dict):
                continue
            found = meta_event_type(messaging)
            if found is None:
                continue
            event_type, external_id = found
            async with tenant_session(tenant_id, factory=factory) as session:
                event_id = await session.scalar(
                    insert(WebhookEvent)
                    .values(
                        tenant_id=tenant_id,
                        channel_instance_id=instance_id,
                        event_type=event_type,
                        external_id=external_id,
                        payload=messaging,
                        status=WebhookEventStatus.PENDING,
                    )
                    .on_conflict_do_nothing(
                        index_elements=["channel_instance_id", "event_type", "external_id"]
                    )
                    .returning(WebhookEvent.id)
                )
                await session.execute(
                    update(ChannelInstance)
                    .where(ChannelInstance.id == instance_id)
                    .values(last_event_at=func.now())
                )
            stored.append(
                StoredEvent(
                    event_id=event_id,
                    tenant_id=tenant_id,
                    event_type=event_type,
                    status=WebhookEventStatus.PENDING,
                    duplicate=event_id is None,
                )
            )
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "comments":
                continue
            value = change.get("value")
            if not isinstance(value, dict) or not value.get("id"):
                continue
            external_id = str(value["id"])
            comment_payload = {"entry_time": entry.get("time"), "value": value}
            async with tenant_session(tenant_id, factory=factory) as session:
                event_id = await session.scalar(
                    insert(WebhookEvent)
                    .values(
                        tenant_id=tenant_id,
                        channel_instance_id=instance_id,
                        event_type="meta:comment",
                        external_id=external_id,
                        payload=comment_payload,
                        status=WebhookEventStatus.PENDING,
                    )
                    .on_conflict_do_nothing(
                        index_elements=["channel_instance_id", "event_type", "external_id"]
                    )
                    .returning(WebhookEvent.id)
                )
                await session.execute(
                    update(ChannelInstance)
                    .where(ChannelInstance.id == instance_id)
                    .values(last_event_at=func.now())
                )
            stored.append(
                StoredEvent(
                    event_id=event_id,
                    tenant_id=tenant_id,
                    event_type="meta:comment",
                    status=WebhookEventStatus.PENDING,
                    duplicate=event_id is None,
                )
            )
    return stored
