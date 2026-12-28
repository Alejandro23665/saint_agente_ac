"""Fase 2 Módulo 01: embudos de ventas, etapas, oportunidades e historial con RLS."""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

TABLES = (
    "sales_pipelines",
    "sales_stages",
    "sales_opportunities",
    "sales_opportunity_events",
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
        "sales_pipelines",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("position >= 0", name="position_non_negative"),
    )
    op.create_index(
        "uq_sales_pipelines_tenant_name",
        "sales_pipelines",
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_sales_pipelines_tenant_pos",
        "sales_pipelines",
        ["tenant_id", "is_archived", "position"],
    )

    op.create_table(
        "sales_stages",
        *_identity(),
        _tenant(),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("color", sa.Text(), nullable=False, server_default="slate"),
        sa.Column("default_probability", sa.Integer()),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position >= 0", name="position_non_negative"),
        sa.CheckConstraint(
            "color IN ('slate', 'blue', 'indigo', 'teal', 'amber', 'emerald', 'rose')",
            name="color",
        ),
        sa.CheckConstraint(
            "default_probability IS NULL OR "
            "(default_probability >= 0 AND default_probability <= 100)",
            name="default_probability",
        ),
    )
    op.create_index(
        "uq_sales_stages_tenant_pipeline_name",
        "sales_stages",
        ["tenant_id", "pipeline_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_sales_stages_tenant_pipeline_pos",
        "sales_stages",
        ["tenant_id", "pipeline_id", "position"],
    )

    op.create_table(
        "sales_opportunities",
        *_identity(),
        _tenant(),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("stage_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL")
        ),
        sa.Column(
            "catalog_item_id", sa.Uuid(), sa.ForeignKey("catalog_items.id", ondelete="SET NULL")
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("interest_item", sa.Text()),
        sa.Column("estimated_value", sa.Numeric(12, 2)),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("owner_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("origin", sa.Text(), nullable=False, server_default="manual"),
        sa.Column("probability", sa.Integer()),
        sa.Column("expected_close_date", sa.Date()),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("close_reason", sa.Text()),
        sa.Column("idempotency_key", sa.Text()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["sales_pipelines.tenant_id", "sales_pipelines.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "stage_id"],
            ["sales_stages.tenant_id", "sales_stages.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("status IN ('open', 'won', 'lost')", name="status"),
        sa.CheckConstraint(
            "origin IN ('manual', 'whatsapp', 'instagram', 'agent', 'rule')", name="origin"
        ),
        sa.CheckConstraint(
            "estimated_value IS NULL OR estimated_value >= 0", name="estimated_value_non_negative"
        ),
        sa.CheckConstraint(
            "probability IS NULL OR (probability >= 0 AND probability <= 100)", name="probability"
        ),
    )
    op.create_index(
        "uq_sales_opportunities_idempotency",
        "sales_opportunities",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_sales_opportunities_tenant_pipeline_stage",
        "sales_opportunities",
        ["tenant_id", "pipeline_id", "stage_id", "status"],
    )
    op.create_index(
        "ix_sales_opportunities_tenant_contact",
        "sales_opportunities",
        ["tenant_id", "contact_id"],
    )
    op.create_index(
        "ix_sales_opportunities_tenant_owner",
        "sales_opportunities",
        ["tenant_id", "owner_user_id"],
    )

    op.create_table(
        "sales_opportunity_events",
        *_identity(),
        _tenant(),
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("from_stage_id", sa.Uuid()),
        sa.Column("to_stage_id", sa.Uuid()),
        sa.Column("from_status", sa.Text()),
        sa.Column("to_status", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("source", sa.Text(), nullable=False, server_default="panel"),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "opportunity_id"],
            ["sales_opportunities.tenant_id", "sales_opportunities.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "event_type IN ("
            "'created', 'stage_changed', 'status_changed', 'owner_changed', 'updated'"
            ")",
            name="event_type",
        ),
        sa.CheckConstraint("source IN ('panel', 'agent', 'rule', 'system')", name="source"),
    )
    op.create_index(
        "ix_sales_opportunity_events_tenant_opp",
        "sales_opportunity_events",
        ["tenant_id", "opportunity_id", "created_at"],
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
