"""Tabla registration_links: enlaces de un solo uso para crear un negocio nuevo.

Nosotros (la plataforma) generamos un enlace por cliente y se lo damos. La persona lo abre,
crea su cuenta y su negocio, y el enlace queda usado. Como las invitaciones, la base guarda
solo la huella (SHA-256) del enlace, no el enlace.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UUIDPrimaryKey
from app.models.enums import SubscriptionStatus, pg_enum


class RegistrationLink(UUIDPrimaryKey, CreatedAt, Base):
    """Enlace para registrar un negocio nuevo. No lleva tenant_id: el negocio no existe aún."""

    __tablename__ = "registration_links"
    __table_args__ = (
        # Los enlaces abiertos (sin usar) se buscan por vencimiento.
        Index(
            "ix_registration_links_open",
            "expires_at",
            postgresql_where=text("used_at IS NULL"),
        ),
    )

    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    plan: Mapped[str | None] = mapped_column(Text)
    initial_status: Mapped[SubscriptionStatus] = mapped_column(
        pg_enum(SubscriptionStatus, "subscription_status"),
        server_default=SubscriptionStatus.ACTIVE.value,
    )
    trial_days: Mapped[int | None] = mapped_column(Integer)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    used_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL")
    )
