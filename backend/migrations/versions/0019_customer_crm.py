"""Fichas, etiquetas, campos configurables y actividades de clientes."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

TABLES = ("crm_tags", "crm_fields", "crm_activities", "crm_contact_tags")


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
    channel = postgresql.ENUM(name="channel", create_type=False)
    op.alter_column("contacts", "channel", existing_type=channel, nullable=True)
    op.alter_column("contacts", "external_id", existing_type=sa.Text(), nullable=True)
    for name in ("crm_name", "crm_phone", "email", "company", "location", "consent_evidence"):
        op.add_column("contacts", sa.Column(name, sa.Text()))
    op.add_column(
        "contacts",
        sa.Column(
            "owner_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
    )
    op.add_column("contacts", sa.Column("preferred_channel", channel))
    op.add_column("contacts", sa.Column("opted_in_at", sa.DateTime(timezone=True)))
    op.add_column(
        "contacts",
        sa.Column(
            "sales_status",
            sa.Text(),
            server_default="lead",
            nullable=False,
        ),
    )
    op.add_column(
        "contacts",
        sa.Column(
            "ai_context_allowed",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "contacts",
        sa.Column(
            "crm_values",
            postgresql.JSONB(),
            server_default="{}",
            nullable=False,
        ),
    )
    op.create_unique_constraint("uq_contacts_tenant_id_id", "contacts", ["tenant_id", "id"])
    op.create_check_constraint(
        op.f("ck_contacts_channel_identity"),
        "contacts",
        "(channel IS NULL) = (external_id IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_contacts_sales_status"),
        "contacts",
        "sales_status IN ('lead', 'customer', 'inactive')",
    )
    for column in ("crm_phone", "email", "owner_user_id"):
        op.create_index(f"ix_contacts_tenant_id_{column}", "contacts", ["tenant_id", column])

    op.create_table(
        "crm_tags",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "id"),
    )
    op.create_table(
        "crm_fields",
        *_identity(),
        _tenant(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('text', 'number', 'date', 'boolean')", name="kind"),
    )
    for table in ("crm_tags", "crm_fields"):
        op.create_index(
            f"uq_{table}_tenant_name", table, ["tenant_id", sa.text("lower(name)")], unique=True
        )
    op.create_table(
        "crm_activities",
        *_identity(),
        _tenant(),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("due_on", sa.Date()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "(kind = 'note' AND due_on IS NULL AND completed_at IS NULL)"
            " OR (kind = 'task' AND due_on IS NOT NULL)",
            name="kind_and_due",
        ),
    )
    op.create_index(
        "ix_crm_activities_tenant_contact_id", "crm_activities", ["tenant_id", "contact_id", "id"]
    )
    op.create_table(
        "crm_contact_tags",
        _tenant(),
        sa.Column("contact_id", sa.Uuid(), primary_key=True),
        sa.Column("tag_id", sa.Uuid(), primary_key=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "tag_id"], ["crm_tags.tenant_id", "crm_tags.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_crm_contact_tags_tenant_tag", "crm_contact_tags", ["tenant_id", "tag_id"])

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
    # Si hay fichas manuales, PostgreSQL rechaza el cambio sin borrar datos.
    op.alter_column("contacts", "channel", nullable=False)
    op.alter_column("contacts", "external_id", nullable=False)
    for table in reversed(TABLES):
        op.drop_table(table)
    for column in ("crm_phone", "email", "owner_user_id"):
        op.drop_index(f"ix_contacts_tenant_id_{column}", table_name="contacts")
    for name in ("ck_contacts_channel_identity", "ck_contacts_sales_status"):
        op.drop_constraint(op.f(name), "contacts", type_="check")
    op.drop_constraint("uq_contacts_tenant_id_id", "contacts", type_="unique")
    for column in (
        "crm_name",
        "crm_phone",
        "email",
        "company",
        "location",
        "consent_evidence",
        "owner_user_id",
        "preferred_channel",
        "opted_in_at",
        "sales_status",
        "ai_context_allowed",
        "crm_values",
    ):
        op.drop_column("contacts", column)
