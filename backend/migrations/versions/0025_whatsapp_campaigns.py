"""Fase 2 Módulo 04: plantillas y campañas de WhatsApp con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

TABLES = (
    "whatsapp_templates",
    "whatsapp_campaigns",
    "whatsapp_campaign_recipients",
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
        "whatsapp_templates",
        *_identity(),
        _tenant(),
        sa.Column(
            "channel_instance_id",
            sa.Uuid(),
            sa.ForeignKey("channel_instances.id", ondelete="SET NULL"),
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False, server_default="es"),
        sa.Column("category", sa.Text(), nullable=False, server_default="marketing"),
        sa.Column("header_text", sa.Text()),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("footer_text", sa.Text()),
        sa.Column("variables", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("meta_template_id", sa.Text()),
        sa.Column("meta_status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("meta_rejection_reason", sa.Text()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint(
            "category IN ('marketing', 'utility', 'authentication')",
            name="category",
        ),
        sa.CheckConstraint(
            "meta_status IN ("
            "'pending', 'approved', 'rejected', 'paused', 'disabled', 'unverified'"
            ")",
            name="meta_status",
        ),
    )
    op.create_index(
        "uq_whatsapp_templates_tenant_name_lang",
        "whatsapp_templates",
        ["tenant_id", sa.text("lower(name)"), sa.text("lower(language)")],
        unique=True,
    )
    op.create_index(
        "ix_whatsapp_templates_tenant_status",
        "whatsapp_templates",
        ["tenant_id", "meta_status"],
    )

    op.create_table(
        "whatsapp_campaigns",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column(
            "channel_instance_id",
            sa.Uuid(),
            sa.ForeignKey("channel_instances.id", ondelete="SET NULL"),
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("audience_filters", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("audience_snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("variable_mapping", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("scheduled_for", sa.DateTime(timezone=True)),
        sa.Column("rate_limit_per_minute", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("contact_cooldown_hours", sa.Integer(), nullable=False, server_default="72"),
        sa.Column("max_recipients", sa.Integer()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("scheduled_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("paused_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("paused_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "template_id"],
            ["whatsapp_templates.tenant_id", "whatsapp_templates.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'scheduled', 'running', 'paused', 'completed', 'cancelled')",
            name="status",
        ),
        sa.CheckConstraint(
            "rate_limit_per_minute >= 1 AND rate_limit_per_minute <= 600",
            name="rate_limit_range",
        ),
        sa.CheckConstraint(
            "contact_cooldown_hours >= 1 AND contact_cooldown_hours <= 720",
            name="cooldown_range",
        ),
        sa.CheckConstraint(
            "max_recipients IS NULL OR max_recipients >= 1",
            name="max_recipients_positive",
        ),
    )
    op.create_index(
        "ix_whatsapp_campaigns_tenant_status",
        "whatsapp_campaigns",
        ["tenant_id", "status", "scheduled_for"],
    )
    op.create_index(
        "ix_whatsapp_campaigns_due",
        "whatsapp_campaigns",
        ["scheduled_for"],
        postgresql_where=sa.text("status IN ('scheduled', 'running')"),
    )

    op.create_table(
        "whatsapp_campaign_recipients",
        *_identity(),
        _tenant(),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("phone_e164", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column(
            "outbound_message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
        ),
        sa.Column("external_message_id", sa.Text()),
        sa.Column("rendered_params", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("replied_at", sa.DateTime(timezone=True)),
        sa.Column("failed_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.Text()),
        sa.Column("error_message", sa.Text()),
        sa.Column("skip_reason", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "idempotency_key"),
        sa.UniqueConstraint("tenant_id", "campaign_id", "contact_id"),
        sa.UniqueConstraint("tenant_id", "campaign_id", "phone_e164"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campaign_id"],
            ["whatsapp_campaigns.tenant_id", "whatsapp_campaigns.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ("
            "'pending', 'accepted', 'delivered', 'read', "
            "'replied', 'failed', 'skipped', 'cancelled'"
            ")",
            name="status",
        ),
        sa.CheckConstraint("attempts >= 0", name="attempts_non_negative"),
    )
    op.create_index(
        "ix_campaign_recipients_tenant_camp_status",
        "whatsapp_campaign_recipients",
        ["tenant_id", "campaign_id", "status"],
    )
    op.create_index(
        "ix_campaign_recipients_tenant_contact",
        "whatsapp_campaign_recipients",
        ["tenant_id", "contact_id", "created_at"],
    )
    op.create_index(
        "ix_campaign_recipients_outbound_msg",
        "whatsapp_campaign_recipients",
        ["outbound_message_id"],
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

    op.execute(
        """
        CREATE FUNCTION due_campaign_batches(max_rows integer DEFAULT 20)
        RETURNS TABLE(campaign_id uuid, tenant_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT wc.id, wc.tenant_id
            FROM whatsapp_campaigns wc
            JOIN tenants t ON t.id = wc.tenant_id
            WHERE wc.status IN ('scheduled', 'running')
              AND (wc.scheduled_for IS NULL OR wc.scheduled_for <= now())
              AND t.is_active
              AND t.deleted_at IS NULL
            ORDER BY COALESCE(wc.scheduled_for, wc.created_at) ASC
            LIMIT max_rows;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION due_campaign_batches(integer) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION due_campaign_batches(integer) TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS due_campaign_batches(integer)")
    for table in reversed(TABLES):
        op.drop_table(table)
