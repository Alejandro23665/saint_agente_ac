"""Tabla contacts: clientes finales (o grupos) que escriben al negocio."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey
from app.models.enums import Channel, pg_enum


class Contact(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Cliente final. El mismo teléfono en dos negocios son dos contactos distintos."""

    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "channel", "external_id"),
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("(channel IS NULL) = (external_id IS NULL)", name="channel_identity"),
        CheckConstraint(
            "sales_status IN ('lead', 'customer', 'inactive')", name="sales_status",
        ),
        Index("ix_contacts_tenant_id_phone_e164", "tenant_id", "phone_e164"),
        Index("ix_contacts_tenant_id_crm_phone", "tenant_id", "crm_phone"),
        Index("ix_contacts_tenant_id_email", "tenant_id", "email"),
        Index("ix_contacts_tenant_id_owner_user_id", "tenant_id", "owner_user_id"),
        # Búsqueda por nombre aproximado en el panel ("mari" encuentra "María").
        Index(
            "ix_contacts_display_name_trgm",
            "display_name",
            postgresql_using="gin",
            postgresql_ops={"display_name": "gin_trgm_ops"},
        ),
    )

    channel: Mapped[Channel | None] = mapped_column(pg_enum(Channel, "channel"))
    external_id: Mapped[str | None] = mapped_column(Text)  # remoteJid o id de Instagram
    phone_e164: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    crm_name: Mapped[str | None] = mapped_column(Text)
    crm_phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    sales_status: Mapped[str] = mapped_column(Text, server_default="lead")
    preferred_channel: Mapped[Channel | None] = mapped_column(pg_enum(Channel, "channel"))
    opted_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_evidence: Mapped[str | None] = mapped_column(Text)
    ai_context_allowed: Mapped[bool] = mapped_column(server_default="false")
    crm_values: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    is_group: Mapped[bool] = mapped_column(server_default="false")
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    blocked: Mapped[bool] = mapped_column(server_default="false")
    opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    communication_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    communication_message_id: Mapped[uuid.UUID | None]
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
