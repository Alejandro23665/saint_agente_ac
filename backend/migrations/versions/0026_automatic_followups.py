"""Fase 2 Módulo 02: reglas y cola persistente de seguimiento automático con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0026"
down_revision = "0025_agenda"
branch_labels = None
depends_on = None

TABLES = ("followup_rules", "followup_jobs")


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
        "followup_rules",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("trigger_type", sa.Text(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid()),
        sa.Column("stage_id", sa.Uuid()),
        sa.Column("channels", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("delay_minutes", sa.Integer(), nullable=False, server_default="1440"),
        sa.Column("respect_business_hours", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("schedule_window_start", sa.Text()),
        sa.Column("schedule_window_end", sa.Text()),
        sa.Column("message_template", sa.Text(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("max_per_target", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("cooldown_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "stage_id"],
            ["sales_stages.tenant_id", "sales_stages.id"],
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "trigger_type IN ('conversation_no_reply', 'opportunity_inactive')",
            name="trigger_type",
        ),
        sa.CheckConstraint(
            "delay_minutes >= 15 AND delay_minutes <= 43200",
            name="delay_minutes_range",
        ),
        sa.CheckConstraint(
            "max_per_target >= 1 AND max_per_target <= 3",
            name="max_per_target_range",
        ),
        sa.CheckConstraint(
            "cooldown_hours >= 1 AND cooldown_hours <= 720",
            name="cooldown_hours_range",
        ),
        sa.CheckConstraint(
            "max_attempts >= 1 AND max_attempts <= 5",
            name="max_attempts_range",
        ),
    )
    op.create_index(
        "uq_followup_rules_tenant_name",
        "followup_rules",
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_followup_rules_tenant_active_trigger",
        "followup_rules",
        ["tenant_id", "is_active", "trigger_type"],
    )

    op.create_table(
        "followup_jobs",
        *_identity(),
        _tenant(),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
        ),
        sa.Column("opportunity_id", sa.Uuid()),
        sa.Column(
            "outbound_message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
        ),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("trigger_type", sa.Text(), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="scheduled"),
        sa.Column("rendered_body", sa.Text(), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("last_error", sa.Text()),
        sa.Column("cancel_reason", sa.Text()),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "idempotency_key"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["followup_rules.tenant_id", "followup_rules.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("channel IN ('whatsapp', 'instagram')", name="channel"),
        sa.CheckConstraint(
            "trigger_type IN ('conversation_no_reply', 'opportunity_inactive')",
            name="trigger_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending_review', 'scheduled', 'sending', 'sent', 'cancelled', 'failed')",
            name="status",
        ),
        sa.CheckConstraint("step_number >= 1 AND step_number <= 3", name="step_number_range"),
        sa.CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        sa.CheckConstraint("max_attempts >= 1 AND max_attempts <= 5", name="max_attempts_range"),
    )
    op.create_index(
        "ix_followup_jobs_due",
        "followup_jobs",
        ["scheduled_for"],
        postgresql_where=sa.text("status = 'scheduled'"),
    )
    op.create_index(
        "ix_followup_jobs_tenant_status_sched",
        "followup_jobs",
        ["tenant_id", "status", "scheduled_for"],
    )
    op.create_index(
        "ix_followup_jobs_tenant_contact",
        "followup_jobs",
        ["tenant_id", "contact_id", "created_at"],
    )
    op.create_index(
        "ix_followup_jobs_tenant_conv",
        "followup_jobs",
        ["tenant_id", "conversation_id"],
    )
    op.create_index(
        "ix_followup_jobs_tenant_opp",
        "followup_jobs",
        ["tenant_id", "opportunity_id"],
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
        CREATE FUNCTION active_followup_tenants(max_rows integer DEFAULT 100)
        RETURNS TABLE(tenant_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT DISTINCT fr.tenant_id
            FROM followup_rules fr
            JOIN tenants t ON t.id = fr.tenant_id
            WHERE fr.is_active
              AND t.is_active
              AND t.deleted_at IS NULL
            LIMIT max_rows;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION active_followup_tenants(integer) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION active_followup_tenants(integer) TO {role}")

    op.execute(
        """
        CREATE FUNCTION due_followup_jobs(max_rows integer DEFAULT 50)
        RETURNS TABLE(job_id uuid, tenant_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT fj.id, fj.tenant_id
            FROM followup_jobs fj
            JOIN tenants t ON t.id = fj.tenant_id
            WHERE fj.status = 'scheduled'
              AND fj.scheduled_for <= now()
              AND t.is_active
              AND t.deleted_at IS NULL
            ORDER BY fj.scheduled_for ASC
            LIMIT max_rows;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION due_followup_jobs(integer) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION due_followup_jobs(integer) TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS due_followup_jobs(integer)")
    op.execute("DROP FUNCTION IF EXISTS active_followup_tenants(integer)")
    for table in reversed(TABLES):
        op.drop_table(table)
