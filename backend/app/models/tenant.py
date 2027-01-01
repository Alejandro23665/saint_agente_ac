"""Tabla tenants: cada negocio cliente de Saint."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CHAR, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDelete, Timestamps, UUIDPrimaryKey
from app.models.enums import BillingMode, SubscriptionStatus, pg_enum


class Tenant(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """Negocio cliente de Saint (inquilino)."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    country_code: Mapped[str] = mapped_column(CHAR(2))  # ISO 3166-1, ej. "VE"
    timezone: Mapped[str] = mapped_column(Text, server_default="America/Caracas")
    intent_categories: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    active_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    billing_mode: Mapped[BillingMode] = mapped_column(
        pg_enum(BillingMode, "billing_mode"), server_default=BillingMode.USAGE.value
    )
    plan: Mapped[str | None] = mapped_column(Text)
    subscription_status: Mapped[SubscriptionStatus] = mapped_column(
        pg_enum(SubscriptionStatus, "subscription_status"),
        server_default=SubscriptionStatus.ACTIVE.value,
    )
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    demo_ai_limit: Mapped[int] = mapped_column(Integer, server_default="150")
    admin_notes: Mapped[str | None] = mapped_column(Text)
    business_hours: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    # Datos que se piden en el asistente de registro (bloque de registro).
    business_type: Mapped[str | None] = mapped_column(Text)  # ej. "Panadería"
    business_phone: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)  # qué ofrece y qué lo hace distinto
    location: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    payment_methods: Mapped[list[Any]] = mapped_column(JSONB, server_default="[]")
    delivery_methods: Mapped[list[Any]] = mapped_column(JSONB, server_default="[]")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    is_active: Mapped[bool] = mapped_column(server_default="true")

    members: Mapped[list["TenantMembership"]] = relationship(  # noqa: F821
        back_populates="tenant", lazy="raise"
    )
    channel_instances: Mapped[list["ChannelInstance"]] = relationship(  # noqa: F821
        back_populates="tenant", lazy="raise"
    )
