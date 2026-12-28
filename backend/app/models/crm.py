"""Etiquetas, campos y actividades del CRM, vinculados a los contactos existentes."""

import uuid
from datetime import date, datetime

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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey


class CRMTag(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "crm_tags"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index("uq_crm_tags_tenant_name", "tenant_id", text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(Text)


class CRMContactTag(TenantOwned, Base):
    __tablename__ = "crm_contact_tags"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "tag_id"], ["crm_tags.tenant_id", "crm_tags.id"], ondelete="CASCADE"
        ),
        Index("ix_crm_contact_tags_tenant_tag", "tenant_id", "tag_id"),
    )

    contact_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


class CRMField(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "crm_fields"
    __table_args__ = (
        Index("uq_crm_fields_tenant_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint("kind IN ('text', 'number', 'date', 'boolean')", name="kind"),
    )

    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default="true")


class CRMActivity(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    __tablename__ = "crm_activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="CASCADE"
        ),
        CheckConstraint(
            "(kind = 'note' AND due_on IS NULL AND completed_at IS NULL)"
            " OR (kind = 'task' AND due_on IS NOT NULL)",
            name="kind_and_due",
        ),
        Index("ix_crm_activities_tenant_contact_id", "tenant_id", "contact_id", "id"),
    )

    contact_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    due_on: Mapped[date | None]
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
