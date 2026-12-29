"""Modelos del Módulo 04 de Fase 2: plantillas y campañas de WhatsApp con RLS."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey

TEMPLATE_CATEGORIES = ("marketing", "utility", "authentication")
TEMPLATE_META_STATUSES = (
    "pending",
    "approved",
    "rejected",
    "paused",
    "disabled",
    "unverified",
)
CAMPAIGN_STATUSES = (
    "draft",
    "scheduled",
    "running",
    "paused",
    "completed",
    "cancelled",
)
RECIPIENT_STATUSES = (
    "pending",
    "accepted",
    "delivered",
    "read",
    "replied",
    "failed",
    "skipped",
    "cancelled",
)


class WhatsAppTemplate(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Plantilla de WhatsApp administrada por empresa.

    Restricción: `meta_status = 'approved'` solo se establece tras confirmación real
    de Meta (sincronización con WABA), nunca manualmente desde Saint.
    """

    __tablename__ = "whatsapp_templates"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(
            "uq_whatsapp_templates_tenant_name_lang",
            "tenant_id",
            text("lower(name)"),
            text("lower(language)"),
            unique=True,
        ),
        Index("ix_whatsapp_templates_tenant_status", "tenant_id", "meta_status"),
        CheckConstraint(
            "category IN ('marketing', 'utility', 'authentication')",
            name="category",
        ),
        CheckConstraint(
            "meta_status IN ("
            "'pending', 'approved', 'rejected', 'paused', 'disabled', 'unverified'"
            ")",
            name="meta_status",
        ),
    )

    channel_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("channel_instances.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text, server_default="es")
    category: Mapped[str] = mapped_column(Text, server_default="marketing")
    header_text: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    footer_text: Mapped[str | None] = mapped_column(Text)
    variables: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    meta_template_id: Mapped[str | None] = mapped_column(Text)
    meta_status: Mapped[str] = mapped_column(Text, server_default="pending")
    meta_rejection_reason: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class WhatsAppCampaign(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Campaña de WhatsApp con audiencia filtrada, aprobación, límites y trazabilidad."""

    __tablename__ = "whatsapp_campaigns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "template_id"],
            ["whatsapp_templates.tenant_id", "whatsapp_templates.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_whatsapp_campaigns_tenant_status", "tenant_id", "status", "scheduled_for"),
        Index(
            "ix_whatsapp_campaigns_due",
            "scheduled_for",
            postgresql_where=text("status IN ('scheduled', 'running')"),
        ),
        CheckConstraint(
            "status IN ('draft', 'scheduled', 'running', 'paused', 'completed', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "rate_limit_per_minute >= 1 AND rate_limit_per_minute <= 600",
            name="rate_limit_range",
        ),
        CheckConstraint(
            "contact_cooldown_hours >= 1 AND contact_cooldown_hours <= 720",
            name="cooldown_range",
        ),
        CheckConstraint(
            "max_recipients IS NULL OR max_recipients >= 1",
            name="max_recipients_positive",
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    template_id: Mapped[uuid.UUID]
    channel_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("channel_instances.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    audience_filters: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    audience_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    variable_mapping: Mapped[dict[str, str]] = mapped_column(JSONB, server_default="{}")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, server_default="30")
    contact_cooldown_hours: Mapped[int] = mapped_column(Integer, server_default="72")
    max_recipients: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppCampaignRecipient(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Destinatario individual de una campaña, con separación estricta de estados de entrega."""

    __tablename__ = "whatsapp_campaign_recipients"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        UniqueConstraint("tenant_id", "campaign_id", "contact_id"),
        UniqueConstraint("tenant_id", "campaign_id", "phone_e164"),
        ForeignKeyConstraint(
            ["tenant_id", "campaign_id"],
            ["whatsapp_campaigns.tenant_id", "whatsapp_campaigns.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_campaign_recipients_tenant_camp_status",
            "tenant_id",
            "campaign_id",
            "status",
        ),
        Index("ix_campaign_recipients_tenant_contact", "tenant_id", "contact_id", "created_at"),
        Index("ix_campaign_recipients_outbound_msg", "outbound_message_id"),
        CheckConstraint(
            "status IN ("
            "'pending', 'accepted', 'delivered', 'read', "
            "'replied', 'failed', 'skipped', 'cancelled'"
            ")",
            name="status",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
    )

    campaign_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    phone_e164: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    outbound_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    external_message_id: Mapped[str | None] = mapped_column(Text)
    rendered_params: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    skip_reason: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
