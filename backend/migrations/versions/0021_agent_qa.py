"""Control de calidad del agente: casos de prueba, evaluaciones, feedback y propuestas con RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

TABLES = (
    "qa_test_cases",
    "qa_evaluation_runs",
    "qa_evaluation_results",
    "qa_feedback",
    "qa_improvement_proposals",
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
        "qa_test_cases",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("input_messages", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("expected_behavior", sa.Text()),
        sa.Column("expected_keywords", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("forbidden_keywords", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("allowed_actions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("forbidden_actions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("channel", sa.Text(), nullable=False, server_default="whatsapp"),
        sa.Column("simulation_context", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("channel IN ('whatsapp', 'instagram')", name="channel"),
    )
    op.create_index(
        "uq_qa_test_cases_tenant_name",
        "qa_test_cases",
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
    )

    op.create_table(
        "qa_evaluation_runs",
        *_identity(),
        _tenant(),
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agents.id", ondelete="SET NULL")),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("judge_mode", sa.Text(), nullable=False, server_default="deterministic_only"),
        sa.Column("status", sa.Text(), nullable=False, server_default="completed"),
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("mode IN ('single', 'batch')", name="mode"),
        sa.CheckConstraint(
            "judge_mode IN ('deterministic_only', 'deterministic_and_llm')",
            name="judge_mode",
        ),
        sa.CheckConstraint("status IN ('completed', 'failed')", name="status"),
    )
    op.create_index(
        "ix_qa_evaluation_runs_tenant_version",
        "qa_evaluation_runs",
        ["tenant_id", "agent_version", "created_at"],
    )

    op.create_table(
        "qa_evaluation_results",
        *_identity(),
        _tenant(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_id", sa.Uuid()),
        sa.Column("case_name", sa.Text(), nullable=False),
        sa.Column("agent_reply", sa.Text(), nullable=False),
        sa.Column("handoff_triggered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("handoff_note", sa.Text()),
        sa.Column("sources_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "simulated_rule_actions", postgresql.JSONB(), nullable=False, server_default="[]"
        ),
        sa.Column("deterministic_checks", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("llm_evaluation", postgresql.JSONB()),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["qa_evaluation_runs.tenant_id", "qa_evaluation_runs.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "test_case_id"],
            ["qa_test_cases.tenant_id", "qa_test_cases.id"],
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "ix_qa_evaluation_results_tenant_run",
        "qa_evaluation_results",
        ["tenant_id", "run_id"],
    )

    op.create_table(
        "qa_feedback",
        *_identity(),
        _tenant(),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL")
        ),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="SET NULL")),
        sa.Column("evaluation_result_id", sa.Uuid()),
        sa.Column("agent_version", sa.Integer()),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column("issue_category", sa.Text()),
        sa.Column("comment", sa.Text()),
        sa.Column("missing_knowledge_topic", sa.Text()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "evaluation_result_id"],
            ["qa_evaluation_results.tenant_id", "qa_evaluation_results.id"],
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("rating IN ('good', 'needs_work', 'bad')", name="rating"),
    )
    op.create_index("ix_qa_feedback_tenant_created", "qa_feedback", ["tenant_id", "created_at"])

    op.create_table(
        "qa_improvement_proposals",
        *_identity(),
        _tenant(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("proposed_content", sa.Text(), nullable=False),
        sa.Column("source_run_id", sa.Uuid()),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("applied_agent_version", sa.Integer()),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_run_id"],
            ["qa_evaluation_runs.tenant_id", "qa_evaluation_runs.id"],
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("kind IN ('instructions', 'rules', 'knowledge_gap')", name="kind"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
    )
    op.create_index(
        "ix_qa_proposals_tenant_status",
        "qa_improvement_proposals",
        ["tenant_id", "status", "created_at"],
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
