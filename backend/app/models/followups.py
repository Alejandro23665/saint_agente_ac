"""Modelos del Módulo 02 de Fase 2: reglas y cola persistente de seguimiento automático."""

import uuid
from datetime import datetime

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

FOLLOWUP_TRIGGER_TYPES = ("conversation_no_reply", "opportunity_inactive")
FOLLOWUP_STATUSES = (
    "pending_review",
    "scheduled",
    "sending",
    "sent",
    "cancelled",
    "failed",
)
FOLLOWUP_CHANNELS = ("whatsapp", "instagram")


class FollowupRule(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Regla configurable por empresa para seguimientos comerciales controlados."""

    __tablename__ = "followup_rules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(
            "uq_followup_rules_tenant_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
        ),
        Index(
            "ix_followup_rules_tenant_active_trigger",
            "tenant_id",
            "is_active",
            "trigger_type",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "stage_id"],
            ["sales_stages.tenant_id", "sales_stages.id"],
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "trigger_type IN ('conversation_no_reply', 'opportunity_inactive')",
            name="trigger_type",
        ),
        CheckConstraint(
            "delay_minutes >= 15 AND delay_minutes <= 43200",
            name="delay_minutes_range",
        ),
        CheckConstraint(
            "max_per_target >= 1 AND max_per_target <= 3",
            name="max_per_target_range",
        ),
        CheckConstraint(
            "cooldown_hours >= 1 AND cooldown_hours <= 720",
            name="cooldown_hours_range",
        ),
        CheckConstraint(
            "max_attempts >= 1 AND max_attempts <= 5",
            name="max_attempts_range",
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default="true")
    trigger_type: Mapped[str] = mapped_column(Text)
    pipeline_id: Mapped[uuid.UUID | None]
    stage_id: Mapped[uuid.UUID | None]
    channels: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    delay_minutes: Mapped[int] = mapped_column(Integer, server_default="1440")
    respect_business_hours: Mapped[bool] = mapped_column(server_default="true")
    schedule_window_start: Mapped[str | None] = mapped_column(Text)
    schedule_window_end: Mapped[str | None] = mapped_column(Text)
    message_template: Mapped[str] = mapped_column(Text)
    requires_review: Mapped[bool] = mapped_column(server_default="true")
    max_per_target: Mapped[int] = mapped_column(Integer, server_default="1")
    cooldown_hours: Mapped[int] = mapped_column(Integer, server_default="24")
    max_attempts: Mapped[int] = mapped_column(Integer, server_default="3")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class FollowupJob(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Seguimiento individual persistente, idempotente y trazable en cola."""

    __tablename__ = "followup_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["followup_rules.tenant_id", "followup_rules.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="SET NULL",
        ),
        Index(
            "ix_followup_jobs_due",
            "scheduled_for",
            postgresql_where=text("status = 'scheduled'"),
        ),
        Index(
            "ix_followup_jobs_tenant_status_sched",
            "tenant_id",
            "status",
            "scheduled_for",
        ),
        Index("ix_followup_jobs_tenant_contact", "tenant_id", "contact_id", "created_at"),
        Index("ix_followup_jobs_tenant_conv", "tenant_id", "conversation_id"),
        Index("ix_followup_jobs_tenant_opp", "tenant_id", "opportunity_id"),
        CheckConstraint(
            "channel IN ('whatsapp', 'instagram')",
            name="channel",
        ),
        CheckConstraint(
            "trigger_type IN ('conversation_no_reply', 'opportunity_inactive')",
            name="trigger_type",
        ),
        CheckConstraint(
            "status IN ('pending_review', 'scheduled', 'sending', 'sent', 'cancelled', 'failed')",
            name="status",
        ),
        CheckConstraint("step_number >= 1 AND step_number <= 3", name="step_number_range"),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("max_attempts >= 1 AND max_attempts <= 5", name="max_attempts_range"),
    )

    rule_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    opportunity_id: Mapped[uuid.UUID | None]
    outbound_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    channel: Mapped[str] = mapped_column(Text)
    trigger_type: Mapped[str] = mapped_column(Text)
    step_number: Mapped[int] = mapped_column(Integer, server_default="1")
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="scheduled")
    rendered_body: Mapped[str] = mapped_column(Text)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, server_default="3")
    last_error: Mapped[str | None] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
