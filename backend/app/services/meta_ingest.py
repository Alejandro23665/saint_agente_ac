"""Convertir los avisos de Instagram (Meta) en contacto, conversación y mensaje.

Lo llama el worker de la cola ingest (ver webhook_processing.HANDLERS):
- meta:message: llegó un mensaje. Si es del cliente es entrante; si `is_echo` es verdadero,
  lo escribió el negocio (desde Saint, o desde la app de Instagram → human_phone).
- meta:read: el cliente vio los mensajes; se marcan los nuestros como leídos.

Cada aviso guarda UNA entrada de `messaging` (no el paquete entero de Meta), así que el
payload es directamente ese objeto. Se traduce al mismo ParsedMessage que usa WhatsApp.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Contact, Conversation, Message, WebhookEvent
from app.models.enums import (
    Channel,
    ContentType,
    ConversationStatus,
    MessageDirection,
    MessageStatus,
    SenderType,
)
from app.services.message_ingest import ParsedMessage, store_parsed

logger = logging.getLogger(__name__)

# Tipo de adjunto de Instagram -> nuestro content_type.
ATTACHMENT_TYPES: dict[str, ContentType] = {
    "image": ContentType.IMAGE,
    "audio": ContentType.AUDIO,
    "video": ContentType.VIDEO,
    "file": ContentType.DOCUMENT,
    "share": ContentType.DOCUMENT,  # publicación o reel compartido
    "story_mention": ContentType.DOCUMENT,  # mención en una historia
    "ig_reel": ContentType.DOCUMENT,
}


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_message(messaging: Any) -> ParsedMessage | None:
    """Lee una entrada de `messaging`. None si no es un mensaje que guardemos."""
    if not isinstance(messaging, dict):
        return None
    message = messaging.get("message")
    if not isinstance(message, dict):
        return None
    mid = message.get("mid")
    sender = (messaging.get("sender") or {}).get("id")
    recipient = (messaging.get("recipient") or {}).get("id")
    if not mid or not sender or not recipient:
        return None

    from_me = bool(message.get("is_echo"))
    # En un eco, el cliente es el destinatario; en un entrante, el remitente.
    customer = recipient if from_me else sender

    attachments = message.get("attachments") or []
    first = attachments[0] if isinstance(attachments, list) and attachments else None
    if isinstance(first, dict):
        content_type = ATTACHMENT_TYPES.get(str(first.get("type")), ContentType.DOCUMENT)
        payload = first.get("payload")
        media: dict[str, Any] | None = {
            "type": first.get("type"),
            "url": payload.get("url") if isinstance(payload, dict) else None,
        }
    else:
        content_type = ContentType.TEXT
        media = None

    reply_to = message.get("reply_to") or {}
    timestamp = _to_int(messaging.get("timestamp"))
    return ParsedMessage(
        external_id=str(mid),
        remote_jid=str(customer),
        from_me=from_me,
        is_group=False,
        participant=None,
        push_name=None,  # Instagram no manda el nombre en el aviso
        content_type=content_type,
        text=message.get("text"),
        media=media,
        reply_to=reply_to.get("mid") if isinstance(reply_to, dict) else None,
        timestamp=datetime.fromtimestamp(timestamp / 1000, UTC) if timestamp else None,
    )


ECHO_MATCH_WINDOW = timedelta(seconds=120)


async def _is_echo_of_our_send(
    session: AsyncSession, event: WebhookEvent, parsed: ParsedMessage
) -> bool:
    """Detecta el eco de un mensaje enviado por Saint (bot o panel).

    Meta devuelve un id distinto en POST /messages (`new_ig_dm_item:...`) que en el webhook
    de eco (`ig_dm_item:...`). Sin esto, cada respuesta del bot parecería escrita desde el
    teléfono del dueño y apagaría el bot (handoff por teléfono).
    """
    cutoff = datetime.now(UTC) - ECHO_MATCH_WINDOW
    match = await session.scalar(
        select(Message.id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(
            Message.channel_instance_id == event.channel_instance_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.sender_type.in_([SenderType.BOT, SenderType.HUMAN_PANEL]),
            Message.content_type == parsed.content_type,
            Message.text == parsed.text,
            Message.created_at >= cutoff,
            Contact.external_id == parsed.remote_jid,
        )
        .limit(1)
    )
    return match is not None


async def handle_meta_message(session: AsyncSession, event: WebhookEvent) -> uuid.UUID | None:
    """Guarda el mensaje. Si es del cliente, devuelve su conversación para que el bot
    programe la respuesta (bot_reply)."""
    parsed = parse_message(event.payload)
    if parsed is None:
        logger.info("Aviso %s: mensaje de Instagram que no guardamos", event.id)
        return None
    if parsed.from_me and await _is_echo_of_our_send(session, event, parsed):
        return None
    message_id = await store_parsed(session, event, parsed)
    if message_id is None:
        return None
    message = await session.get(Message, message_id)
    if message.sender_type != SenderType.CONTACT:
        return None
    return message.conversation_id


async def handle_meta_read(session: AsyncSession, event: WebhookEvent) -> None:
    """El cliente vio los mensajes: se marcan los salientes como leídos."""
    sender = (event.payload.get("sender") or {}).get("id")
    if not sender:
        return
    contact_id = await session.scalar(
        select(Contact.id).where(
            Contact.tenant_id == event.tenant_id,
            Contact.channel == Channel.INSTAGRAM,
            Contact.external_id == str(sender),
        )
    )
    if contact_id is None:
        return
    conversation_id = await session.scalar(
        select(Conversation.id).where(
            Conversation.channel_instance_id == event.channel_instance_id,
            Conversation.contact_id == contact_id,
            Conversation.status == ConversationStatus.OPEN,
        )
    )
    if conversation_id is None:
        return
    await session.execute(
        update(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.status.in_([MessageStatus.SENT, MessageStatus.DELIVERED]),
        )
        .values(status=MessageStatus.READ)
    )
