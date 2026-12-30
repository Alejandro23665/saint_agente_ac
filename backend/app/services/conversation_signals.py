"""Solicitudes explícitas y señales que pueden condicionar la atención automática."""

import re
import unicodedata
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Contact, Conversation, Message
from app.models.enums import ContentType, MessageDirection
from app.services import audit

DEBOUNCE_SECONDS = 15
OPTOUT_NOTICE = "El contacto solicitó dejar de recibir mensajes por este canal"

_OPTOUT = re.compile(
    r"(?:por favor[,;]? )?(?:no (?:me )?(?:envien|envie|manden|mandes|escriban|escribas)"
    r"(?: mas)?(?: mensajes)?(?: mas)?"
    r"|no (?:quiero|deseo) recibir mas mensajes"
    r"|(?:quiero )?darme de baja"
    r"|(?:dejen|deja) de (?:escribirme|enviarme mensajes)"
    r"|(?:please )?(?:stop (?:messaging|texting) me|unsubscribe me|do not (?:message|text) me)"
    r"|nao (?:me envie mais mensagens|quero receber mais mensagens)(?: por favor)?)"
    r"(?:[,;]? por favor)?"
)
_HUMAN = re.compile(
    r"\b(?:hablar con (?:un|una) (?:humano|humana|persona|asesor|asesora|agente)"
    r"|(?:pasame|pasenme|comuniquenme) con (?:un|una) (?:asesor|asesora|persona|humano)"
    r"|(?:quiero|necesito) (?:un|una) (?:asesor|asesora|humano|humana)"
    r"|(?:speak|talk) to (?:a |an )?(?:human|real person|advisor)"
    r"|falar com (?:um atendente|uma pessoa|um humano))\b"
)
_AUTOMATED_HEADER = re.compile(
    r"^(?:(?:este es un |\[)?mensaje automatico|(?:this is an? )?automated (?:message|reply)"
    r"|mensagem automatica|(?:hola[,! ]+)?soy (?:un|el) (?:bot|asistente virtual)\b)"
)
_AUTOMATED_CUE = re.compile(
    r"\b(?:no (?:respondas|responda)(?: a este mensaje)?|do not reply|nao responda"
    r"|(?:elige|selecciona|selecione|choose) (?:una? |an? |uma )?(?:opcion|opcao|option)"
    r"|(?:responde|responda|reply) (?:con|with|com) (?:un |a |um )?(?:numero|number))\b"
)


def normalized(value: str) -> str:
    unaccented = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(char for char in unaccented if not unicodedata.combining(char))
    return " ".join(value.split()).strip(" .!,;:¡¿?")


def communication_choice(value: str) -> bool | None:
    """True pide baja. False pide alta explícita. None conserva la preferencia."""
    value = normalized(value)
    if value in ("baja", "stop", "unsubscribe", "cancelar suscripcion") or _OPTOUT.fullmatch(value):
        return True
    if value in ("alta", "start", "unstop", "quiero volver a recibir mensajes"):
        return False
    return None


def customer_words(message: Message) -> str:
    if message.direction != MessageDirection.INBOUND:
        return ""
    if message.content_type == ContentType.AUDIO and message.transcript:
        return message.transcript
    return message.text or ""


def requests_human(value: str) -> bool:
    value = normalized(value)
    if any(negation in value for negation in ("no quiero", "no necesito", "don't", "nao quero")):
        return False
    return bool(_HUMAN.search(value))


def automated_notice(value: str) -> bool:
    value = normalized(value)
    return bool(_AUTOMATED_HEADER.search(value) and _AUTOMATED_CUE.search(value))


def suppresses_reply(message: Message) -> bool:
    value = customer_words(message)
    return automated_notice(value) or communication_choice(value) is not None


def analysis_due():
    next_cycle = func.now() + timedelta(seconds=DEBOUNCE_SECONDS)
    return func.least(Conversation.analysis_due_at, next_cycle)


async def record_preference(
    session: AsyncSession, tenant_id: uuid.UUID, contact_id: uuid.UUID,
    message_id: uuid.UUID, value: str, received_at: datetime,
) -> None:
    opted_out = communication_choice(value)
    if opted_out is None:
        return
    changed = await session.scalar(
        update(Contact)
        .where(
            Contact.id == contact_id,
            Contact.is_group.is_(False),
            or_(
                Contact.communication_updated_at.is_(None),
                tuple_(Contact.communication_updated_at, Contact.communication_message_id)
                < (received_at, message_id),
            ),
        )
        .values(
            opted_out_at=received_at if opted_out else None,
            opted_in_at=None if opted_out else received_at,
            consent_evidence="Solicitud explícita recibida en el canal.",
            communication_updated_at=received_at,
            communication_message_id=message_id,
        )
        .returning(Contact.id)
    )
    if changed is not None:
        if opted_out:
            from app.services import followups

            await followups.cancel_for_contact(session, contact_id, "contact_opted_out")
        audit.record(
            session, tenant_id=tenant_id, actor_user_id=None, action="contact.communication",
            entity_type="contact", entity_id=contact_id, diff={"opted_out": opted_out},
        )
