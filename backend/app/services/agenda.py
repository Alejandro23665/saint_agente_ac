"""Agenda de capacidad única por negocio. Toda mutación toma el mismo cerrojo SQL."""

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgendaService,
    AgendaSettings,
    Appointment,
    AppointmentEvent,
    Contact,
    Conversation,
    Tenant,
)
from app.models.agenda import ACTIVE_STATUSES
from app.services import hours, members

Status = Literal["requested", "confirmed", "completed", "cancelled", "no_show"]
Ranges = list[list[str]]
STEP_MINUTES = 15
MAX_SERVICES = 100


class SettingsInput(BaseModel):
    enabled: bool
    ai_booking: bool
    ai_auto_confirm: bool
    days: dict[str, Ranges]
    exceptions: dict[str, Ranges] = Field(default_factory=dict, max_length=366)
    min_notice_minutes: int = Field(ge=0, le=10080)
    max_days: int = Field(ge=1, le=365)


class SettingsView(SettingsInput):
    timezone: str
    can_edit: bool


class ServiceInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    duration_minutes: int = Field(ge=5, le=480)
    buffer_minutes: int = Field(default=0, ge=0, le=180)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Indica un nombre")
        return value


class ServiceView(ServiceInput):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    archived_at: datetime | None


class Slot(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AppointmentCreate(BaseModel):
    contact_id: uuid.UUID
    service_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    starts_at: AwareDatetime
    request_id: uuid.UUID


class Reschedule(BaseModel):
    service_id: uuid.UUID
    starts_at: AwareDatetime
    expected_updated_at: AwareDatetime


class StatusChange(BaseModel):
    status: Status
    expected_updated_at: AwareDatetime


class AppointmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    service_id: uuid.UUID
    service_name: str
    conversation_id: uuid.UUID | None
    timezone: str
    starts_at: datetime
    ends_at: datetime
    status: Status
    source: str
    created_at: datetime
    updated_at: datetime


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    actor_user_id: uuid.UUID | None
    details: dict
    created_at: datetime


class Detail(AppointmentView):
    events: list[EventView]


class Page(BaseModel):
    items: list[AppointmentView]
    next_offset: int | None


def _admin(member: members.Member) -> None:
    if not members.can_edit_tenant(member.role):
        raise members.PermissionDeniedError("Solo el dueño o un administrador configura la agenda")


def _clean_ranges(day_map: dict[str, Ranges]) -> dict[str, Ranges]:
    for ranges in day_map.values():
        for pair in ranges:
            if len(pair) != 2 or any(not re.fullmatch(r"\d{2}:\d{2}", v) for v in pair):
                raise members.InvalidInputError("Usa tramos con horas HH:MM")
    return hours.validate(day_map, None)["days"]


def normalize_settings(body: SettingsInput) -> dict:
    days = _clean_ranges(body.days)
    exceptions = {}
    for key, ranges in body.exceptions.items():
        try:
            day = date.fromisoformat(key)
        except ValueError as exc:
            raise members.InvalidInputError("Fecha excepcional no válida") from exc
        if key != day.isoformat():
            raise members.InvalidInputError("Usa fechas AAAA-MM-DD")
        exceptions[key] = _clean_ranges({"mon": ranges})["mon"]
    return {**body.model_dump(), "days": days, "exceptions": exceptions}


async def get_settings(db: AsyncSession, tenant: Tenant, member: members.Member) -> SettingsView:
    config = await db.get(AgendaSettings, tenant.id)
    values = (
        {name: getattr(config, name) for name in SettingsInput.model_fields}
        if config
        else dict(
            enabled=False,
            ai_booking=False,
            ai_auto_confirm=False,
            days=(tenant.business_hours or {}).get("days", {}),
            exceptions={},
            min_notice_minutes=60,
            max_days=30,
        )
    )
    return SettingsView(
        **values, timezone=tenant.timezone, can_edit=members.can_edit_tenant(member.role)
    )


async def lock_settings(db: AsyncSession, tenant: Tenant) -> AgendaSettings:
    # INSERT concurrente espera al ganador; FOR UPDATE serializa todas las citas.
    await db.execute(
        insert(AgendaSettings)
        .values(tenant_id=tenant.id, days=(tenant.business_hours or {}).get("days", {}))
        .on_conflict_do_nothing(index_elements=["tenant_id"])
    )
    return (
        await db.scalars(
            select(AgendaSettings)
            .where(AgendaSettings.tenant_id == tenant.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()


async def save_settings(
    db: AsyncSession, tenant: Tenant, member: members.Member, body: SettingsInput
):
    _admin(member)
    values = normalize_settings(body)
    cfg = await lock_settings(db, tenant)
    for key, value in values.items():
        setattr(cfg, key, value)
    await db.flush()
    return await get_settings(db, tenant, member)


async def list_services(db: AsyncSession, tenant_id: uuid.UUID, *, active_only=False):
    q = select(AgendaService).where(AgendaService.tenant_id == tenant_id)
    if active_only:
        q = q.where(AgendaService.is_active, AgendaService.archived_at.is_(None))
    return list(
        await db.scalars(
            q.order_by(
                AgendaService.archived_at.is_not(None), AgendaService.name, AgendaService.id
            ).limit(MAX_SERVICES)
        )
    )


async def get_service(
    db: AsyncSession, tenant_id: uuid.UUID, service_id: uuid.UUID
) -> AgendaService:
    service = await db.scalar(
        select(AgendaService)
        .where(AgendaService.tenant_id == tenant_id, AgendaService.id == service_id)
        .execution_options(populate_existing=True)
    )
    if not service:
        raise members.NotFoundError("Servicio no encontrado")
    return service


async def save_service(
    db: AsyncSession,
    tenant: Tenant,
    member: members.Member,
    body: ServiceInput,
    service_id: uuid.UUID | None = None,
):
    _admin(member)
    await lock_settings(db, tenant)
    all_services = await list_services(db, tenant.id)
    if any(
        s.id != service_id and not s.archived_at and s.name.casefold() == body.name.casefold()
        for s in all_services
    ):
        raise members.ConflictError("Ya existe un servicio con ese nombre")
    if service_id is None:
        if len(all_services) >= MAX_SERVICES:
            raise members.ConflictError("Se alcanzó el máximo de servicios")
        service = AgendaService(tenant_id=tenant.id, **body.model_dump())
        db.add(service)
    else:
        service = await get_service(db, tenant.id, service_id)
        if service.archived_at:
            raise members.ConflictError("El servicio está archivado")
        for key, value in body.model_dump().items():
            setattr(service, key, value)
    await db.flush()
    return ServiceView.model_validate(service)


async def archive_service(
    db: AsyncSession, tenant: Tenant, member: members.Member, service_id: uuid.UUID
):
    _admin(member)
    await lock_settings(db, tenant)
    service = await get_service(db, tenant.id, service_id)
    if not service.archived_at:
        service.archived_at = datetime.now(UTC)
        service.is_active = False
    await db.flush()
    return ServiceView.model_validate(service)


def wall_utc(wall: datetime, tz: ZoneInfo) -> datetime | None:
    """Rechaza horas DST inexistentes o repetidas en vez de elegir un offset ambiguo."""
    options = set()
    for fold in (0, 1):
        instant = wall.replace(tzinfo=tz, fold=fold).astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == wall:
            options.add(instant)
    return options.pop() if len(options) == 1 else None


def local_wall(day: date, value: str) -> datetime:
    h, m = map(int, value.split(":"))
    return datetime.combine(day, time.min) + timedelta(hours=h, minutes=m)


def slot_candidates(
    config: AgendaSettings | SettingsInput,
    zone: str,
    day: date,
    duration: int,
    buffer: int,
    now: datetime,
) -> list[Slot]:
    tz = ZoneInfo(zone)
    today = now.astimezone(tz).date()
    if not config.enabled or not today <= day <= today + timedelta(days=config.max_days):
        return []
    ranges = config.exceptions.get(day.isoformat(), config.days.get(hours.DAYS[day.weekday()], []))
    earliest = now + timedelta(minutes=config.min_notice_minutes)
    occupied = timedelta(minutes=duration + buffer)
    result = []
    for start, end in ranges:
        wall, cutoff = local_wall(day, start), local_wall(day, end)
        while wall + occupied <= cutoff:
            instant = wall_utc(wall, tz)
            finish = wall_utc(wall + occupied, tz)
            # No atravesar cambios de offset: el cliente y el equipo ven la misma duración.
            if instant is not None and finish == instant + occupied and instant >= earliest:
                result.append(
                    Slot(starts_at=instant, ends_at=instant + timedelta(minutes=duration))
                )
            wall += timedelta(minutes=STEP_MINUTES)
    return result


def overlaps(start: datetime, end: datetime, other_start: datetime, other_end: datetime) -> bool:
    return start < other_end and other_start < end


async def available(
    db: AsyncSession,
    tenant: Tenant,
    config: AgendaSettings | None,
    service: AgendaService,
    day: date,
    *,
    exclude: uuid.UUID | None = None,
    now: datetime | None = None,
) -> list[Slot]:
    if not config or not service.is_active or service.archived_at:
        return []
    candidates = slot_candidates(
        config,
        tenant.timezone,
        day,
        service.duration_minutes,
        service.buffer_minutes,
        now or datetime.now(UTC),
    )
    if not candidates:
        return []
    buffer = timedelta(minutes=service.buffer_minutes)
    q = select(Appointment.starts_at, Appointment.blocked_until).where(
        Appointment.tenant_id == tenant.id,
        Appointment.status.in_(ACTIVE_STATUSES),
        Appointment.starts_at < candidates[-1].ends_at + buffer,
        Appointment.blocked_until > candidates[0].starts_at,
    )
    if exclude:
        q = q.where(Appointment.id != exclude)
    busy = (await db.execute(q)).all()
    return [
        s
        for s in candidates
        if not any(overlaps(s.starts_at, s.ends_at + buffer, a, b) for a, b in busy)
    ]


async def _slot(db, tenant, config, service, starts_at, *, exclude=None):
    instant = starts_at.astimezone(UTC)
    day = instant.astimezone(ZoneInfo(tenant.timezone)).date()
    slots = await available(db, tenant, config, service, day, exclude=exclude)
    slot = next((s for s in slots if s.starts_at == instant), None)
    if not slot:
        raise members.ConflictError("Ese horario ya no está disponible. Consulta otros espacios.")
    return slot


async def contact_for(db, tenant_id, contact_id):
    contact = await db.scalar(
        select(Contact).where(Contact.tenant_id == tenant_id, Contact.id == contact_id)
    )
    if not contact or contact.is_group:
        raise members.NotFoundError("Cliente no encontrado")
    return contact


async def conversation_for(db, tenant_id, contact_id, conversation_id):
    if conversation_id is None:
        return
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == conversation_id,
            Conversation.contact_id == contact_id,
        )
    )
    if not conversation:
        raise members.InvalidInputError("La conversación no corresponde al cliente y negocio")


def state_values(appointment: Appointment) -> dict:
    return dict(
        status=appointment.status,
        service_id=str(appointment.service_id),
        service_name=appointment.service_name,
        starts_at=appointment.starts_at.isoformat(),
        ends_at=appointment.ends_at.isoformat(),
        timezone=appointment.timezone,
    )


def _event(db, a, kind, user_id, details):
    db.add(
        AppointmentEvent(
            tenant_id=a.tenant_id,
            appointment_id=a.id,
            kind=kind,
            actor_user_id=user_id,
            details=details,
        )
    )


async def create(
    db: AsyncSession,
    tenant: Tenant,
    body: AppointmentCreate,
    *,
    user_id: uuid.UUID | None = None,
    source: Literal["panel", "ai"] = "panel",
) -> Appointment:
    cfg = await lock_settings(db, tenant)
    contact = await contact_for(db, tenant.id, body.contact_id)
    await conversation_for(db, tenant.id, contact.id, body.conversation_id)
    if source == "ai" and (
        not cfg.ai_booking or not cfg.enabled or contact.blocked or contact.opted_out_at
    ):
        raise members.PermissionDeniedError("Reservas por IA no habilitadas")
    existing = await db.scalar(
        select(Appointment).where(
            Appointment.tenant_id == tenant.id, Appointment.request_id == body.request_id
        )
    )
    if existing:
        if (
            existing.contact_id,
            existing.conversation_id,
            existing.service_id,
            existing.starts_at,
        ) != (body.contact_id, body.conversation_id, body.service_id, body.starts_at):
            raise members.ConflictError("La solicitud ya se usó con otros datos")
        return existing
    service = await get_service(db, tenant.id, body.service_id)
    slot = await _slot(db, tenant, cfg, service, body.starts_at)
    a = Appointment(
        tenant_id=tenant.id,
        contact_id=contact.id,
        conversation_id=body.conversation_id,
        request_id=body.request_id,
        service_id=service.id,
        service_name=service.name,
        timezone=tenant.timezone,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        blocked_until=slot.ends_at + timedelta(minutes=service.buffer_minutes),
        status="requested" if source == "ai" and not cfg.ai_auto_confirm else "confirmed",
        source=source,
    )
    db.add(a)
    await db.flush()
    _event(db, a, "created", user_id, {**state_values(a), "source": source})
    await db.flush()
    return a


async def appointment_for(db: AsyncSession, tenant_id: uuid.UUID, appointment_id: uuid.UUID):
    a = await db.scalar(
        select(Appointment)
        .where(Appointment.tenant_id == tenant_id, Appointment.id == appointment_id)
        .execution_options(populate_existing=True)
    )
    if not a:
        raise members.NotFoundError("Cita no encontrada")
    return a


def _check_revision(a, expected):
    if a.updated_at != expected:
        raise members.ConflictError("La cita cambió. Recarga antes de editar.")


async def reschedule(db, tenant, member, appointment_id, body: Reschedule):
    cfg = await lock_settings(db, tenant)
    a = await appointment_for(db, tenant.id, appointment_id)
    _check_revision(a, body.expected_updated_at)
    if a.status not in ACTIVE_STATUSES:
        raise members.ConflictError("Solo se reprograman citas solicitadas o confirmadas")
    service = await get_service(db, tenant.id, body.service_id)
    slot = await _slot(db, tenant, cfg, service, body.starts_at, exclude=a.id)
    before = state_values(a)
    a.service_id, a.service_name = service.id, service.name
    a.starts_at, a.ends_at = slot.starts_at, slot.ends_at
    a.blocked_until = slot.ends_at + timedelta(minutes=service.buffer_minutes)
    a.timezone = tenant.timezone
    if before != state_values(a):
        a.updated_at = datetime.now(UTC)
        _event(db, a, "rescheduled", member.user_id, {"before": before, "after": state_values(a)})
    await db.flush()
    return a


TRANSITIONS = {
    "requested": {"confirmed", "cancelled"},
    "confirmed": {"completed", "no_show", "cancelled"},
}


def validate_transition(old: str, new: str, starts_at: datetime, now: datetime):
    if old == new:
        return
    if new not in TRANSITIONS.get(old, set()):
        raise members.ConflictError("Cambio de estado no permitido")
    if new == "confirmed" and starts_at <= now:
        raise members.ConflictError("La hora solicitada ya pasó")
    if new in ("completed", "no_show") and starts_at > now:
        raise members.ConflictError("La cita aún no ha comenzado")


async def change_status(db, tenant, member, appointment_id, body: StatusChange):
    await lock_settings(db, tenant)
    a = await appointment_for(db, tenant.id, appointment_id)
    _check_revision(a, body.expected_updated_at)
    validate_transition(a.status, body.status, a.starts_at, datetime.now(UTC))
    if a.status != body.status:
        old = a.status
        a.status = body.status
        a.updated_at = datetime.now(UTC)
        _event(db, a, "status_changed", member.user_id, {"before": old, "after": a.status})
    await db.flush()
    return a


def _view(a: Appointment, contact: Contact) -> AppointmentView:
    name = (
        contact.crm_name
        or contact.display_name
        or contact.crm_phone
        or contact.phone_e164
        or "Cliente"
    )
    return AppointmentView(
        **{key: getattr(a, key) for key in AppointmentView.model_fields if key != "contact_name"},
        contact_name=name,
    )


async def detail(db, tenant_id, a: Appointment) -> Detail:
    contact = await contact_for(db, tenant_id, a.contact_id)
    events = list(
        await db.scalars(
            select(AppointmentEvent)
            .where(AppointmentEvent.tenant_id == tenant_id, AppointmentEvent.appointment_id == a.id)
            .order_by(AppointmentEvent.created_at.desc(), AppointmentEvent.id.desc())
            .limit(200)
        )
    )
    return Detail(
        **_view(a, contact).model_dump(), events=[EventView.model_validate(e) for e in events]
    )


async def list_appointments(
    db,
    tenant: Tenant,
    *,
    contact_id=None,
    conversation_id=None,
    service_id=None,
    status=None,
    date_from=None,
    date_to=None,
    period="all",
    limit=100,
    offset=0,
):
    q = (
        select(Appointment, Contact)
        .join(Contact, Contact.id == Appointment.contact_id)
        .where(Appointment.tenant_id == tenant.id, Contact.tenant_id == tenant.id)
    )
    for column, value in (
        (Appointment.contact_id, contact_id),
        (Appointment.conversation_id, conversation_id),
        (Appointment.service_id, service_id),
        (Appointment.status, status),
    ):
        if value is not None:
            q = q.where(column == value)
    tz = ZoneInfo(tenant.timezone)
    if date_from and date_to and date_from > date_to:
        raise members.InvalidInputError("El rango de fechas no es válido")
    if date_from:
        q = q.where(Appointment.starts_at >= datetime.combine(date_from, time.min, tz))
    if date_to:
        q = q.where(
            Appointment.starts_at < datetime.combine(date_to + timedelta(days=1), time.min, tz)
        )
    now = datetime.now(UTC)
    if period == "upcoming":
        q = q.where(Appointment.starts_at >= now)
    elif period == "past":
        q = q.where(Appointment.starts_at < now)
    order = Appointment.starts_at.desc() if period == "past" else Appointment.starts_at.asc()
    rows = (
        await db.execute(q.order_by(order, Appointment.id).offset(offset).limit(limit + 1))
    ).all()
    return Page(
        items=[_view(a, c) for a, c in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )
