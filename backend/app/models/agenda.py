"""Disponibilidad y citas de una empresa. Una sola capacidad simultánea en la v1."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, TenantOwned, Timestamps, UUIDPrimaryKey

ACTIVE_STATUSES = ("requested", "confirmed")


class AgendaSettings(TenantOwned, Timestamps, Base):
    __tablename__ = "agenda_settings"
    __table_args__ = (
        CheckConstraint("min_notice_minutes BETWEEN 0 AND 10080", name="notice"),
        CheckConstraint("max_days BETWEEN 1 AND 365", name="window"),
    )

    # PK también es el FK al negocio; la fila es el cerrojo transaccional de la agenda.
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(server_default="false")
    ai_booking: Mapped[bool] = mapped_column(server_default="false")
    ai_auto_confirm: Mapped[bool] = mapped_column(server_default="false")
    days: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    exceptions: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    min_notice_minutes: Mapped[int] = mapped_column(server_default="60")
    max_days: Mapped[int] = mapped_column(server_default="30")


class AgendaService(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "agenda_services"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("duration_minutes BETWEEN 5 AND 480", name="duration"),
        CheckConstraint("buffer_minutes BETWEEN 0 AND 180", name="buffer"),
        CheckConstraint("archived_at IS NULL OR NOT is_active", name="archived"),
        Index("ix_agenda_services_tenant_active", "tenant_id", "is_active"),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default="")
    duration_minutes: Mapped[int]
    buffer_minutes: Mapped[int] = mapped_column(server_default="0")
    is_active: Mapped[bool] = mapped_column(server_default="true")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Appointment(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "request_id"),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["agenda_services.tenant_id", "agenda_services.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("starts_at < ends_at AND ends_at <= blocked_until", name="interval"),
        CheckConstraint(
            "status IN ('requested','confirmed','completed','cancelled','no_show')", name="status"
        ),
        CheckConstraint("source IN ('panel','ai')", name="source"),
        Index("ix_appointments_tenant_starts", "tenant_id", "starts_at"),
        Index("ix_appointments_tenant_contact", "tenant_id", "contact_id"),
    )

    contact_id: Mapped[uuid.UUID]
    service_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    request_id: Mapped[uuid.UUID]
    service_name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    blocked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="confirmed")
    source: Mapped[str] = mapped_column(Text)


class AppointmentEvent(UUIDPrimaryKey, TenantOwned, CreatedAt, Base):
    __tablename__ = "appointment_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "appointment_id"],
            ["appointments.tenant_id", "appointments.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("kind IN ('created','rescheduled','status_changed')", name="kind"),
        Index(
            "ix_appointment_events_tenant_appointment", "tenant_id", "appointment_id", "created_at"
        ),
    )

    appointment_id: Mapped[uuid.UUID]
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
