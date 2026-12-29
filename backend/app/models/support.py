"""Casos de soporte y su historial interno, aislados por negocio."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, TenantOwned, Timestamps, UUIDPrimaryKey

ACTIVE_SQL = "status IN ('new', 'in_progress', 'waiting_customer', 'waiting_team')"


class SupportTicket(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "request_id"),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            f"{ACTIVE_SQL} OR status IN ('resolved', 'closed')",
            name="status",
        ),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority"),
        CheckConstraint(
            "category IN ('general', 'technical', 'billing', 'complaint', 'account', 'other')",
            name="category",
        ),
        Index(
            "uq_support_active_contact",
            "tenant_id",
            "contact_id",
            unique=True,
            postgresql_where=text(ACTIVE_SQL),
        ),
        Index("ix_support_tenant_status_updated", "tenant_id", "status", "updated_at"),
        Index("ix_support_tenant_owner", "tenant_id", "owner_user_id"),
    )

    contact_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sales_opportunities.id", ondelete="SET NULL")
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    request_id: Mapped[uuid.UUID]
    subject: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, server_default="general")
    priority: Mapped[str] = mapped_column(Text, server_default="normal")
    status: Mapped[str] = mapped_column(Text, server_default="new")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportEvent(UUIDPrimaryKey, TenantOwned, CreatedAt, Base):
    __tablename__ = "support_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "ticket_id"],
            ["support_tickets.tenant_id", "support_tickets.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "ticket_id", "request_id"),
        CheckConstraint(
            "kind IN ('created', 'updated', 'note', 'reply', 'attachment', 'escalated', "
            "'ai_suggestion')",
            name="kind",
        ),
        Index("ix_support_events_tenant_ticket_created", "tenant_id", "ticket_id", "created_at"),
    )

    ticket_id: Mapped[uuid.UUID]
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    request_id: Mapped[uuid.UUID | None]
    kind: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
