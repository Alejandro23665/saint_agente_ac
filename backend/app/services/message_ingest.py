"""Convertir los avisos de mensajes de Evolution en contacto, conversación y mensaje.

Lo llama el worker de la cola ingest (ver webhook_processing.HANDLERS):
- messages.upsert: llegó un mensaje. Si es del cliente es entrante; si fromMe=true lo
  escribió el dueño desde su teléfono (saliente, sender_type human_phone).
- send.message: Evolution envió un mensaje por la API (saliente del bot).
- messages.update: cambió el estado de un mensaje saliente (entregado, leído...).

Evolution v2.3.7 ya nos da el mensaje "normalizado": extendedTextMessage llega como
conversation, documentWithCaptionMessage como documentMessage y los contactos con
dirección @lid llegan con su número real en remoteJid.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, case, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChannelInstance, Contact, Conversation, HandoffEvent, Message, WebhookEvent
from app.models.enums import (
    INBOUND_MEDIA_TYPES,
    Channel,
    ContentType,
    ConversationMode,
    ConversationStatus,
    HandoffReason,
    MessageDirection,
    MessageStatus,
    SenderType,
    TranscriptionStatus,
)
from app.services import conversation_signals, usage

logger = logging.getLogger(__name__)

# Tipo de mensaje de WhatsApp -> nuestro content_type.
CONTENT_TYPES: dict[str, ContentType] = {
    "conversation": ContentType.TEXT,
    "imageMessage": ContentType.IMAGE,
    "videoMessage": ContentType.VIDEO,
    "ptvMessage": ContentType.VIDEO,  # video redondo
    "audioMessage": ContentType.AUDIO,
    "documentMessage": ContentType.DOCUMENT,
    "stickerMessage": ContentType.STICKER,
    "locationMessage": ContentType.LOCATION,
    "liveLocationMessage": ContentType.LOCATION,
}

# Error de un saliente que se quedó en 'sending' sin confirmación (outbound.fail_stuck_
# sending). Si luego llega su aviso send.message, igual se marca como enviado.
STUCK_ERROR = (
    "Evolution no confirmó el envío en 10 minutos. Puede que haya salido: revísalo en "
    "WhatsApp antes de volver a mandarlo."
)

# Estados de WhatsApp (messages.update) -> nuestro estado. Orden: solo se avanza.
STATUS_MAP: dict[str, MessageStatus] = {
    "PENDING": MessageStatus.SENDING,
    "SERVER_ACK": MessageStatus.SENT,
    "DELIVERY_ACK": MessageStatus.DELIVERED,
    "READ": MessageStatus.READ,
    "PLAYED": MessageStatus.READ,  # nota de voz escuchada
}
STATUS_ORDER = [
    MessageStatus.QUEUED,
    MessageStatus.SENDING,
    MessageStatus.SENT,
    MessageStatus.DELIVERED,
    MessageStatus.READ,
]

USER_JID = "@s.whatsapp.net"
GROUP_JID = "@g.us"


@dataclass(frozen=True)
class ParsedMessage:
    external_id: str
    remote_jid: str
    from_me: bool
    is_group: bool
    participant: str | None
    push_name: str | None
    content_type: ContentType
    text: str | None
    media: dict[str, Any] | None
    reply_to: str | None
    timestamp: datetime | None


def phone_from_jid(jid: str | None) -> str | None:
    """'584121234567@s.whatsapp.net' -> '+584121234567'. Los grupos no tienen teléfono."""
    if not jid or not jid.endswith(USER_JID):
        return None
    number = jid.split("@", 1)[0].split(":", 1)[0]
    return f"+{number}" if number.isdigit() else None


def _media_info(kind: str, body: dict[str, Any]) -> dict[str, Any] | None:
    """Datos útiles del archivo, sin la url ni la mediaKey de WhatsApp.

    Para descargar el archivo más adelante basta con el id del mensaje (Evolution lo
    descarga por nosotros), así que no guardamos claves de cifrado en la tabla.
    """
    if kind in ("locationMessage", "liveLocationMessage"):
        return {
            "latitude": body.get("degreesLatitude"),
            "longitude": body.get("degreesLongitude"),
            "name": body.get("name"),
            "address": body.get("address"),
        }
    info = {
        "mime_type": body.get("mimetype"),
        "file_length": _to_int(body.get("fileLength")),
        "seconds": body.get("seconds"),
        "file_name": body.get("fileName"),
        "ptt": body.get("ptt"),  # True = nota de voz grabada en el momento
    }
    return {k: v for k, v in info.items() if v is not None} or None


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_message(data: Any) -> ParsedMessage | None:
    """Lee el 'data' de messages.upsert / send.message. None si no es un mensaje que
    guardemos (reacciones, encuestas, mensajes de sistema, estados de WhatsApp...)."""
    if not isinstance(data, dict):
        return None
    key = data.get("key") or {}
    message = data.get("message") or {}
    kind = data.get("messageType")
    remote_jid = key.get("remoteJid")
    external_id = key.get("id")
    if not remote_jid or not external_id or remote_jid == "status@broadcast":
        return None
    content_type = CONTENT_TYPES.get(kind or "")
    if content_type is None:
        return None

    body = message.get(kind) if kind != "conversation" else None
    body = body if isinstance(body, dict) else {}
    if content_type == ContentType.TEXT:
        message_text = message.get("conversation")
    elif content_type == ContentType.LOCATION:
        message_text = body.get("name") or body.get("address")
    else:
        message_text = body.get("caption")  # pie de foto, video o documento

    context = data.get("contextInfo") or {}
    timestamp = _to_int(data.get("messageTimestamp"))
    return ParsedMessage(
        external_id=str(external_id),
        remote_jid=str(remote_jid),
        from_me=bool(key.get("fromMe")),
        is_group=str(remote_jid).endswith(GROUP_JID),
        participant=key.get("participant"),
        push_name=data.get("pushName"),
        content_type=content_type,
        text=message_text,
        media=None if content_type == ContentType.TEXT else _media_info(kind, body),
        reply_to=context.get("stanzaId") if isinstance(context, dict) else None,
        timestamp=datetime.fromtimestamp(timestamp, UTC) if timestamp else None,
    )


async def upsert_contact(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    parsed: ParsedMessage,
    channel: Channel = Channel.WHATSAPP,
) -> uuid.UUID:
    """Crea el contacto si no existe; si existe, actualiza su nombre y última visita.

    INSERT ... ON CONFLICT DO UPDATE es atómico: si dos workers procesan a la vez dos
    mensajes del mismo cliente nuevo, no se crean dos contactos.
    """
    # El pushName de un mensaje fromMe es el nombre del dueño, no del cliente.
    # En un grupo, el pushName es de quien escribió, no del grupo.
    name = None if parsed.from_me or parsed.is_group else parsed.push_name
    seen_at = None if parsed.from_me else (parsed.timestamp or func.now())
    stmt = insert(Contact).values(
        tenant_id=tenant_id,
        channel=channel,
        external_id=parsed.remote_jid,
        # En Instagram no hay teléfono: phone_from_jid devuelve None.
        phone_e164=phone_from_jid(parsed.remote_jid),
        display_name=name,
        is_group=parsed.is_group,
        # La hora del mensaje, no la de procesarlo (puede procesarse con retraso).
        first_seen_at=seen_at if seen_at is not None else func.now(),
        last_seen_at=seen_at,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["tenant_id", "channel", "external_id"],
        set_={
            "display_name": func.coalesce(stmt.excluded.display_name, Contact.display_name),
            "first_seen_at": case(
                (stmt.excluded.last_seen_at.is_(None), Contact.first_seen_at),
                (Contact.last_seen_at.is_(None), stmt.excluded.first_seen_at),
                else_=func.least(Contact.first_seen_at, stmt.excluded.first_seen_at),
            ),
            # GREATEST ignora NULL y nunca retrocede si llega antes un mensaje más viejo.
            "last_seen_at": func.greatest(stmt.excluded.last_seen_at, Contact.last_seen_at),
            "updated_at": func.now(),
        },
    ).returning(Contact.id)
    return await session.scalar(stmt)


async def _open_conversation(
    session: AsyncSession, tenant_id: uuid.UUID, instance_id: uuid.UUID, contact_id: uuid.UUID
) -> tuple[uuid.UUID, bool]:
    """(id de la conversación abierta, si se acaba de crear). Ver open_conversation."""
    created = await session.scalar(
        insert(Conversation)
        .values(tenant_id=tenant_id, channel_instance_id=instance_id, contact_id=contact_id)
        .on_conflict_do_nothing(
            index_elements=["channel_instance_id", "contact_id"],
            index_where=text("status = 'open'"),
        )
        .returning(Conversation.id)
    )
    if created is not None:
        return created, True
    existing = await session.scalar(
        select(Conversation.id).where(
            Conversation.channel_instance_id == instance_id,
            Conversation.contact_id == contact_id,
            Conversation.status == ConversationStatus.OPEN,
        )
    )
    return existing, False


async def open_conversation(
    session: AsyncSession, tenant_id: uuid.UUID, instance_id: uuid.UUID, contact_id: uuid.UUID
) -> uuid.UUID:
    """La conversación abierta de este contacto en este número; si no hay, la crea.

    El índice único parcial (solo status='open') garantiza una sola abierta. Si otro
    worker la crea justo antes, ON CONFLICT DO NOTHING no falla y la leemos después.
    """
    return (await _open_conversation(session, tenant_id, instance_id, contact_id))[0]


async def store_message(
    session: AsyncSession, event: WebhookEvent, *, sent_by_api: bool = False
) -> uuid.UUID | None:
    """Guarda el mensaje del aviso de Evolution. Ver store_parsed."""
    parsed = parse_message(event.payload.get("data"))
    if parsed is None:
        logger.info("Aviso %s: mensaje de un tipo que no guardamos", event.id)
        return None
    return await store_parsed(session, event, parsed, sent_by_api=sent_by_api)


async def store_parsed(
    session: AsyncSession,
    event: WebhookEvent,
    parsed: ParsedMessage,
    *,
    sent_by_api: bool = False,
) -> uuid.UUID | None:
    """Guarda un mensaje ya interpretado (WhatsApp o Instagram). Devuelve su id, o None
    si no había que guardar nada (grupo con grupos apagados, o mensaje ya guardado)."""
    instance = await session.get(ChannelInstance, event.channel_instance_id)
    if parsed.is_group and not instance.groups_enabled:
        logger.info("Aviso %s: mensaje de grupo y el número tiene grupos apagados", event.id)
        return None

    outbound = parsed.from_me or sent_by_api
    if outbound and await _confirm_our_send(session, event, parsed):
        return None  # era un mensaje de Saint: ya tiene su fila

    contact_id = await upsert_contact(session, event.tenant_id, parsed, instance.channel)
    conversation_id, new_conversation = await _open_conversation(
        session, event.tenant_id, event.channel_instance_id, contact_id
    )

    if sent_by_api:
        # Enviado por la API de Evolution pero no desde Saint (por ejemplo, desde el
        # panel de Evolution): lo de Saint ya tiene su fila y se une en _confirm_our_send.
        sender = SenderType.SYSTEM
    elif parsed.from_me:
        sender = SenderType.HUMAN_PHONE  # el dueño respondió desde su teléfono
    else:
        sender = SenderType.CONTACT
    process_media = parsed.content_type in INBOUND_MEDIA_TYPES and not outbound
    if instance.channel == Channel.INSTAGRAM and (parsed.media or {}).get("type") not in (
        "audio", "image", "file",
    ):
        process_media = False

    # ON CONFLICT: si este mensaje ya estaba (por ejemplo, llegaron send.message y
    # messages.upsert del mismo envío), no se duplica.
    message_id = await session.scalar(
        insert(Message)
        .values(
            tenant_id=event.tenant_id,
            conversation_id=conversation_id,
            channel_instance_id=event.channel_instance_id,
            external_id=parsed.external_id,
            direction=MessageDirection.OUTBOUND if outbound else MessageDirection.INBOUND,
            sender_type=sender,
            group_participant_id=parsed.participant if parsed.is_group else None,
            content_type=parsed.content_type,
            text=parsed.text,
            transcription_status=(
                TranscriptionStatus.PENDING
                if process_media
                else TranscriptionStatus.NONE
            ),
            media_event_id=event.id if process_media else None,
            media_due_at=func.now() if process_media else None,
            media=parsed.media,
            status=MessageStatus.SENT if outbound else MessageStatus.RECEIVED,
            reply_to_external_id=parsed.reply_to,
            external_timestamp=parsed.timestamp,
        )
        .on_conflict_do_nothing(index_elements=["channel_instance_id", "external_id"])
        .returning(Message.id)
    )
    if message_id is None:
        return None

    moment = parsed.timestamp or datetime.now(UTC)
    if sender == SenderType.CONTACT and parsed.text:
        await conversation_signals.record_preference(
            session, event.tenant_id, contact_id, message_id,
            parsed.text, min(moment, datetime.now(UTC)),
        )
    # Consumo: lo que el negocio ve en la pantalla Consumo (día en su zona horaria).
    await usage.record(
        session,
        event.tenant_id,
        at=moment,
        conversations=int(new_conversation),
        inbound_messages=0 if outbound else 1,
        outbound_messages=1 if outbound else 0,
    )
    values: dict[str, Any] = {
        "last_message_at": func.greatest(Conversation.last_message_at, moment)
    }
    if sender in (SenderType.CONTACT, SenderType.HUMAN_PHONE):
        values["analysis_due_at"] = conversation_signals.analysis_due()
    if outbound:
        values["last_outbound_at"] = func.greatest(Conversation.last_outbound_at, moment)
    else:
        values["last_inbound_at"] = func.greatest(Conversation.last_inbound_at, moment)
    await session.execute(
        update(Conversation).where(Conversation.id == conversation_id).values(**values)
    )
    if sender is SenderType.HUMAN_PHONE:
        # El dueño respondió desde su teléfono: la conversación pasa a modo humano para
        # que el bot no conteste encima (bloque 4.6).
        await _handoff_from_phone(session, conversation_id)
        from app.services import followups

        await followups.cancel_for_conversation(session, conversation_id, "human_taken")
    elif sender is SenderType.CONTACT:
        from app.services import campaigns, followups

        await followups.cancel_for_conversation(session, conversation_id, "customer_replied")
        await campaigns.record_reply_for_contact(session, contact_id)
    return message_id


async def _handoff_from_phone(session: AsyncSession, conversation_id: uuid.UUID) -> None:
    """Pasa a modo humano la conversación en la que el dueño escribió desde su teléfono."""
    conversation = await session.scalar(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    if conversation is None or conversation.mode is not ConversationMode.BOT:
        return  # ya la atiende una persona
    session.add(
        HandoffEvent(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            from_mode=conversation.mode,
            to_mode=ConversationMode.HUMAN,
            reason=HandoffReason.PHONE,
        )
    )
    conversation.mode = ConversationMode.HUMAN
    conversation.needs_followup = True


async def handle_message_upsert(session: AsyncSession, event: WebhookEvent) -> uuid.UUID | None:
    """Guarda el mensaje. Si es del cliente, devuelve su conversación para que el bot
    programe la respuesta (bot_reply)."""
    message_id = await store_message(session, event)
    if message_id is None:
        return None
    message = await session.get(Message, message_id)
    if message.sender_type != SenderType.CONTACT:
        return None
    return message.conversation_id


async def handle_send_message(session: AsyncSession, event: WebhookEvent) -> None:
    """Confirmación de un envío por la API de Evolution (ver _confirm_our_send)."""
    await store_message(session, event, sent_by_api=True)


async def _confirm_our_send(
    session: AsyncSession, event: WebhookEvent, parsed: ParsedMessage
) -> bool:
    """Une el aviso de un envío con el mensaje de Saint que lo originó.

    Casi siempre un saliente visto por Evolution es un mensaje que mandó Saint
    (outbound.send_queued_message). El aviso puede llegar ANTES de que el worker guarde
    el id de WhatsApp (o el worker nunca lo guarda, si Evolution no respondió a
    tiempo), así que se busca nuestro mensaje en 'sending', sin id, para el mismo
    contacto, del mismo tipo y con el mismo texto. Devuelve True si lo encontró.
    """
    already = await session.scalar(
        select(Message.id).where(
            Message.channel_instance_id == event.channel_instance_id,
            Message.external_id == parsed.external_id,
        )
    )
    if already is not None:
        return False  # ya está guardado: el ON CONFLICT de store_message no lo duplica
    ours = await session.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(
            Message.channel_instance_id == event.channel_instance_id,
            Message.direction == MessageDirection.OUTBOUND,
            # También uno que el barrido dio por fallido sin confirmación (outbound).
            or_(
                Message.status == MessageStatus.SENDING,
                and_(Message.status == MessageStatus.FAILED, Message.error == STUCK_ERROR),
            ),
            Message.external_id.is_(None),
            Message.content_type == parsed.content_type,
            Message.text == parsed.text,
            Contact.external_id == parsed.remote_jid,
        )
        .order_by(Message.created_at)
        .limit(1)
        .with_for_update(of=Message)
    )
    if ours is None:
        return False
    ours.external_id = parsed.external_id
    ours.status = MessageStatus.SENT
    ours.error = None
    moment = parsed.timestamp or datetime.now(UTC)
    # Es el momento en que sabemos que salió (el worker no pudo confirmarlo).
    await usage.record(session, event.tenant_id, at=moment, outbound_messages=1)
    await session.execute(
        update(Conversation)
        .where(Conversation.id == ours.conversation_id)
        .values(
            last_outbound_at=func.greatest(Conversation.last_outbound_at, moment),
            last_message_at=func.greatest(Conversation.last_message_at, moment),
        )
    )
    return True


async def handle_message_update(session: AsyncSession, event: WebhookEvent) -> None:
    """Actualiza el estado de un mensaje SALIENTE (enviado, entregado, leído).

    Los avisos sobre mensajes entrantes (el dueño leyó el mensaje del cliente) no
    cambian nada: el estado de un entrante siempre es 'received'.
    """
    data = event.payload.get("data")
    if not isinstance(data, dict) or data.get("fromMe") is False:
        return
    new_status = STATUS_MAP.get(str(data.get("status")))
    message_id = data.get("keyId")
    if new_status is None or not message_id:
        return
    # Solo se avanza: si llega "entregado" después de "leído", no retrocede.
    earlier = STATUS_ORDER[: STATUS_ORDER.index(new_status)]
    await session.execute(
        update(Message)
        .where(
            Message.channel_instance_id == event.channel_instance_id,
            Message.external_id == str(message_id),
            Message.direction == MessageDirection.OUTBOUND,
            Message.status.in_(earlier),
        )
        .values(status=new_status)
    )
