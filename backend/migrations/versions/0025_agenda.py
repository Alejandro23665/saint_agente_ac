"""Agenda y citas: reservas serializadas, datos separados por negocio."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.config import get_settings

revision = "0025_agenda"
down_revision = "0024_support_tickets"
branch_labels = None
depends_on = None


def uid():
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def tenant(primary_key=False):
    return sa.Column(
        "tenant_id",
        sa.Uuid(),
        sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
        primary_key=primary_key,
        nullable=False,
    )


def timestamps(updated=True):
    cols = [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        )
    ]
    if updated:
        cols.append(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
        )
    return cols


def upgrade():
    op.create_table(
        "agenda_settings",
        tenant(True),
        *timestamps(),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ai_booking", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ai_auto_confirm", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("days", JSONB(), nullable=False, server_default="{}"),
        sa.Column("exceptions", JSONB(), nullable=False, server_default="{}"),
        sa.Column("min_notice_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("max_days", sa.Integer(), nullable=False, server_default="30"),
        sa.CheckConstraint("min_notice_minutes BETWEEN 0 AND 10080", name="notice"),
        sa.CheckConstraint("max_days BETWEEN 1 AND 365", name="window"),
    )
    op.create_table(
        "agenda_services",
        uid(),
        tenant(),
        *timestamps(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("buffer_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("duration_minutes BETWEEN 5 AND 480", name="duration"),
        sa.CheckConstraint("buffer_minutes BETWEEN 0 AND 180", name="buffer"),
        sa.CheckConstraint("archived_at IS NULL OR NOT is_active", name="archived"),
    )
    op.create_index(
        "ix_agenda_services_tenant_active", "agenda_services", ["tenant_id", "is_active"]
    )
    op.create_table(
        "appointments",
        uid(),
        tenant(),
        *timestamps(),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL")
        ),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("service_name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="confirmed"),
        sa.Column("source", sa.Text(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "request_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["agenda_services.tenant_id", "agenda_services.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("starts_at < ends_at AND ends_at <= blocked_until", name="interval"),
        sa.CheckConstraint(
            "status IN ('requested','confirmed','completed','cancelled','no_show')", name="status"
        ),
        sa.CheckConstraint("source IN ('panel','ai')", name="source"),
    )
    op.create_index("ix_appointments_tenant_starts", "appointments", ["tenant_id", "starts_at"])
    op.create_index("ix_appointments_tenant_contact", "appointments", ["tenant_id", "contact_id"])
    op.create_table(
        "appointment_events",
        uid(),
        tenant(),
        *timestamps(False),
        sa.Column("appointment_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("details", JSONB(), nullable=False, server_default="{}"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "appointment_id"],
            ["appointments.tenant_id", "appointments.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("kind IN ('created','rescheduled','status_changed')", name="kind"),
    )
    op.create_index(
        "ix_appointment_events_tenant_appointment",
        "appointment_events",
        ["tenant_id", "appointment_id", "created_at"],
    )
    op.add_column("conversations", sa.Column("agenda_offer", JSONB()))
    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    for table in ("agenda_settings", "agenda_services", "appointments", "appointment_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_current_tenant()) "
            "WITH CHECK (tenant_id = app_current_tenant())"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO {role}")
        op.execute(f"REVOKE DELETE ON {table} FROM {role}")
    op.execute(f"REVOKE UPDATE ON appointment_events FROM {role}")


def downgrade():
    op.drop_column("conversations", "agenda_offer")
    for table in ("appointment_events", "appointments", "agenda_services", "agenda_settings"):
        op.drop_table(table)
