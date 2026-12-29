"""Modelos de gestión de comentarios de Instagram con RLS."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey

IG_COMMENT_STATUSES = ("pending", "in_review", "replied", "ignored")
IG_REPLY_TYPES = ("public", "private")
IG_REPLY_STATUSES = ("sending", "sent", "failed")
IG_COMMENT_EVENT_TYPES = (
    "received",
    "status_changed",
    "assigned",
    "ai_draft",
    "public_reply",
    "private_reply",
    "error",
)


class InstagramComment(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Comentario recibido en una publicación de Instagram vinculada a la empresa.

    Nota: el estado 'ignored' es estrictamente interno de Saint (no oculta ni elimina en IG).
    """

    __tablename__ = "instagram_comments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "channel_instance_id", "external_comment_id"),
        Index(
            "ix_ig_comments_tenant_status_date",
            "tenant_id",
            "status",
            "commented_at",
        ),
        Index("ix_ig_comments_tenant_instance", "tenant_id", "channel_instance_id"),
        Index("ix_ig_comments_tenant_assigned", "tenant_id", "assigned_user_id"),
        CheckConstraint(
            "status IN ('pending', 'in_review', 'replied', 'ignored')",
            name="status",
        ),
        CheckConstraint("public_reply_count >= 0", name="public_reply_count_non_negative"),
    )

    channel_instance_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channel_instances.id", ondelete="RESTRICT")
    )
    external_comment_id: Mapped[str] = mapped_column(Text)
    parent_comment_id: Mapped[str | None] = mapped_column(Text)
    media_id: Mapped[str | None] = mapped_column(Text)
    media_product_type: Mapped[str | None] = mapped_column(Text)
    media_caption: Mapped[str | None] = mapped_column(Text)
    media_permalink: Mapped[str | None] = mapped_column(Text)
    author_ig_id: Mapped[str | None] = mapped_column(Text)
    author_username: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    commented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    needs_attention: Mapped[bool] = mapped_column(server_default="true")
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    public_reply_count: Mapped[int] = mapped_column(Integer, server_default="0")
    private_reply_sent: Mapped[bool] = mapped_column(server_default="false")
    ai_draft_text: Mapped[str | None] = mapped_column(Text)
    ai_draft_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_draft_model: Mapped[str | None] = mapped_column(Text)
    ai_draft_sources: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    last_error: Mapped[str | None] = mapped_column(Text)


class InstagramCommentReply(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Respuesta pública o privada enviada desde Saint con prevención de doble envío."""

    __tablename__ = "instagram_comment_replies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "comment_id"],
            ["instagram_comments.tenant_id", "instagram_comments.id"],
            ondelete="CASCADE",
        ),
        Index("ix_ig_comment_replies_tenant_comment", "tenant_id", "comment_id", "created_at"),
        CheckConstraint("reply_type IN ('public', 'private')", name="reply_type"),
        CheckConstraint("status IN ('sending', 'sent', 'failed')", name="status"),
    )

    comment_id: Mapped[uuid.UUID]
    reply_type: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="sending")
    external_reply_id: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    sent_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstagramCommentEvent(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Historial auditable de acciones sobre un comentario de Instagram."""

    __tablename__ = "instagram_comment_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "comment_id"],
            ["instagram_comments.tenant_id", "instagram_comments.id"],
            ondelete="CASCADE",
        ),
        Index("ix_ig_comment_events_tenant_comment", "tenant_id", "comment_id", "created_at"),
        CheckConstraint(
            "event_type IN ("
            "'received', 'status_changed', 'assigned', 'ai_draft', "
            "'public_reply', 'private_reply', 'error'"
            ")",
            name="event_type",
        ),
    )

    comment_id: Mapped[uuid.UUID]
    event_type: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
