"""Motor de reglas y acciones: automation_rules, rule_executions y rule_timers con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

TABLES = ("automation_rules", "rule_executions", "rule_timers")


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
        "automation_rules",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("trigger_type", sa.Text(), nullable=False),
        sa.Column("condition_logic", sa.Text(), nullable=False, server_default="all"),
        sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("actions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("channels", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agents.id", ondelete="SET NULL")),
        sa.Column(
            "max_executions_per_conversation", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column("cooldown_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("inactivity_minutes", sa.Integer()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint(
            "trigger_type IN ("
            "'first_message', 'keyword', 'intent', 'sentiment', 'tag', "
            "'channel', 'business_hours', 'customer_data', 'conversation_status', 'inactivity'"
            ")",
            name="trigger_type",
        ),
        sa.CheckConstraint("condition_logic IN ('all', 'any')", name="condition_logic"),
        sa.CheckConstraint("priority >= 1 AND priority <= 10000", name="priority_range"),
        sa.CheckConstraint(
            "max_executions_per_conversation >= 1 AND max_executions_per_conversation <= 100",
            name="max_executions",
        ),
        sa.CheckConstraint("cooldown_seconds >= 0 AND cooldown_seconds <= 86400", name="cooldown"),
        sa.CheckConstraint(
            "(trigger_type != 'inactivity') OR "
            "(inactivity_minutes IS NOT NULL AND inactivity_minutes >= 1)",
            name="inactivity_minutes",
        ),
    )
    op.create_index(
        "uq_automation_rules_tenant_name",
        "automation_rules",
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_automation_rules_tenant_active_priority",
        "automation_rules",
        ["tenant_id", "is_active", "priority"],
    )

    op.create_table(
        "rule_executions",
        *_identity(),
        _tenant(),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE")
        ),
        sa.Column("contact_id", sa.Uuid()),
        sa.Column("trigger_event", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("is_simulation", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("matched_conditions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("action_results", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("error", sa.Text()),
        sa.Column("executed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("confirmed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["automation_rules.tenant_id", "automation_rules.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("tenant_id", "idempotency_key"),
        sa.CheckConstraint(
            "status IN ("
            "'executed', 'pending_confirmation', 'approved', 'rejected', 'skipped', 'failed'"
            ")",
            name="status",
        ),
    )
    op.create_index(
        "ix_rule_executions_tenant_rule_created",
        "rule_executions",
        ["tenant_id", "rule_id", "created_at"],
    )
    op.create_index(
        "ix_rule_executions_tenant_conv_rule",
        "rule_executions",
        ["tenant_id", "conversation_id", "rule_id"],
    )

    op.create_table(
        "rule_timers",
        *_identity(),
        _tenant(),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="scheduled"),
        sa.Column("cancel_reason", sa.Text()),
        sa.Column("fired_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["automation_rules.tenant_id", "automation_rules.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("status IN ('scheduled', 'fired', 'cancelled')", name="status"),
    )
    op.create_index(
        "uq_rule_timers_scheduled",
        "rule_timers",
        ["tenant_id", "rule_id", "conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'scheduled'"),
    )
    op.create_index(
        "ix_rule_timers_due",
        "rule_timers",
        ["due_at"],
        postgresql_where=sa.text("status = 'scheduled'"),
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
        CREATE FUNCTION due_rule_timers(max_rows integer DEFAULT 50)
        RETURNS TABLE(timer_id uuid, tenant_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT rt.id, rt.tenant_id
            FROM rule_timers rt
            JOIN tenants t ON t.id = rt.tenant_id
            WHERE rt.status = 'scheduled'
              AND rt.due_at <= now()
              AND t.is_active
              AND t.deleted_at IS NULL
            ORDER BY rt.due_at ASC
            LIMIT max_rows;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION due_rule_timers(integer) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION due_rule_timers(integer) TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS due_rule_timers(integer)")
    for table in reversed(TABLES):
        op.drop_table(table)
