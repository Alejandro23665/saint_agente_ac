"""Servicio de campañas y plantillas de WhatsApp (Fase 2 · Módulo 04).

Reglas de cumplimiento y seguridad:
- Nunca marca una plantilla como 'approved' desde Saint sin confirmación de Meta.
- Nunca incluye contactos sin consentimiento explícito válido (opted_in_at), dados de baja
  (opted_out_at), bloqueados, grupos ni teléfonos duplicados.
- Separa estrictamente 'accepted' (aceptado por API) de 'delivered', 'read' y 'replied'.
- Todo envío usa idempotencia por (tenant_id, idempotency_key), límites de velocidad
  configurables por campaña y enfriamiento (cooldown) por contacto.
- Nunca ejecuta envíos reales en pruebas ni sin aprobación/programación explícita en una
  cuenta WhatsApp Cloud API oficial configurada y activa.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.models import (
    ChannelInstance,
    Contact,
    CRMContactTag,
    Tenant,
    WhatsAppCampaign,
    WhatsAppCampaignRecipient,
    WhatsAppTemplate,
)
from app.models.enums import Channel, ChannelProvider, InstanceStatus
from app.services import audit, crm, subscription
from app.services.members import (
    ConflictError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

logger = logging.getLogger(__name__)

TemplateCategory = Literal["marketing", "utility", "authentication"]
TemplateMetaStatus = Literal[
    "pending", "approved", "rejected", "paused", "disabled", "unverified"
]
CampaignStatus = Literal["draft", "scheduled", "running", "paused", "completed", "cancelled"]
RecipientStatus = Literal[
    "pending", "accepted", "delivered", "read", "replied", "failed", "skipped", "cancelled"
]

TEMPLATE_NAME_RE = re.compile(r"^[a-z0-9_]{1,128}$")
TEMPLATE_VAR_RE = re.compile(r"\{\{(\d+)\}\}")
LANG_RE = re.compile(r"^[a-z]{2}(_[A-Z]{2})?$")

TitleText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
DescText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]
BodyText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=2, max_length=1024)
]


def _normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) < 8 or len(digits) > 15:
        return None
    return "+" + digits


def _extract_var_slots(body_text: str) -> list[str]:
    nums = sorted({int(m.group(1)) for m in TEMPLATE_VAR_RE.finditer(body_text)})
    return [str(n) for n in nums]


def _contact_display(contact: Contact) -> str:
    return (
        contact.crm_name
        or contact.display_name
        or contact.phone_e164
        or contact.external_id
        or "Cliente"
    )


class TemplateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    language: str = "es"
    category: TemplateCategory = "marketing"
    channel_instance_id: uuid.UUID | None = None
    header_text: DescText | None = None
    body_text: BodyText
    footer_text: Annotated[
        crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ] | None = None
    variables: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_template(self) -> TemplateInput:
        if not TEMPLATE_NAME_RE.match(self.name):
            raise ValueError(
                "El nombre de plantilla debe usar solo minúsculas, números y guiones bajos"
            )
        if not LANG_RE.match(self.language):
            raise ValueError("Código de idioma no válido (ej. es, es_MX, en_US)")
        slots = _extract_var_slots(self.body_text)
        if not self.variables and slots:
            self.variables = [f"var_{s}" for s in slots]
        return self


class TemplatePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: TemplateCategory | None = None
    channel_instance_id: uuid.UUID | None = None
    header_text: DescText | None = None
    body_text: BodyText | None = None
    footer_text: Annotated[
        crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ] | None = None
    variables: list[str] | None = Field(default=None, max_length=20)


class TemplateView(BaseModel):
    id: uuid.UUID
    channel_instance_id: uuid.UUID | None
    name: str
    language: str
    category: TemplateCategory
    header_text: str | None
    body_text: str
    footer_text: str | None
    variables: list[str]
    meta_template_id: str | None
    meta_status: TemplateMetaStatus
    meta_rejection_reason: str | None
    last_synced_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AudienceFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sales_statuses: list[Literal["lead", "customer", "inactive"]] = Field(default_factory=list)
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    owner_user_id: uuid.UUID | None = None
    origins: list[Literal["whatsapp", "instagram", "manual"]] = Field(default_factory=list)


class AudienceSampleContact(BaseModel):
    id: uuid.UUID
    name: str
    phone_e164: str
    sales_status: str


class AudiencePreview(BaseModel):
    eligible: int = 0
    excluded_opted_out: int = 0
    excluded_no_consent: int = 0
    excluded_blocked: int = 0
    excluded_no_phone: int = 0
    excluded_duplicate: int = 0
    excluded_cooldown: int = 0
    sample_contacts: list[AudienceSampleContact] = Field(default_factory=list)


class CampaignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText
    description: DescText | None = None
    template_id: uuid.UUID
    channel_instance_id: uuid.UUID | None = None
    audience_filters: AudienceFilters = Field(default_factory=AudienceFilters)
    variable_mapping: dict[str, str] = Field(default_factory=dict)
    scheduled_for: datetime | None = None
    rate_limit_per_minute: int = Field(default=30, ge=1, le=600)
    contact_cooldown_hours: int = Field(default=72, ge=1, le=720)
    max_recipients: int | None = Field(default=None, ge=1, le=100000)


class CampaignPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TitleText | None = None
    description: DescText | None = None
    template_id: uuid.UUID | None = None
    channel_instance_id: uuid.UUID | None = None
    audience_filters: AudienceFilters | None = None
    variable_mapping: dict[str, str] | None = None
    scheduled_for: datetime | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=600)
    contact_cooldown_hours: int | None = Field(default=None, ge=1, le=720)
    max_recipients: int | None = Field(default=None, ge=1, le=100000)


class ScheduleCampaignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_for: datetime | None = None


class CampaignMetrics(BaseModel):
    total: int = 0
    pending: int = 0
    accepted: int = 0
    delivered: int = 0
    read: int = 0
    replied: int = 0
    failed: int = 0
    skipped: int = 0
    cancelled: int = 0


class CampaignView(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    template_id: uuid.UUID
    template_name: str
    template_meta_status: TemplateMetaStatus
    channel_instance_id: uuid.UUID | None
    channel_provider: str | None
    channel_identifier: str | None
    status: CampaignStatus
    audience_filters: dict[str, Any]
    audience_snapshot: dict[str, Any]
    variable_mapping: dict[str, str]
    scheduled_for: datetime | None
    rate_limit_per_minute: int
    contact_cooldown_hours: int
    max_recipients: int | None
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    scheduled_by: uuid.UUID | None
    scheduled_at: datetime | None
    paused_by: uuid.UUID | None
    paused_at: datetime | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    metrics: CampaignMetrics
    created_at: datetime
    updated_at: datetime


class CampaignRecipientView(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    phone_e164: str
    status: RecipientStatus
    outbound_message_id: uuid.UUID | None
    external_message_id: str | None
    accepted_at: datetime | None
    delivered_at: datetime | None
    read_at: datetime | None
    replied_at: datetime | None
    failed_at: datetime | None
    error_code: str | None
    error_message: str | None
    skip_reason: str | None
    attempts: int


def _template_view(t: WhatsAppTemplate) -> TemplateView:
    return TemplateView(
        id=t.id,
        channel_instance_id=t.channel_instance_id,
        name=t.name,
        language=t.language,
        category=t.category,  # type: ignore[arg-type]
        header_text=t.header_text,
        body_text=t.body_text,
        footer_text=t.footer_text,
        variables=list(t.variables or []),
        meta_template_id=t.meta_template_id,
        meta_status=t.meta_status,  # type: ignore[arg-type]
        meta_rejection_reason=t.meta_rejection_reason,
        last_synced_at=t.last_synced_at,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


# ---------------------------------------------------------------------------
# Plantillas de WhatsApp
# ---------------------------------------------------------------------------


async def list_templates(session: AsyncSession) -> list[TemplateView]:
    rows = list(
        (
            await session.scalars(
                select(WhatsAppTemplate).order_by(WhatsAppTemplate.created_at.desc())
            )
        ).all()
    )
    return [_template_view(r) for r in rows]


async def create_template(
    session: AsyncSession, member: Member, body: TemplateInput
) -> TemplateView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden administrar plantillas")
    if body.channel_instance_id is not None:
        inst = await session.get(ChannelInstance, body.channel_instance_id)
        if inst is None or inst.deleted_at is not None or inst.channel != Channel.WHATSAPP:
            raise NotFoundError("No encontramos ese número de WhatsApp en este negocio")

    # Restricción: nunca nace aprobada desde Saint; requiere confirmación real de Meta.
    tpl = WhatsAppTemplate(
        tenant_id=member.tenant_id,
        channel_instance_id=body.channel_instance_id,
        name=body.name,
        language=body.language,
        category=body.category,
        header_text=body.header_text,
        body_text=body.body_text,
        footer_text=body.footer_text,
        variables=list(body.variables),
        meta_template_id=None,
        meta_status="pending",
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(tpl)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una plantilla con ese nombre e idioma") from exc
    await session.refresh(tpl)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="whatsapp_template.created",
        entity_type="whatsapp_template",
        entity_id=tpl.id,
        diff={"name": tpl.name, "language": tpl.language, "meta_status": tpl.meta_status},
    )
    return _template_view(tpl)


async def update_template(
    session: AsyncSession, member: Member, template_id: uuid.UUID, body: TemplatePatch
) -> TemplateView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden editar plantillas")
    tpl = await session.get(WhatsAppTemplate, template_id, with_for_update=True)
    if tpl is None:
        raise NotFoundError("No encontramos esa plantilla")

    changes = body.model_dump(exclude_unset=True)
    if "channel_instance_id" in changes and changes["channel_instance_id"] is not None:
        inst = await session.get(ChannelInstance, changes["channel_instance_id"])
        if inst is None or inst.deleted_at is not None or inst.channel != Channel.WHATSAPP:
            raise NotFoundError("No encontramos ese número de WhatsApp en este negocio")

    for field, val in changes.items():
        setattr(tpl, field, val)
    # Si cambia el texto o categoría localmente, vuelve a pendiente de confirmación por Meta.
    if {"body_text", "header_text", "footer_text", "category"} & set(changes.keys()):
        tpl.meta_status = "pending"
        tpl.meta_rejection_reason = None
    tpl.updated_by = member.user_id

    await session.flush()
    await session.refresh(tpl)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="whatsapp_template.updated",
        entity_type="whatsapp_template",
        entity_id=tpl.id,
        diff={"fields": sorted(changes.keys()), "meta_status": tpl.meta_status},
    )
    return _template_view(tpl)


async def delete_template(
    session: AsyncSession, member: Member, template_id: uuid.UUID
) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden eliminar plantillas")
    tpl = await session.get(WhatsAppTemplate, template_id, with_for_update=True)
    if tpl is None:
        raise NotFoundError("No encontramos esa plantilla")
    in_use = await session.scalar(
        select(WhatsAppCampaign.id).where(WhatsAppCampaign.template_id == tpl.id).limit(1)
    )
    if in_use is not None:
        raise ConflictError("No puedes eliminar una plantilla usada por una campaña")
    name = tpl.name
    await session.delete(tpl)
    await session.flush()
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="whatsapp_template.deleted",
        entity_type="whatsapp_template",
        entity_id=template_id,
        diff={"name": name},
    )


async def apply_meta_template_sync(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    channel_instance_id: uuid.UUID,
    remote_templates: list[dict[str, Any]],
) -> int:
    """Actualiza el estado de aprobación SOLO con respuestas reales recibidas desde Meta."""
    status_map = {
        "APPROVED": "approved",
        "PENDING": "pending",
        "REJECTED": "rejected",
        "PAUSED": "paused",
        "DISABLED": "disabled",
    }
    now = datetime.now(UTC)
    synced = 0
    for item in remote_templates:
        name = str(item.get("name", "")).strip().lower()
        language = str(item.get("language", "es")).strip()
        meta_id = str(item.get("id", "")).strip() or None
        raw_status = str(item.get("status", "")).upper()
        if not name or not meta_id or raw_status not in status_map:
            continue
        meta_status = status_map[raw_status]
        reason = str(item.get("rejected_reason", "")).strip() or None
        category = str(item.get("category", "marketing")).lower()
        if category not in ("marketing", "utility", "authentication"):
            category = "marketing"

        existing = await session.scalar(
            select(WhatsAppTemplate).where(
                func.lower(WhatsAppTemplate.name) == name,
                func.lower(WhatsAppTemplate.language) == language.lower(),
            )
        )
        if existing is not None:
            existing.meta_template_id = meta_id
            existing.meta_status = meta_status
            existing.meta_rejection_reason = reason
            existing.last_synced_at = now
            existing.channel_instance_id = channel_instance_id
            synced += 1
        else:
            body_text = str(item.get("body_text") or f"Plantilla {name}")[:1024]
            session.add(
                WhatsAppTemplate(
                    tenant_id=tenant_id,
                    channel_instance_id=channel_instance_id,
                    name=name,
                    language=language,
                    category=category,
                    body_text=body_text,
                    variables=_extract_var_slots(body_text),
                    meta_template_id=meta_id,
                    meta_status=meta_status,
                    meta_rejection_reason=reason,
                    last_synced_at=now,
                )
            )
            synced += 1
    await session.flush()
    return synced


async def request_meta_sync(session: AsyncSession, member: Member) -> dict[str, Any]:
    """Requiere una cuenta oficial de WhatsApp Cloud API (Módulo 03) configurada con WABA."""
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden sincronizar plantillas")
    inst = await session.scalar(
        select(ChannelInstance)
        .where(
            ChannelInstance.channel == Channel.WHATSAPP,
            ChannelInstance.provider == ChannelProvider.META_CLOUD,
            ChannelInstance.deleted_at.is_(None),
            ChannelInstance.status == InstanceStatus.OPEN,
        )
        .limit(1)
    )
    if (
        inst is None
        or not (inst.settings or {}).get("waba_id")
        or not inst.instance_token_encrypted
    ):
        raise ConflictError(
            "No hay una cuenta de WhatsApp Cloud API oficial configurada con WABA para "
            "sincronizar estados de aprobación desde Meta. Configura WhatsApp API oficial "
            "(Módulo 03) antes de sincronizar o enviar campañas."
        )
    return {
        "status": "ready",
        "channel_instance_id": str(inst.id),
        "waba_id": str(inst.settings["waba_id"]),
    }


# ---------------------------------------------------------------------------
# Audiencia y exclusiones estrictas
# ---------------------------------------------------------------------------


async def _evaluate_audience(
    session: AsyncSession,
    filters: AudienceFilters,
    *,
    cooldown_hours: int = 72,
    max_recipients: int | None = None,
    now: datetime | None = None,
) -> tuple[AudiencePreview, list[tuple[Contact, str]]]:
    now = now or datetime.now(UTC)
    stmt = select(Contact).where(Contact.is_group.is_(False))
    if filters.sales_statuses:
        stmt = stmt.where(Contact.sales_status.in_(filters.sales_statuses))
    if filters.owner_user_id is not None:
        stmt = stmt.where(Contact.owner_user_id == filters.owner_user_id)
    if filters.origins:
        allowed_channels = []
        include_manual = "manual" in filters.origins
        if "whatsapp" in filters.origins:
            allowed_channels.append(Channel.WHATSAPP)
        if "instagram" in filters.origins:
            allowed_channels.append(Channel.INSTAGRAM)
        if allowed_channels and include_manual:
            stmt = stmt.where(Contact.channel.in_(allowed_channels) | Contact.channel.is_(None))
        elif allowed_channels:
            stmt = stmt.where(Contact.channel.in_(allowed_channels))
        elif include_manual:
            stmt = stmt.where(Contact.channel.is_(None))

    if filters.tag_ids:
        tagged_ids = select(CRMContactTag.contact_id).where(
            CRMContactTag.tag_id.in_(filters.tag_ids)
        )
        stmt = stmt.where(Contact.id.in_(tagged_ids))

    contacts = list((await session.scalars(stmt.order_by(Contact.created_at.desc()))).all())

    cutoff = now - timedelta(hours=cooldown_hours)
    recent_contact_ids = set(
        (
            await session.scalars(
                select(WhatsAppCampaignRecipient.contact_id).where(
                    WhatsAppCampaignRecipient.status.in_(
                        ("pending", "accepted", "delivered", "read", "replied")
                    ),
                    WhatsAppCampaignRecipient.created_at >= cutoff,
                )
            )
        ).all()
    )

    preview = AudiencePreview()
    eligible_pairs: list[tuple[Contact, str]] = []
    seen_phones: set[str] = set()

    for c in contacts:
        if c.blocked:
            preview.excluded_blocked += 1
            continue
        if c.opted_out_at is not None:
            preview.excluded_opted_out += 1
            continue
        if c.opted_in_at is None:
            preview.excluded_no_consent += 1
            continue
        phone = _normalize_phone(c.crm_phone or c.phone_e164)
        if phone is None:
            preview.excluded_no_phone += 1
            continue
        if phone in seen_phones:
            preview.excluded_duplicate += 1
            continue
        if c.id in recent_contact_ids:
            preview.excluded_cooldown += 1
            continue

        seen_phones.add(phone)
        eligible_pairs.append((c, phone))
        if max_recipients is not None and len(eligible_pairs) >= max_recipients:
            break

    preview.eligible = len(eligible_pairs)
    preview.sample_contacts = [
        AudienceSampleContact(
            id=c.id,
            name=_contact_display(c),
            phone_e164=phone,
            sales_status=c.sales_status,
        )
        for c, phone in eligible_pairs[:10]
    ]
    return preview, eligible_pairs


async def preview_audience(
    session: AsyncSession,
    filters: AudienceFilters,
    *,
    cooldown_hours: int = 72,
    max_recipients: int | None = None,
) -> AudiencePreview:
    preview, _ = await _evaluate_audience(
        session, filters, cooldown_hours=cooldown_hours, max_recipients=max_recipients
    )
    return preview


# ---------------------------------------------------------------------------
# Campañas: CRUD, aprobación, programación, pausa, cancelación y resultados
# ---------------------------------------------------------------------------


def _render_params(
    template: WhatsAppTemplate, mapping: dict[str, str], contact: Contact, tenant_name: str
) -> list[str]:
    slots = _extract_var_slots(template.body_text)
    first_name = _contact_display(contact).split(" ", 1)[0]
    params: list[str] = []
    for slot in slots:
        expr = mapping.get(slot, "")
        if expr == "contact.first_name":
            params.append(first_name)
        elif expr == "contact.name":
            params.append(_contact_display(contact))
        elif expr == "contact.company":
            params.append((contact.company or tenant_name).strip())
        elif expr.startswith("static:"):
            params.append(expr[len("static:") :].strip())
        else:
            params.append(first_name if slot == "1" else "")
    return params


async def _serialize_campaigns(
    session: AsyncSession, campaigns: list[WhatsAppCampaign]
) -> list[CampaignView]:
    if not campaigns:
        return []
    camp_ids = [c.id for c in campaigns]
    tpl_ids = {c.template_id for c in campaigns}
    inst_ids = {c.channel_instance_id for c in campaigns if c.channel_instance_id}

    tpls = {
        t.id: t
        for t in (
            await session.scalars(select(WhatsAppTemplate).where(WhatsAppTemplate.id.in_(tpl_ids)))
        ).all()
    }
    insts: dict[uuid.UUID, ChannelInstance] = {}
    if inst_ids:
        insts = {
            i.id: i
            for i in (
                await session.scalars(
                    select(ChannelInstance).where(ChannelInstance.id.in_(inst_ids))
                )
            ).all()
        }

    metric_rows = (
        await session.execute(
            select(
                WhatsAppCampaignRecipient.campaign_id,
                WhatsAppCampaignRecipient.status,
                func.count(WhatsAppCampaignRecipient.id),
            )
            .where(WhatsAppCampaignRecipient.campaign_id.in_(camp_ids))
            .group_by(WhatsAppCampaignRecipient.campaign_id, WhatsAppCampaignRecipient.status)
        )
    ).all()
    metrics_by_camp: dict[uuid.UUID, dict[str, int]] = {}
    for cid, st, cnt in metric_rows:
        bucket = metrics_by_camp.setdefault(cid, {})
        bucket[st] = int(cnt)

    result: list[CampaignView] = []
    for c in campaigns:
        tpl = tpls.get(c.template_id)
        inst = insts.get(c.channel_instance_id) if c.channel_instance_id else None
        m = metrics_by_camp.get(c.id, {})
        total = sum(m.values())
        result.append(
            CampaignView(
                id=c.id,
                name=c.name,
                description=c.description,
                template_id=c.template_id,
                template_name=tpl.name if tpl else "Plantilla",
                template_meta_status=(tpl.meta_status if tpl else "unverified"),  # type: ignore[arg-type]
                channel_instance_id=c.channel_instance_id,
                channel_provider=inst.provider.value if inst else None,
                channel_identifier=inst.display_identifier if inst else None,
                status=c.status,  # type: ignore[arg-type]
                audience_filters=dict(c.audience_filters or {}),
                audience_snapshot=dict(c.audience_snapshot or {}),
                variable_mapping=dict(c.variable_mapping or {}),
                scheduled_for=c.scheduled_for,
                rate_limit_per_minute=c.rate_limit_per_minute,
                contact_cooldown_hours=c.contact_cooldown_hours,
                max_recipients=c.max_recipients,
                created_by=c.created_by,
                approved_by=c.approved_by,
                approved_at=c.approved_at,
                scheduled_by=c.scheduled_by,
                scheduled_at=c.scheduled_at,
                paused_by=c.paused_by,
                paused_at=c.paused_at,
                cancelled_by=c.cancelled_by,
                cancelled_at=c.cancelled_at,
                started_at=c.started_at,
                completed_at=c.completed_at,
                metrics=CampaignMetrics(
                    total=total,
                    pending=m.get("pending", 0),
                    accepted=m.get("accepted", 0),
                    delivered=m.get("delivered", 0),
                    read=m.get("read", 0),
                    replied=m.get("replied", 0),
                    failed=m.get("failed", 0),
                    skipped=m.get("skipped", 0),
                    cancelled=m.get("cancelled", 0),
                ),
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
        )
    return result


async def list_campaigns(
    session: AsyncSession, *, status: CampaignStatus | None = None, limit: int = 100
) -> list[CampaignView]:
    stmt = select(WhatsAppCampaign)
    if status is not None:
        stmt = stmt.where(WhatsAppCampaign.status == status)
    q = stmt.order_by(WhatsAppCampaign.created_at.desc()).limit(limit)
    rows = list((await session.scalars(q)).all())
    return await _serialize_campaigns(session, rows)


async def get_campaign(session: AsyncSession, campaign_id: uuid.UUID) -> CampaignView:
    camp = await session.get(WhatsAppCampaign, campaign_id)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    return (await _serialize_campaigns(session, [camp]))[0]


async def create_campaign(
    session: AsyncSession, member: Member, body: CampaignInput
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden crear campañas")
    tpl = await session.get(WhatsAppTemplate, body.template_id)
    if tpl is None:
        raise NotFoundError("No encontramos la plantilla seleccionada")
    if body.channel_instance_id is not None:
        inst = await session.get(ChannelInstance, body.channel_instance_id)
        if inst is None or inst.deleted_at is not None or inst.channel != Channel.WHATSAPP:
            raise NotFoundError("No encontramos ese número de WhatsApp en este negocio")

    preview, _ = await _evaluate_audience(
        session,
        body.audience_filters,
        cooldown_hours=body.contact_cooldown_hours,
        max_recipients=body.max_recipients,
    )
    camp = WhatsAppCampaign(
        tenant_id=member.tenant_id,
        name=body.name,
        description=body.description,
        template_id=body.template_id,
        channel_instance_id=body.channel_instance_id,
        status="draft",
        audience_filters=body.audience_filters.model_dump(mode="json"),
        audience_snapshot=preview.model_dump(exclude={"sample_contacts"}),
        variable_mapping=dict(body.variable_mapping),
        scheduled_for=body.scheduled_for,
        rate_limit_per_minute=body.rate_limit_per_minute,
        contact_cooldown_hours=body.contact_cooldown_hours,
        max_recipients=body.max_recipients,
        created_by=member.user_id,
    )
    session.add(camp)
    await session.flush()
    await session.refresh(camp)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.created",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
        diff={"name": camp.name, "eligible_preview": preview.eligible},
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def update_campaign(
    session: AsyncSession, member: Member, campaign_id: uuid.UUID, body: CampaignPatch
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden editar campañas")
    camp = await session.get(WhatsAppCampaign, campaign_id, with_for_update=True)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    if camp.status not in ("draft", "paused"):
        raise ConflictError("Solo se pueden editar campañas en borrador o pausadas")

    changes = body.model_dump(exclude_unset=True)
    if (
        "template_id" in changes
        and changes["template_id"] is not None
        and await session.get(WhatsAppTemplate, changes["template_id"]) is None
    ):
        raise NotFoundError("No encontramos la plantilla seleccionada")
    if "channel_instance_id" in changes and changes["channel_instance_id"] is not None:
        inst = await session.get(ChannelInstance, changes["channel_instance_id"])
        if inst is None or inst.deleted_at is not None or inst.channel != Channel.WHATSAPP:
            raise NotFoundError("No encontramos ese número de WhatsApp en este negocio")

    if "audience_filters" in changes and body.audience_filters is not None:
        changes["audience_filters"] = body.audience_filters.model_dump(mode="json")

    for field, val in changes.items():
        setattr(camp, field, val)

    if camp.status == "draft":
        filters = AudienceFilters.model_validate(camp.audience_filters or {})
        preview, _ = await _evaluate_audience(
            session,
            filters,
            cooldown_hours=camp.contact_cooldown_hours,
            max_recipients=camp.max_recipients,
        )
        camp.audience_snapshot = preview.model_dump(exclude={"sample_contacts"})

    await session.flush()
    await session.refresh(camp)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.updated",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
        diff={"fields": sorted(changes.keys())},
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def approve_campaign(
    session: AsyncSession, member: Member, campaign_id: uuid.UUID
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden aprobar campañas")
    camp = await session.get(WhatsAppCampaign, campaign_id, with_for_update=True)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    if camp.status != "draft":
        raise ConflictError("Solo se pueden aprobar campañas en borrador")
    camp.approved_by = member.user_id
    camp.approved_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(camp)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.approved",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def schedule_campaign(
    session: AsyncSession,
    member: Member,
    campaign_id: uuid.UUID,
    body: ScheduleCampaignInput | None = None,
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden programar campañas")
    camp = await session.get(WhatsAppCampaign, campaign_id, with_for_update=True)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    if camp.status not in ("draft", "paused"):
        raise ConflictError("Solo se pueden programar campañas en borrador o pausadas")

    tpl = await session.get(WhatsAppTemplate, camp.template_id)
    if tpl is None or tpl.meta_status != "approved" or not tpl.meta_template_id:
        raise ConflictError(
            "La plantilla debe estar confirmada como aprobada por Meta antes de programar "
            "o enviar la campaña."
        )

    if camp.channel_instance_id is None:
        raise ConflictError("Selecciona un número oficial de WhatsApp Cloud API antes de programar")
    inst = await session.get(ChannelInstance, camp.channel_instance_id)
    if (
        inst is None
        or inst.deleted_at is not None
        or inst.channel != Channel.WHATSAPP
        or inst.provider != ChannelProvider.META_CLOUD
        or inst.status != InstanceStatus.OPEN
    ):
        raise ConflictError(
            "Las campañas requieren una cuenta oficial de WhatsApp Cloud API conectada y activa."
        )

    now = datetime.now(UTC)
    tenant = await session.get(Tenant, member.tenant_id)
    tenant_name = tenant.name if tenant else ""

    if camp.status == "draft":
        filters = AudienceFilters.model_validate(camp.audience_filters or {})
        preview, eligible_pairs = await _evaluate_audience(
            session,
            filters,
            cooldown_hours=camp.contact_cooldown_hours,
            max_recipients=camp.max_recipients,
            now=now,
        )
        camp.audience_snapshot = preview.model_dump(exclude={"sample_contacts"})
        if not eligible_pairs:
            raise ConflictError(
                "No hay destinatarios elegibles con consentimiento válido para esta campaña."
            )
        for contact, phone in eligible_pairs:
            idem = f"camp:{camp.id}:contact:{contact.id}"
            await session.execute(
                insert(WhatsAppCampaignRecipient)
                .values(
                    tenant_id=member.tenant_id,
                    campaign_id=camp.id,
                    contact_id=contact.id,
                    phone_e164=phone,
                    idempotency_key=idem,
                    status="pending",
                    rendered_params=_render_params(
                        tpl, camp.variable_mapping or {}, contact, tenant_name
                    ),
                )
                .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
            )

    if camp.approved_by is None:
        camp.approved_by = member.user_id
        camp.approved_at = now
    camp.scheduled_by = member.user_id
    camp.scheduled_at = now
    desired_sched = body.scheduled_for if body and body.scheduled_for else camp.scheduled_for
    camp.scheduled_for = desired_sched or now
    camp.status = "scheduled"
    await session.flush()
    await session.refresh(camp)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.scheduled",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
        diff={
            "scheduled_for": camp.scheduled_for.isoformat(),
            "eligible": camp.audience_snapshot.get("eligible", 0),
        },
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def pause_campaign(
    session: AsyncSession, member: Member, campaign_id: uuid.UUID
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden pausar campañas")
    camp = await session.get(WhatsAppCampaign, campaign_id, with_for_update=True)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    if camp.status not in ("scheduled", "running"):
        raise ConflictError("Solo se pueden pausar campañas programadas o en curso")
    now = datetime.now(UTC)
    camp.status = "paused"
    camp.paused_by = member.user_id
    camp.paused_at = now
    await session.flush()
    await session.refresh(camp)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.paused",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def cancel_campaign(
    session: AsyncSession, member: Member, campaign_id: uuid.UUID
) -> CampaignView:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueños y administradores pueden cancelar campañas")
    camp = await session.get(WhatsAppCampaign, campaign_id, with_for_update=True)
    if camp is None:
        raise NotFoundError("No encontramos esa campaña")
    if camp.status in ("completed", "cancelled"):
        raise ConflictError("La campaña ya finalizó o fue cancelada")
    now = datetime.now(UTC)
    camp.status = "cancelled"
    camp.cancelled_by = member.user_id
    camp.cancelled_at = now
    await session.execute(
        update(WhatsAppCampaignRecipient)
        .where(
            WhatsAppCampaignRecipient.campaign_id == camp.id,
            WhatsAppCampaignRecipient.status == "pending",
        )
        .values(status="cancelled", skip_reason="campaign_cancelled")
    )
    await session.flush()
    await session.refresh(camp)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="campaign.cancelled",
        entity_type="whatsapp_campaign",
        entity_id=camp.id,
    )
    return (await _serialize_campaigns(session, [camp]))[0]


async def list_recipients(
    session: AsyncSession,
    campaign_id: uuid.UUID,
    *,
    status: RecipientStatus | None = None,
    limit: int = 100,
) -> list[CampaignRecipientView]:
    if await session.get(WhatsAppCampaign, campaign_id) is None:
        raise NotFoundError("No encontramos esa campaña")
    stmt = select(WhatsAppCampaignRecipient).where(
        WhatsAppCampaignRecipient.campaign_id == campaign_id
    )
    if status is not None:
        stmt = stmt.where(WhatsAppCampaignRecipient.status == status)
    rows = list(
        (
            await session.scalars(
                stmt.order_by(WhatsAppCampaignRecipient.updated_at.desc()).limit(limit)
            )
        ).all()
    )
    if not rows:
        return []
    contact_ids = {r.contact_id for r in rows}
    names = {
        c.id: _contact_display(c)
        for c in (
            await session.scalars(select(Contact).where(Contact.id.in_(contact_ids)))
        ).all()
    }
    return [
        CampaignRecipientView(
            id=r.id,
            contact_id=r.contact_id,
            contact_name=names.get(r.contact_id, "Cliente"),
            phone_e164=r.phone_e164,
            status=r.status,  # type: ignore[arg-type]
            outbound_message_id=r.outbound_message_id,
            external_message_id=r.external_message_id,
            accepted_at=r.accepted_at,
            delivered_at=r.delivered_at,
            read_at=r.read_at,
            replied_at=r.replied_at,
            failed_at=r.failed_at,
            error_code=r.error_code,
            error_message=r.error_message,
            skip_reason=r.skip_reason,
            attempts=r.attempts,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Seguimiento real de estados (entregado, leído, respuesta) y worker
# ---------------------------------------------------------------------------


async def record_delivery_status(
    session: AsyncSession,
    external_message_id: str,
    status: Literal["delivered", "read", "failed"],
    *,
    error_code: str | None = None,
    error_message: str | None = None,
) -> int:
    """Actualiza el destinatario SOLO cuando el canal confirma entregado, leído o fallido."""
    rec = await session.scalar(
        select(WhatsAppCampaignRecipient)
        .where(WhatsAppCampaignRecipient.external_message_id == external_message_id)
        .with_for_update()
    )
    if rec is None:
        return 0
    now = datetime.now(UTC)
    if status == "delivered":
        rec.delivered_at = rec.delivered_at or now
        if rec.status == "accepted":
            rec.status = "delivered"
    elif status == "read":
        rec.delivered_at = rec.delivered_at or now
        rec.read_at = rec.read_at or now
        if rec.status in ("accepted", "delivered"):
            rec.status = "read"
    elif status == "failed":
        rec.failed_at = now
        rec.error_code = error_code
        rec.error_message = (error_message or "")[:400] or None
        if rec.status in ("pending", "accepted"):
            rec.status = "failed"
    return 1


async def record_reply_for_contact(session: AsyncSession, contact_id: uuid.UUID) -> int:
    """Marca como 'replied' el envío de campaña más reciente al contacto (últimos 7 días)."""
    cutoff = datetime.now(UTC) - timedelta(days=7)
    rec = await session.scalar(
        select(WhatsAppCampaignRecipient)
        .where(
            WhatsAppCampaignRecipient.contact_id == contact_id,
            WhatsAppCampaignRecipient.status.in_(("accepted", "delivered", "read")),
            WhatsAppCampaignRecipient.accepted_at >= cutoff,
        )
        .order_by(WhatsAppCampaignRecipient.accepted_at.desc())
        .limit(1)
        .with_for_update()
    )
    if rec is None:
        return 0
    now = datetime.now(UTC)
    rec.replied_at = rec.replied_at or now
    rec.status = "replied"
    return 1


async def find_due_campaigns(
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory, limit: int = 20
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT campaign_id, tenant_id FROM due_campaign_batches(:n)"), {"n": limit}
            )
        ).all()
    return [(row.campaign_id, row.tenant_id) for row in rows]


async def process_campaign_batch(
    campaign_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    sender: Any | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
    now: datetime | None = None,
) -> int:
    """Procesa hasta `rate_limit_per_minute` destinatarios pendientes de una campaña.

    `sender`: función async opcional `(inst, tpl, rec) -> external_message_id` provista por
    el cliente oficial de WhatsApp Cloud API (Módulo 03). Sin proveedor oficial activo, la
    campaña se pausa con aviso claro y nunca simula envíos.
    """
    now = now or datetime.now(UTC)
    processed = 0

    async with tenant_session(tenant_id, factory=factory) as session:
        camp = await session.scalar(
            select(WhatsAppCampaign)
            .where(
                WhatsAppCampaign.id == campaign_id,
                WhatsAppCampaign.status.in_(("scheduled", "running")),
            )
            .with_for_update(skip_locked=True)
        )
        if camp is None:
            return 0
        if camp.scheduled_for and camp.scheduled_for > now:
            return 0

        tenant = await session.get(Tenant, tenant_id)
        tpl = await session.get(WhatsAppTemplate, camp.template_id)
        inst = (
            await session.get(ChannelInstance, camp.channel_instance_id)
            if camp.channel_instance_id
            else None
        )

        if (
            tenant is None
            or not tenant.is_active
            or not await subscription.can_bot_answer(session, tenant)
            or tpl is None
            or tpl.meta_status != "approved"
            or inst is None
            or inst.deleted_at is not None
            or inst.provider != ChannelProvider.META_CLOUD
            or inst.status != InstanceStatus.OPEN
            or sender is None
        ):
            camp.status = "paused"
            camp.paused_at = now
            return 0

        if camp.status == "scheduled":
            camp.status = "running"
            camp.started_at = camp.started_at or now

        batch = list(
            (
                await session.scalars(
                    select(WhatsAppCampaignRecipient)
                    .where(
                        WhatsAppCampaignRecipient.campaign_id == camp.id,
                        WhatsAppCampaignRecipient.status == "pending",
                    )
                    .order_by(WhatsAppCampaignRecipient.created_at.asc())
                    .limit(camp.rate_limit_per_minute)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )

        for rec in batch:
            contact = await session.get(Contact, rec.contact_id)
            if (
                contact is None
                or contact.blocked
                or contact.is_group
                or contact.opted_out_at is not None
                or contact.opted_in_at is None
            ):
                rec.status = "skipped"
                rec.skip_reason = "contact_ineligible_at_send"
                continue

            rec.attempts += 1
            try:
                external_id = await sender(inst, tpl, rec)
            except Exception as exc:
                rec.status = "failed"
                rec.failed_at = now
                rec.error_message = str(exc)[:400]
                continue

            # Solo "accepted" por la API — nunca "delivered" ni "read" hasta webhook real.
            rec.external_message_id = str(external_id)
            rec.status = "accepted"
            rec.accepted_at = now
            processed += 1

        remaining = await session.scalar(
            select(WhatsAppCampaignRecipient.id)
            .where(
                WhatsAppCampaignRecipient.campaign_id == camp.id,
                WhatsAppCampaignRecipient.status == "pending",
            )
            .limit(1)
        )
        if remaining is None:
            camp.status = "completed"
            camp.completed_at = now
    return processed
