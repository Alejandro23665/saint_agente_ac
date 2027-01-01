"""Servicio de analíticas comerciales (Fase 2 — Módulo 07).

Reglas de integridad y trazabilidad:
- Todas las consultas operan dentro de `tenant_session` (RLS activo por empresa).
- Los totales se calculan directamente desde los registros reales de Saint sin
  duplicar entidades ni eventos.
- Los valores de oportunidades y cotizaciones se etiquetan explícitamente como
  estimados / no fiscales; nunca se presentan como ingresos reales ni pagos
  confirmados.
- En campañas se separan estrictamente los estados reportados por el canal
  (aceptado, entregado, leído, respondido, fallido) y se declara de forma
  explícita que no existe atribución causal verificada de ventas.
- Cada bloque indica su periodo, zona horaria del negocio, fuente y estado de
  disponibilidad (`complete`, `partial` o `unavailable`).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agenda import Appointment
from app.models.agent import Agent
from app.models.campaigns import WhatsAppCampaign, WhatsAppCampaignRecipient
from app.models.channel_instance import ChannelInstance
from app.models.commerce import Quote, SalesOrder
from app.models.conversation import Conversation
from app.models.enums import Channel, ConversationMode, MessageDirection, SenderType
from app.models.followups import FollowupJob
from app.models.message import Message
from app.models.pipelines import (
    SalesOpportunity,
    SalesOpportunityEvent,
    SalesPipeline,
    SalesStage,
)
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.models.user import User
from app.services import members

DataStatus = Literal["complete", "partial", "unavailable"]
ChannelFilter = Literal["whatsapp", "instagram", "manual", "agent", "rule"]
MAX_RANGE_DAYS = 366


class CurrencyAmount(BaseModel):
    currency: str
    amount: float
    is_estimated: bool = True


class MetricDefinition(BaseModel):
    key: str
    label: str
    source: str
    period_basis: str
    status: DataStatus
    note: str


class FilterOption(BaseModel):
    id: str
    label: str


class AnalyticsFiltersMeta(BaseModel):
    pipelines: list[FilterOption]
    owners: list[FilterOption]
    agents: list[FilterOption]
    channels: list[FilterOption]


class OpportunitiesMetrics(BaseModel):
    created_in_period: int
    open_in_period: int
    open_total_current: int
    won_in_period: int
    lost_in_period: int
    win_rate_pct: float | None
    estimated_open_value_by_currency: list[CurrencyAmount]
    estimated_won_value_by_currency: list[CurrencyAmount]
    opportunities_without_value: int
    disclaimer: str
    data_status: DataStatus


class StageFunnelMetric(BaseModel):
    stage_id: uuid.UUID
    stage_name: str
    color: str
    position: int
    current_open_count: int
    entered_count: int
    conversion_from_previous_pct: float | None
    avg_hours_in_stage: float | None
    duration_samples: int


class FunnelMetrics(BaseModel):
    pipeline_id: uuid.UUID | None
    pipeline_name: str | None
    stages: list[StageFunnelMetric]
    data_status: DataStatus
    note: str


class ResponseTimeMetrics(BaseModel):
    conversations_with_inbound: int
    conversations_replied: int
    conversations_unreplied: int
    avg_first_response_seconds: float | None
    median_first_response_seconds: float | None
    avg_bot_response_seconds: float | None
    avg_human_response_seconds: float | None
    data_status: DataStatus
    note: str


class FollowupsMetrics(BaseModel):
    total_in_period: int
    pending_review: int
    scheduled: int
    sent: int
    cancelled: int
    failed: int
    by_trigger: dict[str, int]
    by_channel: dict[str, int]
    data_status: DataStatus
    note: str


class AppointmentsMetrics(BaseModel):
    total_in_period: int
    requested: int
    confirmed: int
    completed: int
    cancelled: int
    no_show: int
    by_source: dict[str, int]
    completion_rate_pct: float | None
    data_status: DataStatus
    note: str


class QuotesOrdersMetrics(BaseModel):
    quotes_created: int
    quotes_draft: int
    quotes_sent: int
    quotes_accepted: int
    quotes_rejected: int
    quotes_expired: int
    quotes_cancelled: int
    acceptance_rate_pct: float | None
    quoted_amount_by_currency: list[CurrencyAmount]
    accepted_amount_by_currency: list[CurrencyAmount]
    orders_created: int
    orders_by_status: dict[str, int]
    orders_payment_confirmed_count: int
    disclaimer: str
    data_status: DataStatus


class CampaignsMetrics(BaseModel):
    campaigns_in_period: int
    by_status: dict[str, int]
    recipients_total: int
    pending: int
    accepted: int
    delivered: int
    read: int
    replied: int
    failed: int
    skipped: int
    cancelled: int
    delivery_rate_pct: float | None
    read_rate_pct: float | None
    attribution_available: bool
    attribution_note: str
    data_status: DataStatus
    note: str


class ChannelPerformance(BaseModel):
    channel: str
    conversations: int
    avg_first_response_seconds: float | None
    opportunities_created: int
    opportunities_won: int
    followups_sent: int


class OwnerPerformance(BaseModel):
    user_id: uuid.UUID
    name: str
    opportunities_open: int
    opportunities_won: int
    opportunities_lost: int
    estimated_won_by_currency: list[CurrencyAmount]
    conversations_assigned: int


class AgentPerformance(BaseModel):
    agent_id: uuid.UUID
    name: str
    conversations: int
    handoffs_to_human: int
    avg_first_response_seconds: float | None


class DailyMetricPoint(BaseModel):
    day: date
    conversations: int
    opportunities_created: int
    opportunities_won: int
    appointments: int
    quotes_created: int


class AnalyticsBreakdowns(BaseModel):
    by_channel: list[ChannelPerformance]
    by_owner: list[OwnerPerformance]
    by_agent: list[AgentPerformance]
    daily_series: list[DailyMetricPoint]


class AppliedFilters(BaseModel):
    date_from: date
    date_to: date
    pipeline_id: uuid.UUID | None
    channel: ChannelFilter | None
    owner_user_id: uuid.UUID | None
    agent_id: uuid.UUID | None


class AuditCountItem(BaseModel):
    label: str
    count: int


class AuditRecommendation(BaseModel):
    title: str
    detail: str
    target_path: str
    action_label: str


class WeeklyAuditSummary(BaseModel):
    top_intents: list[AuditCountItem]
    top_loss_reasons: list[AuditCountItem]
    unanswered_questions: list[str]
    negative_sentiment_count: int
    handoff_requested_count: int
    recommendations: list[AuditRecommendation]


class CommercialAnalyticsReport(BaseModel):
    timezone: str
    generated_at: datetime
    filters: AppliedFilters
    filters_meta: AnalyticsFiltersMeta
    opportunities: OpportunitiesMetrics
    funnel: FunnelMetrics
    response_time: ResponseTimeMetrics
    followups: FollowupsMetrics
    appointments: AppointmentsMetrics
    quotes_and_orders: QuotesOrdersMetrics
    campaigns: CampaignsMetrics
    breakdowns: AnalyticsBreakdowns
    weekly_audit: WeeklyAuditSummary
    definitions: list[MetricDefinition]


def _zone(name: str | None) -> tuple[ZoneInfo, str]:
    tz_name = (name or "America/Caracas").strip() or "America/Caracas"
    try:
        return ZoneInfo(tz_name), tz_name
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC"), "UTC"


def _resolve_range(
    tz: ZoneInfo, date_from: date | None, date_to: date | None
) -> tuple[date, date, datetime, datetime]:
    today_local = datetime.now(tz).date()
    end_d = date_to or today_local
    start_d = date_from or (end_d - timedelta(days=29))
    if start_d > end_d:
        raise members.InvalidInputError("La fecha inicial no puede ser posterior a la fecha final")
    if (end_d - start_d).days + 1 > MAX_RANGE_DAYS:
        raise members.InvalidInputError(f"El rango máximo permitido es de {MAX_RANGE_DAYS} días")
    start_local = datetime.combine(start_d, time.min, tzinfo=tz)
    end_local_excl = datetime.combine(end_d + timedelta(days=1), time.min, tzinfo=tz)
    return start_d, end_d, start_local.astimezone(UTC), end_local_excl.astimezone(UTC)


def _to_local_date(dt: datetime, tz: ZoneInfo) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(tz).date()


def _sum_currency(
    rows: list[tuple[str | None, Decimal | None]],
) -> list[CurrencyAmount]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for currency, amount in rows:
        if amount is None:
            continue
        code = (currency or "USD").strip().upper() or "USD"
        totals[code] += Decimal(amount)
    return [
        CurrencyAmount(currency=code, amount=round(float(val), 2), is_estimated=True)
        for code, val in sorted(totals.items())
    ]


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round((num / den) * 100.0, 1)


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 1)


async def build_commercial_report(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    pipeline_id: uuid.UUID | None = None,
    channel: ChannelFilter | None = None,
    owner_user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
) -> CommercialAnalyticsReport:
    """Construye el reporte completo de analíticas comerciales para el tenant activo."""
    tenant = await db.get(Tenant, tenant_id)
    tz, tz_name = _zone(tenant.timezone if tenant else None)
    start_d, end_d, start_utc, end_utc = _resolve_range(tz, date_from, date_to)

    # Catálogos del negocio para filtros y etiquetas de dimensiones.
    pipelines_rows = (
        (
            await db.execute(
                select(SalesPipeline).order_by(
                    SalesPipeline.is_archived, SalesPipeline.position, SalesPipeline.name
                )
            )
        )
        .scalars()
        .all()
    )
    members_rows = (
        await db.execute(
            select(User.id, User.full_name, User.email)
            .join(TenantMembership, TenantMembership.user_id == User.id)
            .where(
                TenantMembership.tenant_id == tenant_id,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .order_by(User.full_name)
        )
    ).all()
    agents_rows = (await db.execute(select(Agent).order_by(Agent.name))).scalars().all()
    instance_channel: dict[uuid.UUID, str] = {
        row.id: row.channel.value if isinstance(row.channel, Channel) else str(row.channel)
        for row in (await db.execute(select(ChannelInstance))).scalars().all()
    }

    owner_names: dict[uuid.UUID, str] = {
        uid: (full_name or email or "Sin nombre") for uid, full_name, email in members_rows
    }
    agent_names: dict[uuid.UUID, str] = {a.id: a.name for a in agents_rows}

    filters_meta = AnalyticsFiltersMeta(
        pipelines=[
            FilterOption(
                id=str(p.id),
                label=f"{p.name} (archivado)" if p.is_archived else p.name,
            )
            for p in pipelines_rows
        ],
        owners=[FilterOption(id=str(uid), label=name) for uid, name in owner_names.items()],
        agents=[FilterOption(id=str(a.id), label=a.name) for a in agents_rows],
        channels=[
            FilterOption(id="whatsapp", label="WhatsApp"),
            FilterOption(id="instagram", label="Instagram"),
            FilterOption(id="manual", label="Manual"),
            FilterOption(id="agent", label="Agente IA"),
            FilterOption(id="rule", label="Regla automática"),
        ],
    )

    # 1) Oportunidades y embudo.
    opp_stmt = select(SalesOpportunity)
    if pipeline_id is not None:
        opp_stmt = opp_stmt.where(SalesOpportunity.pipeline_id == pipeline_id)
    if channel is not None:
        opp_stmt = opp_stmt.where(SalesOpportunity.origin == channel)
    if owner_user_id is not None:
        opp_stmt = opp_stmt.where(SalesOpportunity.owner_user_id == owner_user_id)
    all_opps = (await db.execute(opp_stmt)).scalars().all()

    opps_created = [o for o in all_opps if start_utc <= o.created_at < end_utc]
    opps_open_current = [o for o in all_opps if o.status == "open"]
    opps_open_in_period = [o for o in opps_created if o.status == "open"]
    opps_won_in_period = [
        o
        for o in all_opps
        if o.status == "won" and start_utc <= (o.closed_at or o.updated_at) < end_utc
    ]
    opps_lost_in_period = [
        o
        for o in all_opps
        if o.status == "lost" and start_utc <= (o.closed_at or o.updated_at) < end_utc
    ]
    opps_without_value = sum(1 for o in opps_created if o.estimated_value is None)

    opp_status: DataStatus = "complete"
    if not all_opps:
        opp_status = "unavailable"
    elif opps_without_value > 0:
        opp_status = "partial"

    opportunities_metrics = OpportunitiesMetrics(
        created_in_period=len(opps_created),
        open_in_period=len(opps_open_in_period),
        open_total_current=len(opps_open_current),
        won_in_period=len(opps_won_in_period),
        lost_in_period=len(opps_lost_in_period),
        win_rate_pct=_pct(
            len(opps_won_in_period), len(opps_won_in_period) + len(opps_lost_in_period)
        ),
        estimated_open_value_by_currency=_sum_currency(
            [(o.currency, o.estimated_value) for o in opps_open_current]
        ),
        estimated_won_value_by_currency=_sum_currency(
            [(o.currency, o.estimated_value) for o in opps_won_in_period]
        ),
        opportunities_without_value=opps_without_value,
        disclaimer=(
            "Los montos mostrados corresponden a valores estimados de oportunidades; "
            "marcar una oportunidad como ganada no representa ingresos reales ni confirma un pago."
        ),
        data_status=opp_status,
    )

    # 2) Conversión entre etapas y tiempo medio en cada etapa.
    selected_pipeline = None
    if pipeline_id is not None:
        selected_pipeline = next((p for p in pipelines_rows if p.id == pipeline_id), None)
    elif pipelines_rows:
        selected_pipeline = next(
            (p for p in pipelines_rows if not p.is_archived), pipelines_rows[0]
        )

    funnel_stages: list[StageFunnelMetric] = []
    funnel_status: DataStatus = "unavailable"
    funnel_note = "No hay embudos configurados en la empresa."

    if selected_pipeline is not None:
        stages = (
            (
                await db.execute(
                    select(SalesStage)
                    .where(SalesStage.pipeline_id == selected_pipeline.id)
                    .order_by(SalesStage.position, SalesStage.name)
                )
            )
            .scalars()
            .all()
        )
        pipeline_opps = [o for o in all_opps if o.pipeline_id == selected_pipeline.id]
        pipeline_opp_ids = {o.id for o in pipeline_opps}
        period_pipeline_opp_ids = {
            o.id for o in opps_created if o.pipeline_id == selected_pipeline.id
        }

        events: list[SalesOpportunityEvent] = []
        if pipeline_opp_ids:
            events = (
                (
                    await db.execute(
                        select(SalesOpportunityEvent)
                        .where(SalesOpportunityEvent.opportunity_id.in_(pipeline_opp_ids))
                        .order_by(
                            SalesOpportunityEvent.opportunity_id, SalesOpportunityEvent.created_at
                        )
                    )
                )
                .scalars()
                .all()
            )

        events_by_opp: dict[uuid.UUID, list[SalesOpportunityEvent]] = defaultdict(list)
        for ev in events:
            events_by_opp[ev.opportunity_id].append(ev)

        # Oportunidades creadas en el periodo que pasaron por cada etapa (sin duplicar).
        entered_by_stage: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for o in opps_created:
            if o.pipeline_id != selected_pipeline.id:
                continue
            entered_by_stage[o.stage_id].add(o.id)
            for ev in events_by_opp.get(o.id, []):
                if ev.from_stage_id:
                    entered_by_stage[ev.from_stage_id].add(o.id)
                if ev.to_stage_id:
                    entered_by_stage[ev.to_stage_id].add(o.id)

        # Tiempo medio real en cada etapa a partir de intervalos cerrados entre eventos.
        durations_hours_by_stage: dict[uuid.UUID, list[float]] = defaultdict(list)
        for opp in pipeline_opps:
            opp_evs = events_by_opp.get(opp.id, [])
            if not opp_evs:
                continue
            active_stage: uuid.UUID | None = None
            entered_at: datetime | None = None
            for ev in opp_evs:
                if ev.event_type == "created":
                    active_stage = ev.to_stage_id or opp.stage_id
                    entered_at = ev.created_at
                elif ev.event_type == "stage_changed":
                    prev_stage = ev.from_stage_id or active_stage
                    if prev_stage and entered_at and start_utc <= ev.created_at < end_utc:
                        hrs = max(0.0, (ev.created_at - entered_at).total_seconds() / 3600.0)
                        durations_hours_by_stage[prev_stage].append(hrs)
                    active_stage = ev.to_stage_id
                    entered_at = ev.created_at
                elif ev.event_type == "status_changed" and ev.to_status in ("won", "lost"):
                    if active_stage and entered_at and start_utc <= ev.created_at < end_utc:
                        hrs = max(0.0, (ev.created_at - entered_at).total_seconds() / 3600.0)
                        durations_hours_by_stage[active_stage].append(hrs)
                    active_stage = None
                    entered_at = None

        open_by_stage: dict[uuid.UUID, int] = defaultdict(int)
        for o in pipeline_opps:
            if o.status == "open":
                open_by_stage[o.stage_id] += 1

        prev_entered: int | None = None
        total_duration_samples = 0
        for st in stages:
            entered = len(entered_by_stage.get(st.id, set()))
            durs = durations_hours_by_stage.get(st.id, [])
            total_duration_samples += len(durs)
            conv = _pct(entered, prev_entered) if prev_entered is not None else None
            funnel_stages.append(
                StageFunnelMetric(
                    stage_id=st.id,
                    stage_name=st.name,
                    color=st.color,
                    position=st.position,
                    current_open_count=open_by_stage.get(st.id, 0),
                    entered_count=entered,
                    conversion_from_previous_pct=conv,
                    avg_hours_in_stage=_avg(durs),
                    duration_samples=len(durs),
                )
            )
            prev_entered = entered

        if not stages or not period_pipeline_opp_ids:
            funnel_status = "unavailable" if not pipeline_opps else "partial"
            funnel_note = (
                f"Embudo «{selected_pipeline.name}» sin oportunidades nuevas en el periodo."
            )
        elif total_duration_samples == 0:
            funnel_status = "partial"
            funnel_note = (
                f"Embudo «{selected_pipeline.name}»: conversión calculada con oportunidades del "
                "periodo; aún no hay suficientes cambios de etapa cerrados para tiempo medio."
            )
        else:
            funnel_status = "complete"
            funnel_note = (
                f"Embudo «{selected_pipeline.name}»: conversión deduplicada por oportunidad y "
                "tiempo medio calculado sobre transiciones reales registradas en el historial."
            )

    funnel_metrics = FunnelMetrics(
        pipeline_id=selected_pipeline.id if selected_pipeline else None,
        pipeline_name=selected_pipeline.name if selected_pipeline else None,
        stages=funnel_stages,
        data_status=funnel_status,
        note=funnel_note,
    )

    # 3) Conversaciones y tiempo de primera respuesta.
    conv_stmt = select(Conversation)
    if owner_user_id is not None:
        conv_stmt = conv_stmt.where(Conversation.assigned_user_id == owner_user_id)
    if agent_id is not None:
        conv_stmt = conv_stmt.where(Conversation.active_agent_id == agent_id)
    all_convs = (await db.execute(conv_stmt)).scalars().all()

    if channel in ("whatsapp", "instagram"):
        all_convs = [c for c in all_convs if instance_channel.get(c.channel_instance_id) == channel]
    elif channel is not None:
        # Canales no conversacionales (manual/agent/rule) no tienen hilos de mensajería.
        all_convs = []

    conv_by_id = {c.id: c for c in all_convs}
    convs_created_in_period = [c for c in all_convs if start_utc <= c.created_at < end_utc]

    # Mensajes en el periodo para las conversaciones filtradas.
    first_response_all: list[float] = []
    first_response_bot: list[float] = []
    first_response_human: list[float] = []
    first_response_by_channel: dict[str, list[float]] = defaultdict(list)
    first_response_by_agent: dict[uuid.UUID, list[float]] = defaultdict(list)
    convs_with_inbound: set[uuid.UUID] = set()
    convs_replied: set[uuid.UUID] = set()

    if conv_by_id:
        msg_rows = (
            await db.execute(
                select(
                    Message.conversation_id,
                    Message.direction,
                    Message.sender_type,
                    Message.created_at,
                )
                .where(
                    Message.conversation_id.in_(conv_by_id.keys()),
                    Message.created_at >= start_utc,
                    Message.created_at < end_utc,
                )
                .order_by(Message.conversation_id, Message.created_at)
            )
        ).all()

        first_inbound_ts: dict[uuid.UUID, datetime] = {}
        for cid, direction, sender_type, created_at in msg_rows:
            if direction == MessageDirection.INBOUND:
                convs_with_inbound.add(cid)
                if cid not in first_inbound_ts:
                    first_inbound_ts[cid] = created_at
            elif (
                direction == MessageDirection.OUTBOUND
                and cid in first_inbound_ts
                and cid not in convs_replied
            ):
                delta = (created_at - first_inbound_ts[cid]).total_seconds()
                if delta >= 0:
                    convs_replied.add(cid)
                    first_response_all.append(delta)
                    if sender_type == SenderType.BOT:
                        first_response_bot.append(delta)
                    elif sender_type in (SenderType.HUMAN_PANEL, SenderType.HUMAN_PHONE):
                        first_response_human.append(delta)
                    conv = conv_by_id[cid]
                    ch = instance_channel.get(conv.channel_instance_id, "whatsapp")
                    first_response_by_channel[ch].append(delta)
                    if conv.active_agent_id:
                        first_response_by_agent[conv.active_agent_id].append(delta)

    unreplied = len(convs_with_inbound) - len(convs_replied)
    rt_status: DataStatus = (
        "unavailable" if not convs_with_inbound else ("partial" if unreplied > 0 else "complete")
    )
    response_time_metrics = ResponseTimeMetrics(
        conversations_with_inbound=len(convs_with_inbound),
        conversations_replied=len(convs_replied),
        conversations_unreplied=unreplied,
        avg_first_response_seconds=_avg(first_response_all),
        median_first_response_seconds=(
            round(float(median(first_response_all)), 1) if first_response_all else None
        ),
        avg_bot_response_seconds=_avg(first_response_bot),
        avg_human_response_seconds=_avg(first_response_human),
        data_status=rt_status,
        note=(
            "Calculado entre el primer mensaje entrante del cliente en el periodo y la primera "
            "respuesta saliente posterior en esa conversación."
        ),
    )

    # 4) Actividad de seguimiento automático.
    fu_stmt = select(FollowupJob).where(
        FollowupJob.created_at >= start_utc, FollowupJob.created_at < end_utc
    )
    if channel in ("whatsapp", "instagram"):
        fu_stmt = fu_stmt.where(FollowupJob.channel == channel)
    elif channel is not None:
        fu_stmt = fu_stmt.where(FollowupJob.id.is_(None))
    fu_jobs = (await db.execute(fu_stmt)).scalars().all()

    fu_by_status: dict[str, int] = defaultdict(int)
    fu_by_trigger: dict[str, int] = {"conversation_no_reply": 0, "opportunity_inactive": 0}
    fu_by_channel: dict[str, int] = {"whatsapp": 0, "instagram": 0}
    fu_sent_by_channel: dict[str, int] = defaultdict(int)
    for j in fu_jobs:
        fu_by_status[j.status] += 1
        fu_by_trigger[j.trigger_type] = fu_by_trigger.get(j.trigger_type, 0) + 1
        fu_by_channel[j.channel] = fu_by_channel.get(j.channel, 0) + 1
        if j.status == "sent":
            fu_sent_by_channel[j.channel] += 1

    followups_metrics = FollowupsMetrics(
        total_in_period=len(fu_jobs),
        pending_review=fu_by_status["pending_review"],
        scheduled=fu_by_status["scheduled"],
        sent=fu_by_status["sent"],
        cancelled=fu_by_status["cancelled"],
        failed=fu_by_status["failed"],
        by_trigger=fu_by_trigger,
        by_channel=fu_by_channel,
        data_status="complete" if fu_jobs else "unavailable",
        note="Seguimientos creados en el periodo según su estado real en la cola persistente.",
    )

    # 5) Citas reservadas y estado.
    appt_rows = (
        (
            await db.execute(
                select(Appointment).where(
                    Appointment.starts_at >= start_utc, Appointment.starts_at < end_utc
                )
            )
        )
        .scalars()
        .all()
    )
    appt_by_status: dict[str, int] = defaultdict(int)
    appt_by_source: dict[str, int] = {"panel": 0, "ai": 0}
    for a in appt_rows:
        appt_by_status[a.status] += 1
        appt_by_source[a.source] = appt_by_source.get(a.source, 0) + 1
    appt_terminal = (
        appt_by_status["completed"] + appt_by_status["cancelled"] + appt_by_status["no_show"]
    )
    appointments_metrics = AppointmentsMetrics(
        total_in_period=len(appt_rows),
        requested=appt_by_status["requested"],
        confirmed=appt_by_status["confirmed"],
        completed=appt_by_status["completed"],
        cancelled=appt_by_status["cancelled"],
        no_show=appt_by_status["no_show"],
        by_source=appt_by_source,
        completion_rate_pct=_pct(appt_by_status["completed"], appt_terminal),
        data_status="complete" if appt_rows else "unavailable",
        note=(
            "Citas agrupadas por fecha programada de inicio (starts_at) en la zona horaria "
            "del negocio."
        ),
    )

    # 6) Cotizaciones y pedidos.
    quote_rows = (
        (
            await db.execute(
                select(Quote).where(Quote.created_at >= start_utc, Quote.created_at < end_utc)
            )
        )
        .scalars()
        .all()
    )
    order_rows = (
        (
            await db.execute(
                select(SalesOrder).where(
                    SalesOrder.created_at >= start_utc, SalesOrder.created_at < end_utc
                )
            )
        )
        .scalars()
        .all()
    )

    q_by_status: dict[str, int] = defaultdict(int)
    for q in quote_rows:
        q_by_status[q.status] += 1
    decided_quotes = q_by_status["sent"] + q_by_status["accepted"] + q_by_status["rejected"]

    o_by_status: dict[str, int] = {
        "pending": 0,
        "confirmed": 0,
        "in_progress": 0,
        "ready": 0,
        "delivered": 0,
        "cancelled": 0,
    }
    for o in order_rows:
        o_by_status[o.status] = o_by_status.get(o.status, 0) + 1

    quotes_orders_metrics = QuotesOrdersMetrics(
        quotes_created=len(quote_rows),
        quotes_draft=q_by_status["draft"],
        quotes_sent=q_by_status["sent"],
        quotes_accepted=q_by_status["accepted"],
        quotes_rejected=q_by_status["rejected"],
        quotes_expired=q_by_status["expired"],
        quotes_cancelled=q_by_status["cancelled"],
        acceptance_rate_pct=_pct(q_by_status["accepted"], decided_quotes),
        quoted_amount_by_currency=_sum_currency(
            [(q.currency, q.total) for q in quote_rows if q.status != "cancelled"]
        ),
        accepted_amount_by_currency=_sum_currency(
            [(q.currency, q.total) for q in quote_rows if q.status == "accepted"]
        ),
        orders_created=len(order_rows),
        orders_by_status=o_by_status,
        orders_payment_confirmed_count=sum(1 for o in order_rows if o.payment_confirmed),
        disclaimer=(
            "Las cotizaciones no son facturas fiscales y registrar o entregar un pedido "
            "no confirma un pago salvo verificación externa autorizada."
        ),
        data_status="complete" if (quote_rows or order_rows) else "unavailable",
    )

    # 7) Campañas de WhatsApp y resultados reportados por el canal.
    camp_rows: list[WhatsAppCampaign] = []
    rec_rows: list[WhatsAppCampaignRecipient] = []
    if channel in (None, "whatsapp"):
        camp_rows = (
            (
                await db.execute(
                    select(WhatsAppCampaign).where(
                        WhatsAppCampaign.created_at >= start_utc,
                        WhatsAppCampaign.created_at < end_utc,
                    )
                )
            )
            .scalars()
            .all()
        )
        if camp_rows:
            camp_ids = [c.id for c in camp_rows]
            rec_rows = (
                (
                    await db.execute(
                        select(WhatsAppCampaignRecipient).where(
                            WhatsAppCampaignRecipient.campaign_id.in_(camp_ids)
                        )
                    )
                )
                .scalars()
                .all()
            )

    c_by_status: dict[str, int] = {
        "draft": 0,
        "scheduled": 0,
        "running": 0,
        "paused": 0,
        "completed": 0,
        "cancelled": 0,
    }
    for c in camp_rows:
        c_by_status[c.status] = c_by_status.get(c.status, 0) + 1

    r_by_status: dict[str, int] = defaultdict(int)
    for r in rec_rows:
        r_by_status[r.status] += 1

    # Nota: un destinatario que avanzó a delivered/read/replied también fue aceptado por el canal.
    accepted_cum = (
        r_by_status["accepted"]
        + r_by_status["delivered"]
        + r_by_status["read"]
        + r_by_status["replied"]
    )
    delivered_cum = r_by_status["delivered"] + r_by_status["read"] + r_by_status["replied"]
    read_cum = r_by_status["read"] + r_by_status["replied"]

    campaigns_metrics = CampaignsMetrics(
        campaigns_in_period=len(camp_rows),
        by_status=c_by_status,
        recipients_total=len(rec_rows),
        pending=r_by_status["pending"],
        accepted=r_by_status["accepted"],
        delivered=r_by_status["delivered"],
        read=r_by_status["read"],
        replied=r_by_status["replied"],
        failed=r_by_status["failed"],
        skipped=r_by_status["skipped"],
        cancelled=r_by_status["cancelled"],
        delivery_rate_pct=_pct(delivered_cum, accepted_cum),
        read_rate_pct=_pct(read_cum, delivered_cum),
        attribution_available=False,
        attribution_note=(
            "Atribución de ingresos o cierres por campaña no disponible: Saint solo muestra "
            "estados confirmados por el canal y no atribuye ventas sin fuente verificable."
        ),
        data_status="complete" if camp_rows else "unavailable",
        note=(
            "Los conteos de destinatarios separan estrictamente «Aceptado por API», «Entregado», "
            "«Leído» y «Respondido» según los eventos recibidos del canal."
        ),
    )

    # 8) Desgloses por canal, responsable, agente y serie diaria.
    conv_by_channel_count: dict[str, int] = defaultdict(int)
    conv_by_owner_count: dict[uuid.UUID, int] = defaultdict(int)
    conv_by_agent_count: dict[uuid.UUID, int] = defaultdict(int)
    handoff_by_agent_count: dict[uuid.UUID, int] = defaultdict(int)

    for c in convs_created_in_period:
        ch = instance_channel.get(c.channel_instance_id, "whatsapp")
        conv_by_channel_count[ch] += 1
        if c.assigned_user_id:
            conv_by_owner_count[c.assigned_user_id] += 1
        if c.active_agent_id:
            conv_by_agent_count[c.active_agent_id] += 1
            if c.mode == ConversationMode.HUMAN:
                handoff_by_agent_count[c.active_agent_id] += 1

    opp_created_by_channel: dict[str, int] = defaultdict(int)
    opp_won_by_channel: dict[str, int] = defaultdict(int)
    for o in opps_created:
        opp_created_by_channel[o.origin] += 1
    for o in opps_won_in_period:
        opp_won_by_channel[o.origin] += 1

    channel_keys = sorted(
        set(conv_by_channel_count)
        | set(opp_created_by_channel)
        | set(opp_won_by_channel)
        | set(fu_sent_by_channel)
    )
    by_channel = [
        ChannelPerformance(
            channel=ch,
            conversations=conv_by_channel_count.get(ch, 0),
            avg_first_response_seconds=_avg(first_response_by_channel.get(ch, [])),
            opportunities_created=opp_created_by_channel.get(ch, 0),
            opportunities_won=opp_won_by_channel.get(ch, 0),
            followups_sent=fu_sent_by_channel.get(ch, 0),
        )
        for ch in channel_keys
    ]

    owner_ids = sorted(
        set(owner_names.keys())
        | {o.owner_user_id for o in all_opps if o.owner_user_id}
        | set(conv_by_owner_count.keys()),
        key=lambda u: owner_names.get(u, ""),
    )
    by_owner: list[OwnerPerformance] = []
    for uid in owner_ids:
        open_c = sum(1 for o in opps_open_current if o.owner_user_id == uid)
        won_list = [o for o in opps_won_in_period if o.owner_user_id == uid]
        lost_c = sum(1 for o in opps_lost_in_period if o.owner_user_id == uid)
        conv_c = conv_by_owner_count.get(uid, 0)
        if open_c or won_list or lost_c or conv_c:
            by_owner.append(
                OwnerPerformance(
                    user_id=uid,
                    name=owner_names.get(uid, "Usuario"),
                    opportunities_open=open_c,
                    opportunities_won=len(won_list),
                    opportunities_lost=lost_c,
                    estimated_won_by_currency=_sum_currency(
                        [(o.currency, o.estimated_value) for o in won_list]
                    ),
                    conversations_assigned=conv_c,
                )
            )

    by_agent: list[AgentPerformance] = []
    for a in agents_rows:
        c_count = conv_by_agent_count.get(a.id, 0)
        h_count = handoff_by_agent_count.get(a.id, 0)
        rt_list = first_response_by_agent.get(a.id, [])
        if c_count or h_count or rt_list:
            by_agent.append(
                AgentPerformance(
                    agent_id=a.id,
                    name=agent_names.get(a.id, a.name),
                    conversations=c_count,
                    handoffs_to_human=h_count,
                    avg_first_response_seconds=_avg(rt_list),
                )
            )

    # Serie diaria en la zona horaria del negocio (todos los días del periodo).
    daily_conv: dict[date, int] = defaultdict(int)
    daily_opp_created: dict[date, int] = defaultdict(int)
    daily_opp_won: dict[date, int] = defaultdict(int)
    daily_appts: dict[date, int] = defaultdict(int)
    daily_quotes: dict[date, int] = defaultdict(int)

    for c in convs_created_in_period:
        daily_conv[_to_local_date(c.created_at, tz)] += 1
    for o in opps_created:
        daily_opp_created[_to_local_date(o.created_at, tz)] += 1
    for o in opps_won_in_period:
        daily_opp_won[_to_local_date(o.closed_at or o.updated_at, tz)] += 1
    for a in appt_rows:
        daily_appts[_to_local_date(a.starts_at, tz)] += 1
    for q in quote_rows:
        daily_quotes[_to_local_date(q.created_at, tz)] += 1

    daily_series: list[DailyMetricPoint] = []
    cursor = start_d
    while cursor <= end_d:
        daily_series.append(
            DailyMetricPoint(
                day=cursor,
                conversations=daily_conv.get(cursor, 0),
                opportunities_created=daily_opp_created.get(cursor, 0),
                opportunities_won=daily_opp_won.get(cursor, 0),
                appointments=daily_appts.get(cursor, 0),
                quotes_created=daily_quotes.get(cursor, 0),
            )
        )
        cursor += timedelta(days=1)

    # 9) Auditor inteligente del periodo (100% basado en señales reales de Saint).
    intent_counts: dict[str, int] = defaultdict(int)
    negative_sentiment_count = 0
    handoff_requested_count = 0
    unanswered_questions: list[str] = []
    seen_questions: set[str] = set()
    for c in convs_created_in_period:
        if c.needs_followup or c.mode == ConversationMode.HUMAN:
            handoff_requested_count += 1
        intel = c.intelligence if isinstance(c.intelligence, dict) else None
        if not intel:
            continue
        intent_val = intel.get("intent")
        if isinstance(intent_val, str) and intent_val.strip():
            intent_counts[intent_val.strip()] += 1
        if intel.get("sentiment") == "negative":
            negative_sentiment_count += 1
        pqs = intel.get("pending_questions")
        if isinstance(pqs, list):
            for q_item in pqs:
                if isinstance(q_item, str):
                    clean_q = q_item.strip()
                    if clean_q and clean_q.lower() not in seen_questions:
                        seen_questions.add(clean_q.lower())
                        unanswered_questions.append(clean_q)

    loss_counts: dict[str, int] = defaultdict(int)
    for o in opps_lost_in_period:
        reason = (o.close_reason or "").strip() or "Sin motivo especificado"
        loss_counts[reason] += 1

    top_intents = [
        AuditCountItem(label=k, count=v)
        for k, v in sorted(intent_counts.items(), key=lambda x: (-x[1], x[0]))[:5]
    ]
    top_loss_reasons = [
        AuditCountItem(label=k, count=v)
        for k, v in sorted(loss_counts.items(), key=lambda x: (-x[1], x[0]))[:5]
    ]

    recommendations: list[AuditRecommendation] = []
    if unanswered_questions:
        recommendations.append(
            AuditRecommendation(
                title="Completa la base de conocimiento",
                detail=(
                    f"Se detectaron {len(unanswered_questions)} pregunta(s) pendiente(s) en "
                    "conversaciones del periodo. Agregarlas evita derivaciones repetitivas."
                ),
                target_path="/agente/contenido",
                action_label="Ir a Conocimiento",
            )
        )
    if negative_sentiment_count > 0:
        recommendations.append(
            AuditRecommendation(
                title="Evalúa respuestas críticas en Control de calidad",
                detail=(
                    f"Hubo {negative_sentiment_count} conversación(es) con sentimiento negativo. "
                    "Crea casos de prueba para validar cómo responde tu agente antes de publicar."
                ),
                target_path="/calidad",
                action_label="Abrir Control de calidad",
            )
        )
    if unreplied > 0:
        recommendations.append(
            AuditRecommendation(
                title="Reduce conversaciones sin respuesta",
                detail=(
                    f"{unreplied} conversación(es) con mensaje entrante aún no registran "
                    "respuesta en el periodo. Revisa tu bandeja o activa seguimientos."
                ),
                target_path="/bandeja",
                action_label="Ver Bandeja",
            )
        )
    if opps_lost_in_period:
        recommendations.append(
            AuditRecommendation(
                title="Revisa objeciones de oportunidades perdidas",
                detail=(
                    f"Se cerraron {len(opps_lost_in_period)} oportunidad(es) como perdidas. "
                    "Ajusta argumentos comerciales o activa seguimiento automático."
                ),
                target_path="/seguimientos",
                action_label="Configurar Seguimientos",
            )
        )
    if not recommendations:
        recommendations.append(
            AuditRecommendation(
                title="Operación estable en el periodo",
                detail=(
                    "No se detectaron alertas críticas. Puedes ejecutar un lote en Control "
                    "de calidad para verificar tus instrucciones actuales."
                ),
                target_path="/calidad",
                action_label="Probar agente",
            )
        )

    weekly_audit = WeeklyAuditSummary(
        top_intents=top_intents,
        top_loss_reasons=top_loss_reasons,
        unanswered_questions=unanswered_questions[:5],
        negative_sentiment_count=negative_sentiment_count,
        handoff_requested_count=handoff_requested_count,
        recommendations=recommendations,
    )

    definitions = [
        MetricDefinition(
            key="opportunities",
            label="Oportunidades y valor estimado",
            source="sales_opportunities",
            period_basis="created_at para creadas; closed_at (o updated_at) para ganadas/perdidas",
            status=opp_status,
            note="Valores estimados por moneda; nunca se calculan como ingresos reales ni cobros.",
        ),
        MetricDefinition(
            key="funnel",
            label="Conversión y tiempo por etapa",
            source="sales_stages + sales_opportunity_events",
            period_basis="Oportunidades creadas y transiciones cerradas en el periodo",
            status=funnel_status,
            note=funnel_note,
        ),
        MetricDefinition(
            key="response_time",
            label="Tiempo de primera respuesta",
            source="conversations + messages",
            period_basis=(
                "Primer mensaje entrante y primera respuesta saliente posterior en el periodo"
            ),
            status=rt_status,
            note="Deduplicado por conversación; separa promedio de bot y de asesor humano.",
        ),
        MetricDefinition(
            key="followups",
            label="Actividad de seguimiento automático",
            source="followup_jobs",
            period_basis="created_at en el periodo",
            status=followups_metrics.data_status,
            note="Conteo exacto por estado de cola, disparador y canal.",
        ),
        MetricDefinition(
            key="appointments",
            label="Agenda y citas",
            source="appointments",
            period_basis="starts_at en el periodo (zona horaria del negocio)",
            status=appointments_metrics.data_status,
            note="Desglosado por estado y origen (panel vs agente IA).",
        ),
        MetricDefinition(
            key="quotes_and_orders",
            label="Cotizaciones y pedidos",
            source="quotes + sales_orders",
            period_basis="created_at en el periodo",
            status=quotes_orders_metrics.data_status,
            note="Las cotizaciones no son facturas fiscales ni los pedidos confirman pago.",
        ),
        MetricDefinition(
            key="campaigns",
            label="Campañas de WhatsApp",
            source="whatsapp_campaigns + whatsapp_campaign_recipients",
            period_basis="Campañas creadas en el periodo y estados reportados por el canal",
            status=campaigns_metrics.data_status,
            note="Sin atribución de ventas: solo estados confirmados por el proveedor del canal.",
        ),
    ]

    return CommercialAnalyticsReport(
        timezone=tz_name,
        generated_at=datetime.now(UTC),
        filters=AppliedFilters(
            date_from=start_d,
            date_to=end_d,
            pipeline_id=pipeline_id,
            channel=channel,
            owner_user_id=owner_user_id,
            agent_id=agent_id,
        ),
        filters_meta=filters_meta,
        opportunities=opportunities_metrics,
        funnel=funnel_metrics,
        response_time=response_time_metrics,
        followups=followups_metrics,
        appointments=appointments_metrics,
        quotes_and_orders=quotes_orders_metrics,
        campaigns=campaigns_metrics,
        breakdowns=AnalyticsBreakdowns(
            by_channel=by_channel,
            by_owner=by_owner,
            by_agent=by_agent,
            daily_series=daily_series,
        ),
        weekly_audit=weekly_audit,
        definitions=definitions,
    )
