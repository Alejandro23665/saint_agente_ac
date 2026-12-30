"""Módulo Comentarios de Instagram: comentarios, respuestas e historial con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

TABLES = (
    "instagram_comments",
    "instagram_comment_replies",
    "instagram_comment_events",
)


def _tenant() -> sa.Column:
    return sa.Column(
        "tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )


def _identity() -> tuple:
    return (
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
    )


def _timestamps() -> tuple:
    return tuple(
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    )


def upgrade() -> None:
    op.create_table(
        "instagram_comments",
        *_identity(),
        _tenant(),
        sa.Column(
            "channel_instance_id",
            sa.Uuid(),
            sa.ForeignKey("channel_instances.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("external_comment_id", sa.Text(), nullable=False),
        sa.Column("parent_comment_id", sa.Text()),
        sa.Column("media_id", sa.Text()),
        sa.Column("media_product_type", sa.Text()),
        sa.Column("media_caption", sa.Text()),
        sa.Column("media_permalink", sa.Text()),
        sa.Column("author_ig_id", sa.Text()),
        sa.Column("author_username", sa.Text()),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("commented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("needs_attention", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("assigned_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("public_reply_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("private_reply_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ai_draft_text", sa.Text()),
        sa.Column("ai_draft_generated_at", sa.DateTime(timezone=True)),
        sa.Column("ai_draft_model", sa.Text()),
        sa.Column("ai_draft_sources", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("last_error", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "channel_instance_id", "external_comment_id"),
        sa.CheckConstraint(
            "status IN ('pending', 'in_review', 'replied', 'ignored')",
            name="status",
        ),
        sa.CheckConstraint("public_reply_count >= 0", name="public_reply_count_non_negative"),
    )
    op.create_index(
        "ix_ig_comments_tenant_status_date",
        "instagram_comments",
        ["tenant_id", "status", "commented_at"],
    )
    op.create_index(
        "ix_ig_comments_tenant_instance",
        "instagram_comments",
        ["tenant_id", "channel_instance_id"],
    )
    op.create_index(
        "ix_ig_comments_tenant_assigned",
        "instagram_comments",
        ["tenant_id", "assigned_user_id"],
    )

    op.create_table(
        "instagram_comment_replies",
        *_identity(),
        _tenant(),
        sa.Column("comment_id", sa.Uuid(), nullable=False),
        sa.Column("reply_type", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="sending"),
        sa.Column("external_reply_id", sa.Text()),
        sa.Column("error_code", sa.Text()),
        sa.Column("error_message", sa.Text()),
        sa.Column("sent_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "idempotency_key"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "comment_id"],
            ["instagram_comments.tenant_id", "instagram_comments.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("reply_type IN ('public', 'private')", name="reply_type"),
        sa.CheckConstraint("status IN ('sending', 'sent', 'failed')", name="status"),
    )
    op.create_index(
        "ix_ig_comment_replies_tenant_comment",
        "instagram_comment_replies",
        ["tenant_id", "comment_id", "created_at"],
    )

    op.create_table(
        "instagram_comment_events",
        *_identity(),
        _tenant(),
        sa.Column("comment_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "comment_id"],
            ["instagram_comments.tenant_id", "instagram_comments.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "event_type IN ("
            "'received', 'status_changed', 'assigned', 'ai_draft', "
            "'public_reply', 'private_reply', 'error'"
            ")",
            name="event_type",
        ),
    )
    op.create_index(
        "ix_ig_comment_events_tenant_comment",
        "instagram_comment_events",
        ["tenant_id", "comment_id", "created_at"],
    )

    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_current_tenant()) "
            "WITH CHECK (tenant_id = app_current_tenant())"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
