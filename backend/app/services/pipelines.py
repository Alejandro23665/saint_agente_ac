"""Servicio de embudos de ventas y oportunidades comerciales (Fase 2 · Módulo 01).

- Embudos y etapas configurables, ordenables y archivables por empresa (RLS).
- Oportunidades vinculadas a contactos, conversaciones y catálogo.
- Historial trazable de cambios (sales_opportunity_events) y auditoría (audit_logs).
- Puntos de entrada validados e idempotentes para automatizaciones (agente / motor de reglas).
- Restricción: marcar una oportunidad como 'won' registra un cierre comercial estimado y
  NUNCA confirma un pago.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CatalogItem,
    Contact,
    Conversation,
    SalesOpportunity,
    SalesOpportunityEvent,
    SalesPipeline,
    SalesStage,
    TenantMembership,
)
from app.services import audit, crm
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

StageColor = Literal["slate", "blue", "indigo", "teal", "amber", "emerald", "rose"]
OpportunityStatus = Literal["open", "won", "lost"]
OpportunityOrigin = Literal["manual", "whatsapp", "instagram", "agent", "rule"]
EventSource = Literal["panel", "agent", "rule", "system"]

TitleText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
NoteText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]

DEFAULT_STAGES: tuple[tuple[str, StageColor, int], ...] = (
    ("Nuevo prospecto", "slate", 10),
    ("Contactado", "blue", 30),
    ("Propuesta enviada", "indigo", 60),
    ("Negociación", "amber", 80),
)


class StageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText
    position: int | None = Field(default=None, ge=0, le=1000)
    color: StageColor = "slate"
    default_probability: int | None = Field(default=None, ge=0, le=100)


class StagePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText | None = None
    position: int | None = Field(default=None, ge=0, le=1000)
    color: StageColor | None = None
    default_probability: int | None = Field(default=None, ge=0, le=100)


class PipelineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText
    description: NoteText | None = None
    position: int | None = Field(default=None, ge=0, le=1000)
    stages: list[StageInput] | None = Field(default=None, max_length=20)


class PipelinePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText | None = None
    description: NoteText | None = None
    position: int | None = Field(default=None, ge=0, le=1000)
    is_archived: bool | None = None


class ReorderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class OpportunityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    contact_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    catalog_item_id: uuid.UUID | None = None
    title: TitleText
    interest_item: TitleText | None = None
    estimated_value: Decimal | None = Field(
        default=None, ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    currency: str = Field(default="USD", min_length=3, max_length=3)
    owner_user_id: uuid.UUID | None = None
    origin: OpportunityOrigin = "manual"
    probability: int | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError("La moneda debe ser un código ISO de 3 letras (ej. USD, EUR, VES)")
        return code


class OpportunityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_id: uuid.UUID | None = None
    catalog_item_id: uuid.UUID | None = None
    title: TitleText | None = None
    interest_item: TitleText | None = None
    estimated_value: Decimal | None = Field(
        default=None, ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    owner_user_id: uuid.UUID | None = None
    probability: int | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None
    status: OpportunityStatus | None = None
    close_reason: NoteText | None = None
    note: NoteText | None = None

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return OpportunityCreate.clean_currency(value)


class StageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    pipeline_id: uuid.UUID
    name: str
    position: int
    color: StageColor
    default_probability: int | None


class PipelineView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    position: int
    is_archived: bool
    stages: list[StageView]
    created_at: datetime
    updated_at: datetime


class OpportunityEventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    opportunity_id: uuid.UUID
    event_type: str
    from_stage_id: uuid.UUID | None
    to_stage_id: uuid.UUID | None
    from_status: str | None
    to_status: str | None
    note: str | None
    source: EventSource
    actor_user_id: uuid.UUID | None
    created_at: datetime


class OpportunityView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str | None = None
    contact_phone: str | None = None
    conversation_id: uuid.UUID | None
    catalog_item_id: uuid.UUID | None
    title: str
    interest_item: str | None
    estimated_value: Decimal | None
    currency: str
    owner_user_id: uuid.UUID | None
    origin: OpportunityOrigin
    probability: int | None
    expected_close_date: date | None
    status: OpportunityStatus
    closed_at: datetime | None
    close_reason: str | None
    created_at: datetime
    updated_at: datetime


class OpportunityDetail(OpportunityView):
    events: list[OpportunityEventView]


def require_manager(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueño o administrador puede configurar embudos y etapas")


async def _load_pipeline_view(session: AsyncSession, pipeline: SalesPipeline) -> PipelineView:
    stages = list(
        await session.scalars(
            select(SalesStage)
            .where(SalesStage.pipeline_id == pipeline.id)
            .order_by(SalesStage.position.asc(), SalesStage.created_at.asc())
        )
    )
    return PipelineView(
        id=pipeline.id,
        name=pipeline.name,
        description=pipeline.description,
        position=pipeline.position,
        is_archived=pipeline.is_archived,
        stages=[StageView.model_validate(s) for s in stages],
        created_at=pipeline.created_at,
        updated_at=pipeline.updated_at,
    )


async def list_pipelines(
    session: AsyncSession, *, include_archived: bool = False
) -> list[PipelineView]:
    query = select(SalesPipeline)
    if not include_archived:
        query = query.where(SalesPipeline.is_archived.is_(False))
    rows = list(
        await session.scalars(
            query.order_by(
                SalesPipeline.is_archived.asc(),
                SalesPipeline.position.asc(),
                SalesPipeline.created_at.asc(),
            )
        )
    )
    return [await _load_pipeline_view(session, row) for row in rows]


async def create_pipeline(
    session: AsyncSession, member: Member, body: PipelineInput
) -> PipelineView:
    require_manager(member)
    pos = body.position
    if pos is None:
        max_pos = await session.scalar(select(func.coalesce(func.max(SalesPipeline.position), -1)))
        pos = int(max_pos or -1) + 1
    pipeline = SalesPipeline(
        tenant_id=member.tenant_id,
        name=body.name,
        description=body.description,
        position=pos,
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(pipeline)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe un embudo con ese nombre") from exc

    stage_specs = (
        body.stages
        if body.stages is not None
        else [
            StageInput(name=name, position=idx, color=color, default_probability=prob)
            for idx, (name, color, prob) in enumerate(DEFAULT_STAGES)
        ]
    )
    for idx, spec in enumerate(stage_specs):
        session.add(
            SalesStage(
                tenant_id=member.tenant_id,
                pipeline_id=pipeline.id,
                name=spec.name,
                position=spec.position if spec.position is not None else idx,
                color=spec.color,
                default_probability=spec.default_probability,
            )
        )
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Hay etapas con nombres duplicados en el embudo") from exc

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="pipelines.create",
        entity_type="sales_pipeline",
        entity_id=pipeline.id,
    )
    return await _load_pipeline_view(session, pipeline)


async def update_pipeline(
    session: AsyncSession, member: Member, pipeline_id: uuid.UUID, body: PipelinePatch
) -> PipelineView:
    require_manager(member)
    pipeline = await session.get(SalesPipeline, pipeline_id, with_for_update=True)
    if pipeline is None:
        raise NotFoundError
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(pipeline, key, value)
    pipeline.updated_by = member.user_id
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe un embudo con ese nombre") from exc
    if changes:
        audit.record(
            session,
            tenant_id=member.tenant_id,
            actor_user_id=member.user_id,
            action="pipelines.update",
            entity_type="sales_pipeline",
            entity_id=pipeline.id,
            diff={"fields": sorted(changes.keys())},
        )
    return await _load_pipeline_view(session, pipeline)


async def reorder_pipelines(
    session: AsyncSession, member: Member, body: ReorderInput
) -> list[PipelineView]:
    require_manager(member)
    rows = {
        row.id: row
        for row in await session.scalars(
            select(SalesPipeline).where(SalesPipeline.id.in_(body.ids)).with_for_update()
        )
    }
    if len(rows) != len(set(body.ids)):
        raise InvalidInputError("Alguno de los embudos indicados no pertenece a este negocio")
    for idx, pid in enumerate(body.ids):
        rows[pid].position = idx
        rows[pid].updated_by = member.user_id
    await session.flush()
    return await list_pipelines(session, include_archived=True)


async def create_stage(
    session: AsyncSession, member: Member, pipeline_id: uuid.UUID, body: StageInput
) -> StageView:
    require_manager(member)
    pipeline = await session.get(SalesPipeline, pipeline_id)
    if pipeline is None:
        raise NotFoundError
    pos = body.position
    if pos is None:
        max_pos = await session.scalar(
            select(func.coalesce(func.max(SalesStage.position), -1)).where(
                SalesStage.pipeline_id == pipeline_id
            )
        )
        pos = int(max_pos or -1) + 1
    stage = SalesStage(
        tenant_id=member.tenant_id,
        pipeline_id=pipeline_id,
        name=body.name,
        position=pos,
        color=body.color,
        default_probability=body.default_probability,
    )
    session.add(stage)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una etapa con ese nombre en este embudo") from exc
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="pipelines.stage.create",
        entity_type="sales_stage",
        entity_id=stage.id,
        diff={"pipeline_id": str(pipeline_id)},
    )
    return StageView.model_validate(stage)


async def update_stage(
    session: AsyncSession,
    member: Member,
    pipeline_id: uuid.UUID,
    stage_id: uuid.UUID,
    body: StagePatch,
) -> StageView:
    require_manager(member)
    stage = await session.scalar(
        select(SalesStage)
        .where(SalesStage.id == stage_id, SalesStage.pipeline_id == pipeline_id)
        .with_for_update()
    )
    if stage is None:
        raise NotFoundError
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(stage, key, value)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una etapa con ese nombre en este embudo") from exc
    if changes:
        audit.record(
            session,
            tenant_id=member.tenant_id,
            actor_user_id=member.user_id,
            action="pipelines.stage.update",
            entity_type="sales_stage",
            entity_id=stage.id,
            diff={"fields": sorted(changes.keys())},
        )
    return StageView.model_validate(stage)


async def delete_stage(
    session: AsyncSession, member: Member, pipeline_id: uuid.UUID, stage_id: uuid.UUID
) -> None:
    require_manager(member)
    stage = await session.scalar(
        select(SalesStage)
        .where(SalesStage.id == stage_id, SalesStage.pipeline_id == pipeline_id)
        .with_for_update()
    )
    if stage is None:
        raise NotFoundError
    count = await session.scalar(
        select(func.count())
        .select_from(SalesOpportunity)
        .where(SalesOpportunity.stage_id == stage_id)
    )
    if int(count or 0) > 0:
        raise ConflictError("Mueve las oportunidades de esta etapa antes de eliminarla")
    await session.delete(stage)
    await session.flush()
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="pipelines.stage.delete",
        entity_type="sales_stage",
        entity_id=stage_id,
    )


async def _validate_owner(
    session: AsyncSession, tenant_id: uuid.UUID, owner_user_id: uuid.UUID | None
) -> None:
    if owner_user_id is None:
        return
    exists = await session.scalar(
        select(TenantMembership.user_id).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == owner_user_id,
        )
    )
    if exists is None:
        raise InvalidInputError("El responsable seleccionado no pertenece a este negocio")


def _opportunity_view(opp: SalesOpportunity, contact: Contact | None = None) -> OpportunityView:
    return OpportunityView(
        id=opp.id,
        pipeline_id=opp.pipeline_id,
        stage_id=opp.stage_id,
        contact_id=opp.contact_id,
        contact_name=(contact.crm_name or contact.display_name) if contact else None,
        contact_phone=(contact.crm_phone or contact.phone_e164) if contact else None,
        conversation_id=opp.conversation_id,
        catalog_item_id=opp.catalog_item_id,
        title=opp.title,
        interest_item=opp.interest_item,
        estimated_value=opp.estimated_value,
        currency=opp.currency.strip(),
        owner_user_id=opp.owner_user_id,
        origin=opp.origin,
        probability=opp.probability,
        expected_close_date=opp.expected_close_date,
        status=opp.status,
        closed_at=opp.closed_at,
        close_reason=opp.close_reason,
        created_at=opp.created_at,
        updated_at=opp.updated_at,
    )


async def list_opportunities(
    session: AsyncSession,
    *,
    pipeline_id: uuid.UUID | None = None,
    stage_id: uuid.UUID | None = None,
    owner_user_id: uuid.UUID | None = None,
    status: OpportunityStatus | None = None,
    origin: OpportunityOrigin | None = None,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str = "",
    limit: int = 100,
) -> list[OpportunityView]:
    query = select(SalesOpportunity, Contact).join(
        Contact, Contact.id == SalesOpportunity.contact_id
    )
    if pipeline_id:
        query = query.where(SalesOpportunity.pipeline_id == pipeline_id)
    if stage_id:
        query = query.where(SalesOpportunity.stage_id == stage_id)
    if owner_user_id:
        query = query.where(SalesOpportunity.owner_user_id == owner_user_id)
    if status:
        query = query.where(SalesOpportunity.status == status)
    if origin:
        query = query.where(SalesOpportunity.origin == origin)
    if contact_id:
        query = query.where(SalesOpportunity.contact_id == contact_id)
    if conversation_id:
        query = query.where(SalesOpportunity.conversation_id == conversation_id)
    if date_from:
        query = query.where(
            SalesOpportunity.created_at
            >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
        )
    if date_to:
        query = query.where(
            SalesOpportunity.created_at
            <= datetime.combine(date_to, datetime.max.time(), tzinfo=UTC)
        )
    if q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.where(
            or_(
                SalesOpportunity.title.ilike(pattern, escape="\\"),
                SalesOpportunity.interest_item.ilike(pattern, escape="\\"),
                Contact.crm_name.ilike(pattern, escape="\\"),
                Contact.display_name.ilike(pattern, escape="\\"),
            )
        )
    rows = (
        await session.execute(
            query.order_by(SalesOpportunity.updated_at.desc(), SalesOpportunity.id.desc()).limit(
                limit
            )
        )
    ).all()
    return [_opportunity_view(opp, contact) for opp, contact in rows]


async def create_opportunity(
    session: AsyncSession, member: Member, body: OpportunityCreate
) -> OpportunityDetail:
    pipeline = await session.get(SalesPipeline, body.pipeline_id)
    if pipeline is None or pipeline.is_archived:
        raise InvalidInputError("Selecciona un embudo activo del negocio")
    stage = await session.scalar(
        select(SalesStage).where(
            SalesStage.id == body.stage_id, SalesStage.pipeline_id == body.pipeline_id
        )
    )
    if stage is None:
        raise InvalidInputError("La etapa seleccionada no pertenece a ese embudo")
    contact = await crm.find_contact(session, body.contact_id)
    if body.conversation_id is not None:
        conv = await session.scalar(
            select(Conversation.id).where(
                Conversation.id == body.conversation_id,
                Conversation.contact_id == contact.id,
            )
        )
        if conv is None:
            raise InvalidInputError("La conversación no corresponde al contacto seleccionado")
    if body.catalog_item_id is not None:
        item = await session.get(CatalogItem, body.catalog_item_id)
        if item is None:
            raise InvalidInputError("El producto o servicio de catálogo no existe")
    await _validate_owner(session, member.tenant_id, body.owner_user_id)

    probability = body.probability if body.probability is not None else stage.default_probability
    opp = SalesOpportunity(
        tenant_id=member.tenant_id,
        pipeline_id=body.pipeline_id,
        stage_id=body.stage_id,
        contact_id=contact.id,
        conversation_id=body.conversation_id,
        catalog_item_id=body.catalog_item_id,
        title=body.title,
        interest_item=body.interest_item,
        estimated_value=body.estimated_value,
        currency=body.currency,
        owner_user_id=body.owner_user_id,
        origin=body.origin,
        probability=probability,
        expected_close_date=body.expected_close_date,
        status="open",
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(opp)
    await session.flush()

    event = SalesOpportunityEvent(
        tenant_id=member.tenant_id,
        opportunity_id=opp.id,
        event_type="created",
        to_stage_id=stage.id,
        to_status="open",
        note=f"Oportunidad creada en etapa «{stage.name}».",
        source="panel",
        actor_user_id=member.user_id,
    )
    session.add(event)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="opportunities.create",
        entity_type="sales_opportunity",
        entity_id=opp.id,
        diff={"pipeline_id": str(opp.pipeline_id), "stage_id": str(opp.stage_id)},
    )
    await session.flush()
    return await get_opportunity_detail(session, opp.id)


async def get_opportunity_detail(
    session: AsyncSession, opportunity_id: uuid.UUID
) -> OpportunityDetail:
    row = (
        await session.execute(
            select(SalesOpportunity, Contact)
            .join(Contact, Contact.id == SalesOpportunity.contact_id)
            .where(SalesOpportunity.id == opportunity_id)
        )
    ).first()
    if row is None:
        raise NotFoundError
    opp, contact = row
    events = list(
        await session.scalars(
            select(SalesOpportunityEvent)
            .where(SalesOpportunityEvent.opportunity_id == opp.id)
            .order_by(SalesOpportunityEvent.created_at.desc(), SalesOpportunityEvent.id.desc())
        )
    )
    return OpportunityDetail(
        **_opportunity_view(opp, contact).model_dump(),
        events=[OpportunityEventView.model_validate(e) for e in events],
    )


async def update_opportunity(
    session: AsyncSession, member: Member, opportunity_id: uuid.UUID, body: OpportunityPatch
) -> OpportunityDetail:
    opp = await session.get(SalesOpportunity, opportunity_id, with_for_update=True)
    if opp is None:
        raise NotFoundError
    changes = body.model_dump(exclude_unset=True)
    note = changes.pop("note", None)
    if not changes:
        return await get_opportunity_detail(session, opp.id)

    if "owner_user_id" in changes:
        await _validate_owner(session, member.tenant_id, changes["owner_user_id"])

    if "stage_id" in changes and changes["stage_id"] is not None:
        stage = await session.scalar(
            select(SalesStage).where(
                SalesStage.id == changes["stage_id"],
                SalesStage.pipeline_id == opp.pipeline_id,
            )
        )
        if stage is None:
            raise InvalidInputError("La etapa destino no pertenece al embudo de esta oportunidad")

    if "status" in changes and changes["status"] == "lost":
        reason = changes.get("close_reason") or opp.close_reason
        if not reason or not str(reason).strip():
            raise InvalidInputError(
                "Indica el motivo de cierre al marcar una oportunidad como perdida"
            )

    prev_stage = opp.stage_id
    prev_status = opp.status
    prev_owner = opp.owner_user_id

    for key, value in changes.items():
        setattr(opp, key, value)
    opp.updated_by = member.user_id

    if "status" in changes:
        if opp.status in ("won", "lost") and prev_status == "open":
            opp.closed_at = datetime.now(UTC)
        elif opp.status == "open":
            opp.closed_at = None

    if opp.stage_id != prev_stage:
        session.add(
            SalesOpportunityEvent(
                tenant_id=member.tenant_id,
                opportunity_id=opp.id,
                event_type="stage_changed",
                from_stage_id=prev_stage,
                to_stage_id=opp.stage_id,
                note=note,
                source="panel",
                actor_user_id=member.user_id,
            )
        )
    if opp.status != prev_status:
        session.add(
            SalesOpportunityEvent(
                tenant_id=member.tenant_id,
                opportunity_id=opp.id,
                event_type="status_changed",
                from_status=prev_status,
                to_status=opp.status,
                note=opp.close_reason or note,
                source="panel",
                actor_user_id=member.user_id,
            )
        )
    if opp.status != prev_status and opp.status in ("won", "lost"):
        from app.services import followups

        await followups.cancel_for_opportunity(
            session, opp.id, "opportunity_closed", actor_user_id=member.user_id
        )
    elif opp.stage_id != prev_stage:
        from app.services import followups

        await followups.cancel_for_opportunity(
            session, opp.id, "opportunity_changed", actor_user_id=member.user_id
        )
    if opp.owner_user_id != prev_owner:
        session.add(
            SalesOpportunityEvent(
                tenant_id=member.tenant_id,
                opportunity_id=opp.id,
                event_type="owner_changed",
                note=note,
                source="panel",
                actor_user_id=member.user_id,
            )
        )
    if opp.stage_id == prev_stage and opp.status == prev_status and opp.owner_user_id == prev_owner:
        session.add(
            SalesOpportunityEvent(
                tenant_id=member.tenant_id,
                opportunity_id=opp.id,
                event_type="updated",
                note=note,
                source="panel",
                actor_user_id=member.user_id,
            )
        )

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="opportunities.update",
        entity_type="sales_opportunity",
        entity_id=opp.id,
        diff={"fields": sorted(changes.keys()), "status": opp.status},
    )
    await session.flush()
    return await get_opportunity_detail(session, opp.id)


async def upsert_automated_opportunity(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    pipeline_id: uuid.UUID,
    stage_id: uuid.UUID,
    contact_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    title: str,
    interest_item: str | None = None,
    estimated_value: Decimal | None = None,
    currency: str = "USD",
    idempotency_key: str,
    source: Literal["agent", "rule"] = "rule",
    reason: str | None = None,
) -> SalesOpportunity:
    """Crea o actualiza una oportunidad desde una acción autorizada con idempotencia."""
    stage = await session.scalar(
        select(SalesStage).where(SalesStage.id == stage_id, SalesStage.pipeline_id == pipeline_id)
    )
    if stage is None:
        raise InvalidInputError("Etapa o embudo inválido para la acción automática")

    opp_id = await session.scalar(
        insert(SalesOpportunity)
        .values(
            tenant_id=tenant_id,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            contact_id=contact_id,
            conversation_id=conversation_id,
            title=title[:120],
            interest_item=interest_item[:120] if interest_item else None,
            estimated_value=estimated_value,
            currency=currency[:3].upper(),
            origin=source,
            probability=stage.default_probability,
            status="open",
            idempotency_key=idempotency_key,
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "idempotency_key"],
            index_where=SalesOpportunity.idempotency_key.is_not(None),
        )
        .returning(SalesOpportunity.id)
    )
    if opp_id is None:
        existing = await session.scalar(
            select(SalesOpportunity).where(
                SalesOpportunity.tenant_id == tenant_id,
                SalesOpportunity.idempotency_key == idempotency_key,
            )
        )
        assert existing is not None
        return existing

    opp = await session.get(SalesOpportunity, opp_id)
    session.add(
        SalesOpportunityEvent(
            tenant_id=tenant_id,
            opportunity_id=opp.id,
            event_type="created",
            to_stage_id=stage_id,
            to_status="open",
            note=reason or "Creada por automatización autorizada.",
            source=source,
            actor_user_id=None,
        )
    )
    audit.record(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action="opportunities.auto.create",
        entity_type="sales_opportunity",
        entity_id=opp.id,
        diff={"source": source, "stage_id": str(stage_id)},
    )
    await session.flush()
    return opp


async def move_automated_opportunity(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID,
    stage_id: uuid.UUID,
    source: Literal["agent", "rule"] = "rule",
    reason: str | None = None,
) -> SalesOpportunity | None:
    """Mueve la oportunidad abierta más reciente del contacto en ese embudo a la etapa indicada."""
    stage = await session.get(SalesStage, stage_id)
    if stage is None:
        raise InvalidInputError("Etapa destino no pertenece al negocio")
    opp = await session.scalar(
        select(SalesOpportunity)
        .where(
            SalesOpportunity.contact_id == contact_id,
            SalesOpportunity.pipeline_id == stage.pipeline_id,
            SalesOpportunity.status == "open",
        )
        .order_by(SalesOpportunity.updated_at.desc())
        .limit(1)
        .with_for_update()
    )
    if opp is None or opp.stage_id == stage.id:
        return opp
    prev_stage = opp.stage_id
    opp.stage_id = stage.id
    from app.services import followups

    await followups.cancel_for_opportunity(session, opp.id, "opportunity_changed")
    session.add(
        SalesOpportunityEvent(
            tenant_id=tenant_id,
            opportunity_id=opp.id,
            event_type="stage_changed",
            from_stage_id=prev_stage,
            to_stage_id=stage.id,
            note=reason or "Etapa actualizada por automatización autorizada.",
            source=source,
            actor_user_id=None,
        )
    )
    audit.record(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action="opportunities.auto.move",
        entity_type="sales_opportunity",
        entity_id=opp.id,
        diff={"source": source, "from_stage_id": str(prev_stage), "to_stage_id": str(stage.id)},
    )
    await session.flush()
    return opp
