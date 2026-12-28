"""Modelos del Módulo 01 de Fase 2: embudos de ventas, etapas, oportunidades e historial."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey

STAGE_COLORS = ("slate", "blue", "indigo", "teal", "amber", "emerald", "rose")
OPPORTUNITY_STATUSES = ("open", "won", "lost")
OPPORTUNITY_ORIGINS = ("manual", "whatsapp", "instagram", "agent", "rule")


class SalesPipeline(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Embudo comercial de una empresa (puede tener varios embudos ordenables y archivables)."""

    __tablename__ = "sales_pipelines"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(
            "uq_sales_pipelines_tenant_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
        ),
        Index("ix_sales_pipelines_tenant_pos", "tenant_id", "is_archived", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, server_default="0")
    is_archived: Mapped[bool] = mapped_column(server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class SalesStage(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Etapa dentro de un embudo comercial."""

    __tablename__ = "sales_stages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="CASCADE",
        ),
        Index(
            "uq_sales_stages_tenant_pipeline_name",
            "tenant_id",
            "pipeline_id",
            text("lower(name)"),
            unique=True,
        ),
        Index("ix_sales_stages_tenant_pipeline_pos", "tenant_id", "pipeline_id", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        CheckConstraint(
            "color IN ('slate', 'blue', 'indigo', 'teal', 'amber', 'emerald', 'rose')",
            name="color",
        ),
        CheckConstraint(
            "default_probability IS NULL OR "
            "(default_probability >= 0 AND default_probability <= 100)",
            name="default_probability",
        ),
    )

    pipeline_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, server_default="0")
    color: Mapped[str] = mapped_column(Text, server_default="slate")
    default_probability: Mapped[int | None] = mapped_column(Integer)


class SalesOpportunity(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Oportunidad comercial vinculada a un contacto (y opcionalmente a una conversación/catálogo).

    Nota: marcar status = 'won' registra un cierre comercial estimado y NUNCA confirma un pago.
    """

    __tablename__ = "sales_opportunities"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "stage_id"],
            ["sales_stages.tenant_id", "sales_stages.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "uq_sales_opportunities_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_sales_opportunities_tenant_pipeline_stage",
            "tenant_id",
            "pipeline_id",
            "stage_id",
            "status",
        ),
        Index("ix_sales_opportunities_tenant_contact", "tenant_id", "contact_id"),
        Index("ix_sales_opportunities_tenant_owner", "tenant_id", "owner_user_id"),
        CheckConstraint("status IN ('open', 'won', 'lost')", name="status"),
        CheckConstraint(
            "origin IN ('manual', 'whatsapp', 'instagram', 'agent', 'rule')", name="origin"
        ),
        CheckConstraint(
            "estimated_value IS NULL OR estimated_value >= 0", name="estimated_value_non_negative"
        ),
        CheckConstraint(
            "probability IS NULL OR (probability >= 0 AND probability <= 100)", name="probability"
        ),
    )

    pipeline_id: Mapped[uuid.UUID]
    stage_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    catalog_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("catalog_items.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text)
    interest_item: Mapped[str | None] = mapped_column(Text)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="USD")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    origin: Mapped[str] = mapped_column(Text, server_default="manual")
    probability: Mapped[int | None] = mapped_column(Integer)
    expected_close_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, server_default="open")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class SalesOpportunityEvent(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Historial trazable de cada creación, cambio de etapa, reasignación o cierre."""

    __tablename__ = "sales_opportunity_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_sales_opportunity_events_tenant_opp",
            "tenant_id",
            "opportunity_id",
            "created_at",
        ),
        CheckConstraint(
            "event_type IN ("
            "'created', 'stage_changed', 'status_changed', 'owner_changed', 'updated'"
            ")",
            name="event_type",
        ),
        CheckConstraint("source IN ('panel', 'agent', 'rule', 'system')", name="source"),
    )

    opportunity_id: Mapped[uuid.UUID]
    event_type: Mapped[str] = mapped_column(Text)
    from_stage_id: Mapped[uuid.UUID | None]
    to_stage_id: Mapped[uuid.UUID | None]
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, server_default="panel")
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
