"""Modelos del Módulo 06 de Fase 2: cotizaciones versionadas y pedidos operativos con RLS."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey

QUOTE_STATUSES = ("draft", "sent", "accepted", "rejected", "expired", "cancelled")
ORDER_STATUSES = ("pending", "confirmed", "in_progress", "ready", "delivered", "cancelled")


class Quote(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Cotización comercial versionada vinculada a cliente, oportunidad y/o conversación.

    Restricción: una cotización NO es una factura fiscal.
    """

    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "quote_number"),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="SET NULL",
        ),
        Index(
            "uq_quotes_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_quotes_tenant_status", "tenant_id", "status", "created_at"),
        Index("ix_quotes_tenant_contact", "tenant_id", "contact_id"),
        Index("ix_quotes_tenant_opp", "tenant_id", "opportunity_id"),
        CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'rejected', 'expired', 'cancelled')",
            name="status",
        ),
        CheckConstraint("source IN ('panel', 'agent')", name="source"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("subtotal >= 0", name="subtotal_non_negative"),
        CheckConstraint("discount_amount >= 0", name="discount_non_negative"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="tax_rate_range"),
        CheckConstraint("tax_amount >= 0", name="tax_amount_non_negative"),
        CheckConstraint("total >= 0", name="total_non_negative"),
    )

    quote_number: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID]
    opportunity_id: Mapped[uuid.UUID | None]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    valid_until: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    requires_human_approval: Mapped[bool] = mapped_column(server_default="true")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text, server_default="panel")
    idempotency_key: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class QuoteItem(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Línea de producto o servicio dentro de una cotización."""

    __tablename__ = "quote_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            ondelete="CASCADE",
        ),
        Index("ix_quote_items_tenant_quote", "tenant_id", "quote_id", "position"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("discount_amount >= 0", name="discount_non_negative"),
        CheckConstraint("line_total >= 0", name="line_total_non_negative"),
    )

    quote_id: Mapped[uuid.UUID]
    catalog_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("catalog_items.id", ondelete="SET NULL")
    )
    position: Mapped[int] = mapped_column(Integer, server_default="0")
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class QuoteVersion(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Instantánea inmutable de cada versión guardada de una cotización."""

    __tablename__ = "quote_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "quote_id", "version"),
        ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            ondelete="CASCADE",
        ),
        Index("ix_quote_versions_tenant_quote", "tenant_id", "quote_id", "version"),
    )

    quote_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class SalesOrder(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Pedido operativo derivado de una cotización aceptada.

    Restricción: crear o avanzar un pedido NO afirma que exista un pago confirmado.
    """

    __tablename__ = "sales_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "order_number"),
        ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="SET NULL",
        ),
        Index(
            "uq_sales_orders_tenant_quote",
            "tenant_id",
            "quote_id",
            unique=True,
            postgresql_where=text("quote_id IS NOT NULL"),
        ),
        Index("ix_sales_orders_tenant_status", "tenant_id", "status", "created_at"),
        Index("ix_sales_orders_tenant_contact", "tenant_id", "contact_id"),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'in_progress', 'ready', 'delivered', 'cancelled')",
            name="status",
        ),
        CheckConstraint("subtotal >= 0", name="subtotal_non_negative"),
        CheckConstraint("discount_amount >= 0", name="discount_non_negative"),
        CheckConstraint("tax_amount >= 0", name="tax_amount_non_negative"),
        CheckConstraint("total >= 0", name="total_non_negative"),
    )

    order_number: Mapped[str] = mapped_column(Text)
    quote_id: Mapped[uuid.UUID | None]
    contact_id: Mapped[uuid.UUID]
    opportunity_id: Mapped[uuid.UUID | None]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    items_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    operational_notes: Mapped[str | None] = mapped_column(Text)
    payment_confirmed: Mapped[bool] = mapped_column(server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
