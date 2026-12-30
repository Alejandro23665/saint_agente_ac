"""Servicio de seguimiento automático comercial (Fase 2 · Módulo 02).

- Reglas configurables por empresa: disparador, espera, horario, plantilla, revisión previa
  y límites por contacto/objetivo para evitar secuencias insistentes.
- Cola persistente e idempotente (followup_jobs) aislada por empresa (RLS).
- Validación estricta de consentimiento, bajas (opted_out_at), ventana 24 h de Instagram,
  horario de atención en zona horaria del negocio y estado del canal antes de programar y
  antes de enviar.
- Cancelación automática inmediata ante respuesta del cliente, baja, toma humana, cambio/cierre
  de oportunidad o pausa de regla.
- Reintentos acotados ante fallos transitorios; nunca reintenta indefinidamente.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.models import (
    ChannelInstance,
    Contact,
    Conversation,
    FollowupJob,
    FollowupRule,
    Message,
    SalesOpportunity,
    SalesPipeline,
    SalesStage,
    Tenant,
)
from app.models.enums import (
    Channel,
    ConversationMode,
    ConversationStatus,
    InstanceStatus,
    MessageDirection,
    SenderType,
)
from app.services import audit, crm, hours, outbound, subscription
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

logger = logging.getLogger(__name__)

TriggerType = Literal["conversation_no_reply", "opportunity_inactive"]
FollowupStatus = Literal["pending_review", "scheduled", "sending", "sent", "cancelled", "failed"]
ChannelName = Literal["whatsapp", "instagram"]

NameText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
DescText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]
TemplateText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)
]
ReasonText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]

HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
ACTIVE_JOB_STATUSES = ("pending_review", "scheduled", "sending")


def _parse_hhmm(value: str | None) -> time | None:
    if value is None:
        return None
    m = HHMM_RE.match(value.strip())
    if not m:
        raise InvalidInputError(f"Hora no válida: {value!r} (usa formato HH:MM, ej. 09:00)")
    return time(int(m.group(1)), int(m.group(2)))


class FollowupRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NameText
    description: DescText | None = None
    is_active: bool = True
    trigger_type: TriggerType
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    channels: list[ChannelName] = Field(default_factory=list, max_length=2)
    delay_minutes: int = Field(default=1440, ge=15, le=43200)
    respect_business_hours: bool = True
    schedule_window_start: str | None = None
    schedule_window_end: str | None = None
    message_template: TemplateText
    requires_review: bool = True
    max_per_target: int = Field(default=1, ge=1, le=3)
    cooldown_hours: int = Field(default=24, ge=1, le=720)
    max_attempts: int = Field(default=3, ge=1, le=5)

    @model_validator(mode="after")
    def validate_rule(self) -> FollowupRuleInput:
        if (self.schedule_window_start is None) != (self.schedule_window_end is None):
            raise ValueError("Define tanto hora de inicio como hora de fin de la ventana horaria")
        if self.schedule_window_start and self.schedule_window_end:
            start = _parse_hhmm(self.schedule_window_start)
            end = _parse_hhmm(self.schedule_window_end)
            if start is not None and end is not None and start >= end:
                raise ValueError("La hora de fin debe ser posterior a la hora de inicio")
        if self.trigger_type != "opportunity_inactive":
            self.pipeline_id = None
            self.stage_id = None
        self.channels = list(dict.fromkeys(self.channels))
        return self


class FollowupRulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NameText | None = None
    description: DescText | None = None
    is_active: bool | None = None
    trigger_type: TriggerType | None = None
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    channels: list[ChannelName] | None = Field(default=None, max_length=2)
    delay_minutes: int | None = Field(default=None, ge=15, le=43200)
    respect_business_hours: bool | None = None
    schedule_window_start: str | None = None
    schedule_window_end: str | None = None
    message_template: TemplateText | None = None
    requires_review: bool | None = None
    max_per_target: int | None = Field(default=None, ge=1, le=3)
    cooldown_hours: int | None = Field(default=None, ge=1, le=720)
    max_attempts: int | None = Field(default=None, ge=1, le=5)


class ApproveFollowupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: TemplateText | None = None
    scheduled_for: datetime | None = None


class CancelFollowupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReasonText | None = None


class FollowupRuleView(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    trigger_type: TriggerType
    pipeline_id: uuid.UUID | None
    pipeline_name: str | None = None
    stage_id: uuid.UUID | None
    stage_name: str | None = None
    channels: list[str]
    delay_minutes: int
    respect_business_hours: bool
    schedule_window_start: str | None
    schedule_window_end: str | None
    message_template: str
    requires_review: bool
    max_per_target: int
    cooldown_hours: int
    max_attempts: int
    pending_count: int = 0
    sent_count: int = 0
    created_at: datetime
    updated_at: datetime


class FollowupJobView(BaseModel):
    id: uuid.UUID
    rule_id: uuid.UUID
    rule_name: str
    contact_id: uuid.UUID
    contact_name: str
    conversation_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    opportunity_title: str | None
    outbound_message_id: uuid.UUID | None
    channel: ChannelName
    trigger_type: TriggerType
    step_number: int
    status: FollowupStatus
    rendered_body: str
    scheduled_for: datetime
    attempts: int
    max_attempts: int
    last_error: str | None
    cancel_reason: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FollowupCounts(BaseModel):
    pending_review: int = 0
    scheduled: int = 0
    sending: int = 0
    sent: int = 0
    cancelled: int = 0
    failed: int = 0
    active_rules: int = 0
    total_rules: int = 0


class PauseAllResult(BaseModel):
    rules_paused: int
    jobs_cancelled: int


def _safe_tz(timezone: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(timezone or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _in_custom_window(local_dt: datetime, start: time | None, end: time | None) -> bool:
    if start is None or end is None:
        return True
    now_t = local_dt.time().replace(tzinfo=None)
    return start <= now_t < end


def is_time_allowed(
    at: datetime,
    business_hours: dict | None,
    timezone: str | None,
    *,
    respect_business_hours: bool,
    window_start: str | None,
    window_end: str | None,
) -> bool:
    """Evalúa si un instante UTC cae dentro del horario de la empresa y la ventana de la regla."""
    tz = _safe_tz(timezone)
    if respect_business_hours and not hours.is_open(business_hours, tz.key, at):
        return False
    start = _parse_hhmm(window_start)
    end = _parse_hhmm(window_end)
    return _in_custom_window(at.astimezone(tz), start, end)


def next_allowed_time(
    at: datetime,
    business_hours: dict | None,
    timezone: str | None,
    *,
    respect_business_hours: bool,
    window_start: str | None,
    window_end: str | None,
) -> datetime:
    """Devuelve `at` si está en horario permitido, o el próximo minuto hábil (hasta 7 días)."""
    if is_time_allowed(
        at,
        business_hours,
        timezone,
        respect_business_hours=respect_business_hours,
        window_start=window_start,
        window_end=window_end,
    ):
        return at

    tz = _safe_tz(timezone)
    local = at.astimezone(tz).replace(second=0, microsecond=0)
    custom_start = _parse_hhmm(window_start)
    custom_end = _parse_hhmm(window_end)
    days_cfg = (business_hours or {}).get("days") if respect_business_hours else None

    for day_offset in range(0, 8):
        candidate_date = (local + timedelta(days=day_offset)).date()
        day_key = hours.DAYS[candidate_date.weekday()]

        if days_cfg:
            raw_ranges = days_cfg.get(day_key, [])
            if not raw_ranges:
                continue
            ranges = [(hours._parse(s, day_key), hours._parse(e, day_key)) for s, e in raw_ranges]
        else:
            ranges = [(time(0, 0), time.max)]

        for r_start, r_end in ranges:
            eff_start = max(r_start, custom_start) if custom_start else r_start
            eff_end = min(r_end, custom_end) if custom_end else r_end
            if eff_start >= eff_end:
                continue
            start_dt = datetime.combine(candidate_date, eff_start, tzinfo=tz)
            end_dt = datetime.combine(
                candidate_date,
                time(23, 59, 59) if eff_end == time.max else eff_end,
                tzinfo=tz,
            )
            if day_offset == 0:
                if local >= end_dt:
                    continue
                chosen = max(local, start_dt)
            else:
                chosen = start_dt
            return chosen.astimezone(UTC)

    # Si el negocio tiene todos los días vacíos en horario, aplazar 24 h.
    return at + timedelta(hours=24)


def render_template(
    template: str,
    *,
    contact_name: str | None = None,
    company_name: str | None = None,
    opportunity_title: str | None = None,
    stage_name: str | None = None,
) -> str:
    """Reemplaza variables conocidas sin ejecutar formatos arbitrarios."""
    first_name = (contact_name or "").strip().split(" ", 1)[0] or "hola"
    replacements = {
        "{nombre}": first_name,
        "{empresa}": (company_name or "").strip(),
        "{oportunidad}": (opportunity_title or "").strip(),
        "{etapa}": (stage_name or "").strip(),
    }
    text_out = template
    for key, val in replacements.items():
        text_out = text_out.replace(key, val)
    return " ".join(text_out.split())[:1000]


def _contact_label(contact: Contact) -> str:
    return (
        contact.crm_name
        or contact.display_name
        or contact.phone_e164
        or contact.external_id
        or "Cliente"
    )


async def _validate_pipeline_stage(
    session: AsyncSession,
    pipeline_id: uuid.UUID | None,
    stage_id: uuid.UUID | None,
) -> None:
    if pipeline_id is not None:
        pipe = await session.get(SalesPipeline, pipeline_id)
        if pipe is None:
            raise NotFoundError("No encontramos ese embudo")
    if stage_id is not None:
        stage = await session.get(SalesStage, stage_id)
        if stage is None:
            raise NotFoundError("No encontramos esa etapa")
        if pipeline_id is not None and stage.pipeline_id != pipeline_id:
            raise InvalidInputError("La etapa no pertenece al embudo seleccionado")


async def _serialize_rules(
    session: AsyncSession, rules: list[FollowupRule]
) -> list[FollowupRuleView]:
    if not rules:
        return []
    rule_ids = [r.id for r in rules]
    pipe_ids = {r.pipeline_id for r in rules if r.pipeline_id}
    stage_ids = {r.stage_id for r in rules if r.stage_id}

    pipes: dict[uuid.UUID, str] = {}
    if pipe_ids:
        rows = (
            await session.execute(
                select(SalesPipeline.id, SalesPipeline.name).where(SalesPipeline.id.in_(pipe_ids))
            )
        ).all()
        pipes = {row.id: row.name for row in rows}

    stages: dict[uuid.UUID, str] = {}
    if stage_ids:
        rows = (
            await session.execute(
                select(SalesStage.id, SalesStage.name).where(SalesStage.id.in_(stage_ids))
            )
        ).all()
        stages = {row.id: row.name for row in rows}

    counts_rows = (
        await session.execute(
            select(FollowupJob.rule_id, FollowupJob.status, func.count(FollowupJob.id))
            .where(FollowupJob.rule_id.in_(rule_ids))
            .group_by(FollowupJob.rule_id, FollowupJob.status)
        )
    ).all()
    pending_map: dict[uuid.UUID, int] = {}
    sent_map: dict[uuid.UUID, int] = {}
    for rid, status, cnt in counts_rows:
        if status in ("pending_review", "scheduled", "sending"):
            pending_map[rid] = pending_map.get(rid, 0) + int(cnt)
        elif status == "sent":
            sent_map[rid] = sent_map.get(rid, 0) + int(cnt)

    return [
        FollowupRuleView(
            id=r.id,
            name=r.name,
            description=r.description,
            is_active=r.is_active,
            trigger_type=r.trigger_type,  # type: ignore[arg-type]
            pipeline_id=r.pipeline_id,
            pipeline_name=pipes.get(r.pipeline_id) if r.pipeline_id else None,
            stage_id=r.stage_id,
            stage_name=stages.get(r.stage_id) if r.stage_id else None,
            channels=list(r.channels or []),
            delay_minutes=r.delay_minutes,
            respect_business_hours=r.respect_business_hours,
            schedule_window_start=r.schedule_window_start,
            schedule_window_end=r.schedule_window_end,
            message_template=r.message_template,
            requires_review=r.requires_review,
            max_per_target=r.max_per_target,
            cooldown_hours=r.cooldown_hours,
            max_attempts=r.max_attempts,
            pending_count=pending_map.get(r.id, 0),
            sent_count=sent_map.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rules
    ]


async def list_rules(session: AsyncSession) -> list[FollowupRuleView]:
    rows = list(
        (
            await session.scalars(
                select(FollowupRule).order_by(
                    FollowupRule.is_active.desc(), FollowupRule.created_at.desc()
                )
            )
        ).all()
    )
    return await _serialize_rules(session, rows)


async def create_rule(
    session: AsyncSession, member: Member, body: FollowupRuleInput
) -> FollowupRuleView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden configurar seguimientos")
    await _validate_pipeline_stage(session, body.pipeline_id, body.stage_id)
    rule = FollowupRule(
        tenant_id=member.tenant_id,
        name=body.name,
        description=body.description,
        is_active=body.is_active,
        trigger_type=body.trigger_type,
        pipeline_id=body.pipeline_id,
        stage_id=body.stage_id,
        channels=list(body.channels),
        delay_minutes=body.delay_minutes,
        respect_business_hours=body.respect_business_hours,
        schedule_window_start=body.schedule_window_start,
        schedule_window_end=body.schedule_window_end,
        message_template=body.message_template,
        requires_review=body.requires_review,
        max_per_target=body.max_per_target,
        cooldown_hours=body.cooldown_hours,
        max_attempts=body.max_attempts,
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(rule)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una regla de seguimiento con ese nombre") from exc
    await session.refresh(rule)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup_rule.created",
        entity_type="followup_rule",
        entity_id=rule.id,
        diff={"name": rule.name, "trigger_type": rule.trigger_type},
    )
    return (await _serialize_rules(session, [rule]))[0]


async def update_rule(
    session: AsyncSession, member: Member, rule_id: uuid.UUID, body: FollowupRulePatch
) -> FollowupRuleView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden editar seguimientos")
    rule = await session.get(FollowupRule, rule_id, with_for_update=True)
    if rule is None:
        raise NotFoundError("No encontramos esa regla de seguimiento")

    changes = body.model_dump(exclude_unset=True)
    next_trigger = changes.get("trigger_type", rule.trigger_type)
    next_pipe = changes.get("pipeline_id", rule.pipeline_id)
    next_stage = changes.get("stage_id", rule.stage_id)
    if next_trigger != "opportunity_inactive":
        next_pipe = None
        next_stage = None
        changes["pipeline_id"] = None
        changes["stage_id"] = None
    await _validate_pipeline_stage(session, next_pipe, next_stage)

    next_start = changes.get("schedule_window_start", rule.schedule_window_start)
    next_end = changes.get("schedule_window_end", rule.schedule_window_end)
    if (next_start is None) != (next_end is None):
        raise InvalidInputError(
            "Define tanto hora de inicio como hora de fin de la ventana horaria"
        )
    if next_start and next_end:
        s_t = _parse_hhmm(next_start)
        e_t = _parse_hhmm(next_end)
        if s_t is not None and e_t is not None and s_t >= e_t:
            raise InvalidInputError("La hora de fin debe ser posterior a la hora de inicio")

    if "channels" in changes and changes["channels"] is not None:
        changes["channels"] = list(dict.fromkeys(changes["channels"]))

    for field, val in changes.items():
        setattr(rule, field, val)
    rule.updated_by = member.user_id

    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una regla de seguimiento con ese nombre") from exc
    await session.refresh(rule)

    cancelled = 0
    if changes.get("is_active") is False:
        cancelled = await cancel_for_rule(
            session, rule.id, "rule_disabled", actor_user_id=member.user_id
        )

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup_rule.updated",
        entity_type="followup_rule",
        entity_id=rule.id,
        diff={"fields": sorted(changes.keys()), "jobs_cancelled": cancelled},
    )
    return (await _serialize_rules(session, [rule]))[0]


async def delete_rule(session: AsyncSession, member: Member, rule_id: uuid.UUID) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden eliminar seguimientos")
    rule = await session.get(FollowupRule, rule_id, with_for_update=True)
    if rule is None:
        raise NotFoundError("No encontramos esa regla de seguimiento")
    name = rule.name
    await cancel_for_rule(session, rule.id, "rule_deleted", actor_user_id=member.user_id)
    await session.delete(rule)
    await session.flush()
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup_rule.deleted",
        entity_type="followup_rule",
        entity_id=rule_id,
        diff={"name": name},
    )


async def pause_all(session: AsyncSession, member: Member) -> PauseAllResult:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden pausar los seguimientos")
    rules_res = await session.execute(
        update(FollowupRule)
        .where(FollowupRule.is_active.is_(True))
        .values(is_active=False, updated_by=member.user_id)
    )
    jobs_res = await session.execute(
        update(FollowupJob)
        .where(FollowupJob.status.in_(("pending_review", "scheduled")))
        .values(
            status="cancelled",
            cancel_reason="paused_by_user",
            cancelled_by=member.user_id,
        )
    )
    result = PauseAllResult(
        rules_paused=int(rules_res.rowcount or 0),
        jobs_cancelled=int(jobs_res.rowcount or 0),
    )
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup.paused_all",
        entity_type="tenant",
        entity_id=member.tenant_id,
        diff=result.model_dump(),
    )
    return result


async def get_counts(session: AsyncSession) -> FollowupCounts:
    job_rows = (
        await session.execute(
            select(FollowupJob.status, func.count(FollowupJob.id)).group_by(FollowupJob.status)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in job_rows}
    rule_rows = (
        await session.execute(
            select(FollowupRule.is_active, func.count(FollowupRule.id)).group_by(
                FollowupRule.is_active
            )
        )
    ).all()
    active_rules = sum(int(c) for active, c in rule_rows if active)
    total_rules = sum(int(c) for _, c in rule_rows)
    return FollowupCounts(
        pending_review=counts.get("pending_review", 0),
        scheduled=counts.get("scheduled", 0),
        sending=counts.get("sending", 0),
        sent=counts.get("sent", 0),
        cancelled=counts.get("cancelled", 0),
        failed=counts.get("failed", 0),
        active_rules=active_rules,
        total_rules=total_rules,
    )


async def _serialize_jobs(session: AsyncSession, jobs: list[FollowupJob]) -> list[FollowupJobView]:
    if not jobs:
        return []
    rule_ids = {j.rule_id for j in jobs}
    contact_ids = {j.contact_id for j in jobs}
    opp_ids = {j.opportunity_id for j in jobs if j.opportunity_id}

    rule_names = dict(
        (
            await session.execute(
                select(FollowupRule.id, FollowupRule.name).where(FollowupRule.id.in_(rule_ids))
            )
        ).all()
    )
    contacts = {
        c.id: _contact_label(c)
        for c in (
            await session.scalars(select(Contact).where(Contact.id.in_(contact_ids)))
        ).all()
    }
    opp_titles: dict[uuid.UUID, str] = {}
    if opp_ids:
        opp_titles = dict(
            (
                await session.execute(
                    select(SalesOpportunity.id, SalesOpportunity.title).where(
                        SalesOpportunity.id.in_(opp_ids)
                    )
                )
            ).all()
        )

    return [
        FollowupJobView(
            id=j.id,
            rule_id=j.rule_id,
            rule_name=rule_names.get(j.rule_id, "Regla"),
            contact_id=j.contact_id,
            contact_name=contacts.get(j.contact_id, "Cliente"),
            conversation_id=j.conversation_id,
            opportunity_id=j.opportunity_id,
            opportunity_title=opp_titles.get(j.opportunity_id) if j.opportunity_id else None,
            outbound_message_id=j.outbound_message_id,
            channel=j.channel,  # type: ignore[arg-type]
            trigger_type=j.trigger_type,  # type: ignore[arg-type]
            step_number=j.step_number,
            status=j.status,  # type: ignore[arg-type]
            rendered_body=j.rendered_body,
            scheduled_for=j.scheduled_for,
            attempts=j.attempts,
            max_attempts=j.max_attempts,
            last_error=j.last_error,
            cancel_reason=j.cancel_reason,
            reviewed_by=j.reviewed_by,
            reviewed_at=j.reviewed_at,
            sent_at=j.sent_at,
            created_at=j.created_at,
            updated_at=j.updated_at,
        )
        for j in jobs
    ]


async def list_jobs(
    session: AsyncSession,
    *,
    status: FollowupStatus | None = None,
    rule_id: uuid.UUID | None = None,
    channel: ChannelName | None = None,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[FollowupJobView]:
    stmt = select(FollowupJob)
    if status is not None:
        stmt = stmt.where(FollowupJob.status == status)
    if rule_id is not None:
        stmt = stmt.where(FollowupJob.rule_id == rule_id)
    if channel is not None:
        stmt = stmt.where(FollowupJob.channel == channel)
    if contact_id is not None:
        stmt = stmt.where(FollowupJob.contact_id == contact_id)
    if conversation_id is not None:
        stmt = stmt.where(FollowupJob.conversation_id == conversation_id)
    if opportunity_id is not None:
        stmt = stmt.where(FollowupJob.opportunity_id == opportunity_id)

    order_col = (
        FollowupJob.scheduled_for.asc()
        if status in ("pending_review", "scheduled")
        else FollowupJob.updated_at.desc()
    )
    rows = list((await session.scalars(stmt.order_by(order_col).limit(limit))).all())
    return await _serialize_jobs(session, rows)


async def approve_job(
    session: AsyncSession,
    member: Member,
    job_id: uuid.UUID,
    body: ApproveFollowupInput,
) -> FollowupJobView:
    job = await session.get(FollowupJob, job_id, with_for_update=True)
    if job is None:
        raise NotFoundError("No encontramos ese seguimiento")
    if job.status not in ("pending_review", "scheduled"):
        raise ConflictError("Solo se pueden revisar o editar seguimientos pendientes o programados")

    contact = await session.get(Contact, job.contact_id)
    if contact is None or contact.blocked or contact.is_group or contact.opted_out_at is not None:
        job.status = "cancelled"
        job.cancel_reason = "contact_ineligible"
        job.cancelled_by = member.user_id
        await session.flush()
        raise ConflictError(
            "El contacto ya no es elegible (baja o bloqueado); seguimiento cancelado"
        )

    rule = await session.get(FollowupRule, job.rule_id)
    tenant = await session.get(Tenant, member.tenant_id)
    now = datetime.now(UTC)

    if body.message is not None:
        job.rendered_body = body.message
    target_time = body.scheduled_for or max(job.scheduled_for, now)
    if rule is not None and tenant is not None:
        target_time = next_allowed_time(
            target_time,
            tenant.business_hours,
            tenant.timezone,
            respect_business_hours=rule.respect_business_hours,
            window_start=rule.schedule_window_start,
            window_end=rule.schedule_window_end,
        )
    job.scheduled_for = target_time
    job.status = "scheduled"
    job.reviewed_by = member.user_id
    job.reviewed_at = now
    await session.flush()
    await session.refresh(job)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup.approved",
        entity_type="followup_job",
        entity_id=job.id,
        diff={"scheduled_for": job.scheduled_for.isoformat()},
    )
    return (await _serialize_jobs(session, [job]))[0]


async def cancel_job(
    session: AsyncSession,
    member: Member,
    job_id: uuid.UUID,
    body: CancelFollowupInput | None = None,
) -> FollowupJobView:
    job = await session.get(FollowupJob, job_id, with_for_update=True)
    if job is None:
        raise NotFoundError("No encontramos ese seguimiento")
    if job.status not in ("pending_review", "scheduled"):
        raise ConflictError("Solo se pueden cancelar seguimientos pendientes o programados")
    job.status = "cancelled"
    job.cancel_reason = (body.reason if body and body.reason else "cancelled_by_user")[:200]
    job.cancelled_by = member.user_id
    await session.flush()
    await session.refresh(job)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="followup.cancelled",
        entity_type="followup_job",
        entity_id=job.id,
        diff={"reason": job.cancel_reason},
    )
    return (await _serialize_jobs(session, [job]))[0]


# ---------------------------------------------------------------------------
# Hooks de cancelación automática (invocados desde ingest, inbox, crm, pipelines)
# ---------------------------------------------------------------------------


async def cancel_for_conversation(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    reason: str,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    res = await session.execute(
        update(FollowupJob)
        .where(
            FollowupJob.conversation_id == conversation_id,
            FollowupJob.status.in_(("pending_review", "scheduled")),
        )
        .values(status="cancelled", cancel_reason=reason[:200], cancelled_by=actor_user_id)
    )
    return int(res.rowcount or 0)


async def cancel_for_contact(
    session: AsyncSession,
    contact_id: uuid.UUID,
    reason: str,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    res = await session.execute(
        update(FollowupJob)
        .where(
            FollowupJob.contact_id == contact_id,
            FollowupJob.status.in_(("pending_review", "scheduled")),
        )
        .values(status="cancelled", cancel_reason=reason[:200], cancelled_by=actor_user_id)
    )
    return int(res.rowcount or 0)


async def cancel_for_opportunity(
    session: AsyncSession,
    opportunity_id: uuid.UUID,
    reason: str,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    res = await session.execute(
        update(FollowupJob)
        .where(
            FollowupJob.opportunity_id == opportunity_id,
            FollowupJob.status.in_(("pending_review", "scheduled")),
        )
        .values(status="cancelled", cancel_reason=reason[:200], cancelled_by=actor_user_id)
    )
    return int(res.rowcount or 0)


async def cancel_for_rule(
    session: AsyncSession,
    rule_id: uuid.UUID,
    reason: str,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    res = await session.execute(
        update(FollowupJob)
        .where(
            FollowupJob.rule_id == rule_id,
            FollowupJob.status.in_(("pending_review", "scheduled")),
        )
        .values(status="cancelled", cancel_reason=reason[:200], cancelled_by=actor_user_id)
    )
    return int(res.rowcount or 0)


# ---------------------------------------------------------------------------
# Elegibilidad, descubrimiento y ejecución en worker
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EligibilityResult:
    ok: bool
    reason: str | None = None
    conversation: Conversation | None = None
    channel: str | None = None


async def _last_inbound_at(session: AsyncSession, conversation_id: uuid.UUID) -> datetime | None:
    return await session.scalar(
        select(func.max(Message.created_at)).where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.INBOUND,
        )
    )


async def _last_message(session: AsyncSession, conversation_id: uuid.UUID) -> Message | None:
    return await session.scalar(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
    )


async def _contact_in_cooldown(
    session: AsyncSession,
    contact_id: uuid.UUID,
    cooldown_hours: int,
    now: datetime,
    *,
    exclude_job_id: uuid.UUID | None = None,
) -> bool:
    cutoff = now - timedelta(hours=cooldown_hours)
    stmt = select(FollowupJob.id).where(
        FollowupJob.contact_id == contact_id,
        or_(
            FollowupJob.status.in_(("pending_review", "scheduled", "sending")),
            (FollowupJob.status == "sent") & (FollowupJob.sent_at >= cutoff),
        ),
    )
    if exclude_job_id is not None:
        stmt = stmt.where(FollowupJob.id != exclude_job_id)
    return (await session.scalar(stmt.limit(1))) is not None


async def _check_channel_and_contact(
    session: AsyncSession,
    tenant: Tenant,
    rule: FollowupRule,
    contact: Contact,
    conversation: Conversation | None,
    now: datetime,
) -> EligibilityResult:
    if not tenant.is_active or tenant.deleted_at is not None:
        return EligibilityResult(False, "tenant_inactive")
    if not await subscription.can_bot_answer(session, tenant):
        return EligibilityResult(False, "subscription_inactive")
    if contact.blocked:
        return EligibilityResult(False, "contact_blocked")
    if contact.is_group:
        return EligibilityResult(False, "group_not_allowed")
    if contact.opted_out_at is not None:
        return EligibilityResult(False, "contact_opted_out")
    if conversation is None:
        return EligibilityResult(False, "no_conversation")
    if conversation.status != ConversationStatus.OPEN:
        return EligibilityResult(False, "conversation_closed")
    if conversation.mode != ConversationMode.BOT:
        return EligibilityResult(False, "human_taken")

    instance = await session.get(ChannelInstance, conversation.channel_instance_id)
    if instance is None or instance.deleted_at is not None:
        return EligibilityResult(False, "channel_deleted")
    if instance.status != InstanceStatus.OPEN:
        return EligibilityResult(False, "channel_disconnected")

    ch = instance.channel.value
    if rule.channels and ch not in rule.channels:
        return EligibilityResult(False, "channel_excluded")

    if instance.channel == Channel.INSTAGRAM:
        last_in = await _last_inbound_at(session, conversation.id)
        if last_in is None or (now - last_in) >= outbound.IG_WINDOW:
            return EligibilityResult(False, "ig_window_expired")

    return EligibilityResult(True, None, conversation=conversation, channel=ch)


async def discover_for_tenant(
    tenant_id: uuid.UUID,
    *,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
    now: datetime | None = None,
) -> int:
    """Evalúa reglas activas del negocio y programa seguimientos idempotentes para candidatos."""
    now = now or datetime.now(UTC)
    created = 0

    async with tenant_session(tenant_id, factory=factory) as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None or not tenant.is_active or tenant.deleted_at is not None:
            return 0
        if not await subscription.can_bot_answer(session, tenant):
            return 0

        rules = list(
            (
                await session.scalars(
                    select(FollowupRule).where(FollowupRule.is_active.is_(True))
                )
            ).all()
        )
        if not rules:
            return 0

        for rule in rules:
            if rule.trigger_type == "conversation_no_reply":
                created += await _discover_conversations(session, tenant, rule, now)
            elif rule.trigger_type == "opportunity_inactive":
                created += await _discover_opportunities(session, tenant, rule, now)
    return created


async def _discover_conversations(
    session: AsyncSession,
    tenant: Tenant,
    rule: FollowupRule,
    now: datetime,
) -> int:
    cutoff = now - timedelta(minutes=rule.delay_minutes)
    convs = list(
        (
            await session.scalars(
                select(Conversation)
                .where(
                    Conversation.status == ConversationStatus.OPEN,
                    Conversation.mode == ConversationMode.BOT,
                    Conversation.last_message_at.is_not(None),
                    Conversation.last_message_at <= cutoff,
                )
                .order_by(Conversation.last_message_at.asc())
                .limit(50)
            )
        ).all()
    )
    created = 0
    for conv in convs:
        last_msg = await _last_message(session, conv.id)
        if last_msg is None or last_msg.direction != MessageDirection.OUTBOUND:
            continue
        contact = await session.get(Contact, conv.contact_id)
        if contact is None:
            continue

        elig = await _check_channel_and_contact(session, tenant, rule, contact, conv, now)
        if not elig.ok or elig.channel is None:
            continue

        if await _contact_in_cooldown(session, contact.id, rule.cooldown_hours, now):
            continue

        prior_count = int(
            await session.scalar(
                select(func.count(FollowupJob.id)).where(
                    FollowupJob.rule_id == rule.id,
                    FollowupJob.conversation_id == conv.id,
                    FollowupJob.status != "cancelled",
                )
            )
            or 0
        )
        if prior_count >= rule.max_per_target:
            continue

        step_number = prior_count + 1
        idem = f"{rule.id}:conv:{conv.id}:msg:{last_msg.id}:step:{step_number}"
        scheduled_for = next_allowed_time(
            now,
            tenant.business_hours,
            tenant.timezone,
            respect_business_hours=rule.respect_business_hours,
            window_start=rule.schedule_window_start,
            window_end=rule.schedule_window_end,
        )
        rendered = render_template(
            rule.message_template,
            contact_name=_contact_label(contact),
            company_name=contact.company or tenant.name,
        )
        res = await session.execute(
            insert(FollowupJob)
            .values(
                tenant_id=tenant.id,
                rule_id=rule.id,
                contact_id=contact.id,
                conversation_id=conv.id,
                opportunity_id=None,
                channel=elig.channel,
                trigger_type=rule.trigger_type,
                step_number=step_number,
                idempotency_key=idem,
                status="pending_review" if rule.requires_review else "scheduled",
                rendered_body=rendered,
                scheduled_for=scheduled_for,
                max_attempts=rule.max_attempts,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
        )
        if res.rowcount:
            created += 1
    return created


async def _discover_opportunities(
    session: AsyncSession,
    tenant: Tenant,
    rule: FollowupRule,
    now: datetime,
) -> int:
    cutoff = now - timedelta(minutes=rule.delay_minutes)
    stmt = select(SalesOpportunity).where(
        SalesOpportunity.status == "open",
        SalesOpportunity.updated_at <= cutoff,
    )
    if rule.pipeline_id is not None:
        stmt = stmt.where(SalesOpportunity.pipeline_id == rule.pipeline_id)
    if rule.stage_id is not None:
        stmt = stmt.where(SalesOpportunity.stage_id == rule.stage_id)

    opps = list(
        (await session.scalars(stmt.order_by(SalesOpportunity.updated_at.asc()).limit(50))).all()
    )
    created = 0
    for opp in opps:
        contact = await session.get(Contact, opp.contact_id)
        if contact is None:
            continue

        conv: Conversation | None = None
        if opp.conversation_id is not None:
            conv = await session.get(Conversation, opp.conversation_id)
        if conv is None:
            conv = await session.scalar(
                select(Conversation)
                .where(
                    Conversation.contact_id == contact.id,
                    Conversation.status == ConversationStatus.OPEN,
                )
                .order_by(Conversation.last_message_at.desc().nullslast())
                .limit(1)
            )

        elig = await _check_channel_and_contact(session, tenant, rule, contact, conv, now)
        if not elig.ok or elig.conversation is None or elig.channel is None:
            continue

        if await _contact_in_cooldown(session, contact.id, rule.cooldown_hours, now):
            continue

        prior_count = int(
            await session.scalar(
                select(func.count(FollowupJob.id)).where(
                    FollowupJob.rule_id == rule.id,
                    FollowupJob.opportunity_id == opp.id,
                    FollowupJob.status != "cancelled",
                )
            )
            or 0
        )
        if prior_count >= rule.max_per_target:
            continue

        stage = await session.get(SalesStage, opp.stage_id)
        step_number = prior_count + 1
        idem = f"{rule.id}:opp:{opp.id}:stage:{opp.stage_id}:step:{step_number}"
        scheduled_for = next_allowed_time(
            now,
            tenant.business_hours,
            tenant.timezone,
            respect_business_hours=rule.respect_business_hours,
            window_start=rule.schedule_window_start,
            window_end=rule.schedule_window_end,
        )
        rendered = render_template(
            rule.message_template,
            contact_name=_contact_label(contact),
            company_name=contact.company or tenant.name,
            opportunity_title=opp.title,
            stage_name=stage.name if stage else None,
        )
        res = await session.execute(
            insert(FollowupJob)
            .values(
                tenant_id=tenant.id,
                rule_id=rule.id,
                contact_id=contact.id,
                conversation_id=elig.conversation.id,
                opportunity_id=opp.id,
                channel=elig.channel,
                trigger_type=rule.trigger_type,
                step_number=step_number,
                idempotency_key=idem,
                status="pending_review" if rule.requires_review else "scheduled",
                rendered_body=rendered,
                scheduled_for=scheduled_for,
                max_attempts=rule.max_attempts,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
        )
        if res.rowcount:
            created += 1
    return created


async def find_active_tenants(
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory, limit: int = 100
) -> list[uuid.UUID]:
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT tenant_id FROM active_followup_tenants(:n)"), {"n": limit}
            )
        ).all()
    return [row.tenant_id for row in rows]


async def find_due_jobs(
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory, limit: int = 50
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT job_id, tenant_id FROM due_followup_jobs(:n)"), {"n": limit}
            )
        ).all()
    return [(row.job_id, row.tenant_id) for row in rows]


async def execute_due_job(
    job_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
    now: datetime | None = None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Ejecuta un seguimiento vencido revalidando todas las políticas antes de encolar el envío.

    Devuelve (conversation_id, outbound_message_id) cuando se encola un envío real.
    """
    now = now or datetime.now(UTC)

    async with tenant_session(tenant_id, factory=factory) as session:
        job = await session.scalar(
            select(FollowupJob)
            .where(FollowupJob.id == job_id, FollowupJob.status == "scheduled")
            .with_for_update(skip_locked=True)
        )
        if job is None or job.scheduled_for > now:
            return None, None

        tenant = await session.get(Tenant, tenant_id)
        rule = await session.get(FollowupRule, job.rule_id)
        contact = await session.get(Contact, job.contact_id)
        conv = await session.get(Conversation, job.conversation_id) if job.conversation_id else None

        if tenant is None or rule is None or not rule.is_active:
            job.status = "cancelled"
            job.cancel_reason = "rule_disabled"
            return None, None

        if contact is None:
            job.status = "cancelled"
            job.cancel_reason = "contact_missing"
            return None, None

        if job.opportunity_id is not None:
            opp = await session.get(SalesOpportunity, job.opportunity_id)
            if opp is None or opp.status != "open":
                job.status = "cancelled"
                job.cancel_reason = "opportunity_closed"
                return None, None
            if rule.stage_id is not None and opp.stage_id != rule.stage_id:
                job.status = "cancelled"
                job.cancel_reason = "opportunity_changed"
                return None, None

        elig = await _check_channel_and_contact(session, tenant, rule, contact, conv, now)
        if not elig.ok or elig.conversation is None:
            job.status = "cancelled"
            job.cancel_reason = elig.reason or "ineligible"
            return None, None

        if job.trigger_type == "conversation_no_reply":
            last_msg = await _last_message(session, elig.conversation.id)
            if last_msg is None or last_msg.direction != MessageDirection.OUTBOUND:
                job.status = "cancelled"
                job.cancel_reason = "customer_replied"
                return None, None

        # Verificar horario permitido en la zona horaria del negocio.
        if not is_time_allowed(
            now,
            tenant.business_hours,
            tenant.timezone,
            respect_business_hours=rule.respect_business_hours,
            window_start=rule.schedule_window_start,
            window_end=rule.schedule_window_end,
        ):
            job.scheduled_for = next_allowed_time(
                now,
                tenant.business_hours,
                tenant.timezone,
                respect_business_hours=rule.respect_business_hours,
                window_start=rule.schedule_window_start,
                window_end=rule.schedule_window_end,
            )
            return None, None

        if await _contact_in_cooldown(
            session, contact.id, rule.cooldown_hours, now, exclude_job_id=job.id
        ):
            job.scheduled_for = now + timedelta(hours=1)
            return None, None

        job.status = "sending"
        job.attempts += 1
        try:
            msg_id = await outbound.queue_text(
                session,
                elig.conversation.id,
                job.rendered_body,
                sender_type=SenderType.BOT,
                sender_user_id=job.reviewed_by,
            )
        except Exception as exc:
            err_msg = str(exc)[:400]
            job.last_error = err_msg
            if job.attempts >= job.max_attempts:
                job.status = "failed"
            else:
                backoff_min = 5 * (2 ** (job.attempts - 1))
                job.status = "scheduled"
                job.scheduled_for = now + timedelta(minutes=backoff_min)
            return None, None

        job.outbound_message_id = msg_id
        job.status = "sent"
        job.sent_at = now
        job.last_error = None
        audit.record(
            session,
            tenant_id=tenant_id,
            actor_user_id=job.reviewed_by,
            action="followup.sent",
            entity_type="followup_job",
            entity_id=job.id,
            diff={
                "rule_id": str(rule.id),
                "conversation_id": str(elig.conversation.id),
                "opportunity_id": str(job.opportunity_id) if job.opportunity_id else None,
                "message_id": str(msg_id),
            },
        )
        return elig.conversation.id, msg_id
