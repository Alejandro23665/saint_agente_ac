"""Herramientas limitadas al chat actual. El texto enviado se construye con resultados SQL."""

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgendaSettings, Conversation, Tenant
from app.services import agenda, members

LIST = "consultar_servicios"
SLOTS = "consultar_horarios"
BOOK = "reservar_cita"
NAMES = {LIST, SLOTS, BOOK}
CODE = re.compile(r"^reservar\s+([a-f0-9]{8})$", re.IGNORECASE)
OFFER_MINUTES = 15
# Defensa adicional contra comprobantes inventados en texto libre. No es un
# clasificador semántico: las confirmaciones oficiales siempre salen del backend.
BOOKING_CLAIM = re.compile(
    r"\b(?:cita|reserva)\s+(?:ha sido |está |quedó )?(?:confirmad[ao]|reservad[ao]|agendad[ao])"
    r"|\b(?:he|hemos|ya)\s+(?:reservado|agendado|confirmado)\b"
    r"|\b(?:te reservé|te agendé|te confirmé)\b",
    re.IGNORECASE,
)


def guard_free_text(value: str) -> str:
    if BOOKING_CLAIM.search(value):
        return (
            "Para confirmar una cita necesito registrar el espacio mediante la agenda de Saint. "
            "Si ya hiciste una reserva, el equipo puede comprobar su estado."
        )
    return value


TOOLS = [
    {
        "name": LIST,
        "description": "Consulta servicios de citas activos y duración. No reserva.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": SLOTS,
        "description": "Consulta espacios reales de un servicio activo en una fecha local. "
        "El backend ofrece códigos de confirmación al cliente. No reserva.",
        "input_schema": {
            "type": "object",
            "properties": {
                "servicio": {"type": "string", "description": "Nombre exacto del servicio"},
                "fecha": {"type": "string", "description": "Fecha local AAAA-MM-DD"},
                "hora_desde": {"type": "string", "description": "Hora local HH:MM, opcional"},
            },
            "required": ["servicio", "fecha"],
            "additionalProperties": False,
        },
    },
    {
        "name": BOOK,
        "description": "Reserva exclusivamente una opción ofrecida por el backend si el último "
        "mensaje del cliente es exactamente RESERVAR seguido del código de 8 caracteres. "
        "La opción y el mensaje se verifican en el servidor. Nunca llames con un código inventado.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


async def enabled(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    cfg = await db.get(AgendaSettings, tenant_id)
    return bool(cfg and cfg.enabled and cfg.ai_booking)


def instruction(active: bool, timezone: str) -> str:
    if not active:
        return (
            "No hay reserva de citas habilitada para la IA. Nunca afirmes haber reservado una cita."
        )
    today = datetime.now(UTC).astimezone(ZoneInfo(timezone)).date()
    return (
        f"Agenda activa. Hoy es {today.isoformat()}, zona {timezone}. "
        "Si te preguntan por servicios, usa consultar_servicios. "
        "Si desean una cita, pide servicio y fecha "
        "si faltan, y usa consultar_horarios. No inventes espacios. "
        "El resultado de la herramienta se "
        "envía directamente al cliente. Solo el cliente puede confirmar "
        "escribiendo RESERVAR y el código "
        "ofrecido. No uses otro mecanismo ni afirmes haber reservado/confirmado por texto libre. "
        "No puedes cancelar o reprogramar automáticamente; deriva esas peticiones al equipo."
    )


def confirmation(raw: str) -> str | None:
    match = CODE.fullmatch(raw.strip())
    return match[1].lower() if match else None


def _local(start: datetime, zone: str) -> str:
    return start.astimezone(ZoneInfo(zone)).strftime("%d/%m/%Y a las %H:%M")


async def execute(
    db: AsyncSession,
    tenant: Tenant,
    conversation: Conversation,
    tool_name: str,
    inputs: dict,
    last_customer_text: str,
) -> str:
    """Se invoca únicamente tras los controles de bot vigente y mensaje no obsoleto."""
    if not await enabled(db, tenant.id):
        conversation.agenda_offer = None
        return "La reserva automática de citas no está disponible. El equipo puede ayudarte."
    if tool_name == LIST:
        services = await agenda.list_services(db, tenant.id, active_only=True)
        if not services:
            return "No hay servicios disponibles para reservar por ahora."
        lines = [f"• {item.name} ({item.duration_minutes} min)" for item in services[:15]]
        return (
            "Servicios disponibles:\n" + "\n".join(lines) + "\n¿Qué servicio y fecha te interesan?"
        )
    if tool_name == SLOTS:
        conversation.agenda_offer = None
        name = inputs.get("servicio")
        day_value = inputs.get("fecha")
        from_value = inputs.get("hora_desde")
        if not isinstance(name, str) or not isinstance(day_value, str):
            return "Indícame el servicio y la fecha para consultar espacios."
        try:
            day = date.fromisoformat(day_value)
            hour = time.fromisoformat(from_value) if isinstance(from_value, str) else None
            if hour and hour.tzinfo:
                raise ValueError
        except ValueError:
            return "Indícame una fecha y hora válidas."
        services = await agenda.list_services(db, tenant.id, active_only=True)
        matching = [s for s in services if s.name.casefold() == name.strip().casefold()]
        if len(matching) != 1:
            return "No encontré ese servicio de forma inequívoca. Indícame su nombre exacto."
        service = matching[0]
        cfg = await db.get(AgendaSettings, tenant.id)
        slots = await agenda.available(db, tenant, cfg, service, day)
        tz = ZoneInfo(tenant.timezone)
        slots = [s for s in slots if hour is None or s.starts_at.astimezone(tz).time() >= hour][:8]
        if not slots:
            return (
                "No hay espacios disponibles para ese servicio y fecha. ¿Qué otra fecha prefieres?"
            )
        options = {}
        lines = []
        for slot in slots:
            request_id = uuid.uuid4()
            code = request_id.hex[:8]
            options[code] = {
                "request_id": str(request_id),
                "service_id": str(service.id),
                "starts_at": slot.starts_at.isoformat(),
            }
            lines.append(f"• {_local(slot.starts_at, tenant.timezone)} — RESERVAR {code.upper()}")
        conversation.agenda_offer = {
            "expires_at": (datetime.now(UTC) + timedelta(minutes=OFFER_MINUTES)).isoformat(),
            "options": options,
        }
        return (
            f"Espacios para {service.name} ({tenant.timezone}):\n"
            + "\n".join(lines)
            + "\nPara solicitar tu cita, responde exactamente RESERVAR seguido del código elegido. "
            "Los espacios no se apartan hasta confirmar y los códigos vencen en 15 minutos."
        )
    if tool_name == BOOK:
        code = confirmation(last_customer_text)
        if not code:
            return (
                "Para solicitar una cita, responde RESERVAR "
                "seguido del código de un horario ofrecido."
            )
        offer = conversation.agenda_offer or {}
        option = offer.get("options", {}).get(code)
        try:
            expiry = datetime.fromisoformat(offer.get("expires_at", ""))
            if expiry <= datetime.now(UTC) or not option:
                raise ValueError
            body = agenda.AppointmentCreate(
                **option, contact_id=conversation.contact_id, conversation_id=conversation.id
            )
        except (ValueError, TypeError, ValidationError):
            return "Ese código no está disponible. Pídeme nuevos horarios para reservar."
        try:
            a = await agenda.create(db, tenant, body, source="ai")
        except (
            members.ConflictError,
            members.InvalidInputError,
            members.NotFoundError,
            members.PermissionDeniedError,
        ):
            conversation.agenda_offer = None
            return (
                "No se pudo reservar ese espacio. Pídeme otros horarios; no se ha creado una cita."
            )
        conversation.agenda_offer = None
        when = _local(a.starts_at, a.timezone)
        if a.status == "confirmed":
            return f"Cita confirmada: {a.service_name}, {when} ({a.timezone})."
        if a.status == "requested":
            conversation.needs_followup = True
            return (
                f"Solicitud registrada: {a.service_name}, {when} ({a.timezone}). "
                "Está pendiente de confirmación por el equipo."
            )
        return "La solicitud ya fue procesada. El equipo puede revisar su estado actual."
    return "No puedo realizar esa operación de agenda."
