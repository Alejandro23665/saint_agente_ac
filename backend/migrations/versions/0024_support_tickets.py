"""Fase 3: casos de soporte, historial y referencias a mensajes con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.config import get_settings

revision = "0024_support_tickets"
down_revision = "0023"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _tenant():
    return sa.Column(
        "tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )


def _user(name):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"))


def _created():
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade():
    active = "status IN ('new', 'in_progress', 'waiting_customer', 'waiting_team')"
    op.create_table(
        "support_tickets",
        _id(),
        _tenant(),
        _created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL")
        ),
        sa.Column(
            "opportunity_id",
            sa.Uuid(),
            sa.ForeignKey("sales_opportunities.id", ondelete="SET NULL"),
        ),
        _user("owner_user_id"),
        _user("created_by"),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False, server_default="general"),
        sa.Column("priority", sa.Text(), nullable=False, server_default="normal"),
        sa.Column("status", sa.Text(), nullable=False, server_default="new"),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "request_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"{active} OR status IN ('resolved', 'closed')", name="status"),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority"),
        sa.CheckConstraint(
            "category IN ('general', 'technical', 'billing', 'complaint', 'account', 'other')",
            name="category",
        ),
    )
    op.create_index(
        "uq_support_active_contact",
        "support_tickets",
        ["tenant_id", "contact_id"],
        unique=True,
        postgresql_where=sa.text(active),
    )
    op.create_index(
        "ix_support_tenant_status_updated", "support_tickets", ["tenant_id", "status", "updated_at"]
    )
    op.create_index("ix_support_tenant_owner", "support_tickets", ["tenant_id", "owner_user_id"])
    op.create_table(
        "support_events",
        _id(),
        _tenant(),
        _created(),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        _user("actor_user_id"),
        sa.Column("request_id", sa.Uuid()),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="SET NULL")),
        sa.Column("details", JSONB(), nullable=False, server_default="{}"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "ticket_id"],
            ["support_tickets.tenant_id", "support_tickets.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("tenant_id", "ticket_id", "request_id"),
        sa.CheckConstraint(
            "kind IN ('created', 'updated', 'note', 'reply', 'attachment', 'escalated', "
            "'ai_suggestion')",
            name="kind",
        ),
    )
    op.create_index(
        "ix_support_events_tenant_ticket_created",
        "support_events",
        ["tenant_id", "ticket_id", "created_at"],
    )
    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    for table in ("support_tickets", "support_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_current_tenant()) "
            "WITH CHECK (tenant_id = app_current_tenant())"
        )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON support_tickets TO {role}")
    op.execute(f"GRANT SELECT, INSERT ON support_events TO {role}")
    # El rol de aplicación no modifica ni borra el historial, incluso si hay grants por defecto.
    op.execute(f"REVOKE UPDATE, DELETE ON support_events FROM {role}")
    op.execute(f"REVOKE DELETE ON support_tickets FROM {role}")


def downgrade():
    op.drop_table("support_events")
    op.drop_table("support_tickets")
