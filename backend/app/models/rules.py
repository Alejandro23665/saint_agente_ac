"""Modelos del motor de reglas y acciones (Módulo 04)."""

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

TRIGGER_TYPES = (
    "first_message",
    "keyword",
    "intent",
    "sentiment",
    "tag",
    "channel",
    "business_hours",
    "customer_data",
    "conversation_status",
    "inactivity",
)


class AutomationRule(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Regla empresarial configurable: CUANDO condiciones -> ENTONCES acciones."""

    __tablename__ = "automation_rules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(
            "uq_automation_rules_tenant_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
        ),
        Index(
            "ix_automation_rules_tenant_active_priority",
            "tenant_id",
            "is_active",
            "priority",
        ),
        CheckConstraint(
            "trigger_type IN ("
            "'first_message', 'keyword', 'intent', 'sentiment', 'tag', "
            "'channel', 'business_hours', 'customer_data', 'conversation_status', 'inactivity'"
            ")",
            name="trigger_type",
        ),
        CheckConstraint("condition_logic IN ('all', 'any')", name="condition_logic"),
        CheckConstraint("priority >= 1 AND priority <= 10000", name="priority_range"),
        CheckConstraint(
            "max_executions_per_conversation >= 1 AND max_executions_per_conversation <= 100",
            name="max_executions",
        ),
        CheckConstraint("cooldown_seconds >= 0 AND cooldown_seconds <= 86400", name="cooldown"),
        CheckConstraint(
            "(trigger_type != 'inactivity') OR "
            "(inactivity_minutes IS NOT NULL AND inactivity_minutes >= 1)",
            name="inactivity_minutes",
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default="true")
    priority: Mapped[int] = mapped_column(Integer, server_default="100")
    trigger_type: Mapped[str] = mapped_column(Text)
    condition_logic: Mapped[str] = mapped_column(Text, server_default="all")
    conditions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    channels: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL")
    )
    max_executions_per_conversation: Mapped[int] = mapped_column(Integer, server_default="1")
    cooldown_seconds: Mapped[int] = mapped_column(Integer, server_default="0")
    inactivity_minutes: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class RuleExecution(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Registro verificable e idempotente de cada evaluación/ejecución de regla."""

    __tablename__ = "rule_executions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["automation_rules.tenant_id", "automation_rules.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "idempotency_key"),
        Index("ix_rule_executions_tenant_rule_created", "tenant_id", "rule_id", "created_at"),
        Index(
            "ix_rule_executions_tenant_conv_rule",
            "tenant_id",
            "conversation_id",
            "rule_id",
        ),
        CheckConstraint(
            "status IN ("
            "'executed', 'pending_confirmation', 'approved', 'rejected', 'skipped', 'failed'"
            ")",
            name="status",
        ),
    )

    rule_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    contact_id: Mapped[uuid.UUID | None]
    trigger_event: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    is_simulation: Mapped[bool] = mapped_column(server_default="false")
    matched_conditions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    action_results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    error: Mapped[str | None] = mapped_column(Text)
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuleTimer(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Temporizador persistente y cancelable para reglas de inactividad."""

    __tablename__ = "rule_timers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["automation_rules.tenant_id", "automation_rules.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        Index(
            "uq_rule_timers_scheduled",
            "tenant_id",
            "rule_id",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'scheduled'"),
        ),
        Index(
            "ix_rule_timers_due",
            "due_at",
            postgresql_where=text("status = 'scheduled'"),
        ),
        CheckConstraint("status IN ('scheduled', 'fired', 'cancelled')", name="status"),
    )

    rule_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    contact_id: Mapped[uuid.UUID]
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="scheduled")
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
