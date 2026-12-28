"""Memoria, clasificación y preferencias de comunicación."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("intent_categories", postgresql.JSONB()))
    op.add_column("conversations", sa.Column("intelligence", postgresql.JSONB()))
    op.add_column("conversations", sa.Column("analysis_due_at", sa.DateTime(timezone=True)))
    op.add_column("conversations", sa.Column(
        "analysis_attempts", sa.Integer(), server_default="0", nullable=False,
    ))
    op.add_column("contacts", sa.Column("opted_out_at", sa.DateTime(timezone=True)))
    op.add_column("contacts", sa.Column("communication_updated_at", sa.DateTime(timezone=True)))
    op.add_column("contacts", sa.Column("communication_message_id", sa.Uuid()))
    op.create_index(
        "ix_conversations_analysis_due_at", "conversations", ["analysis_due_at"],
        postgresql_where=sa.text("analysis_due_at IS NOT NULL"),
    )
    op.create_index(
        "ix_conversations_analysis_backfill", "conversations", ["last_inbound_at"],
        postgresql_where=sa.text(
            "analysis_due_at IS NULL AND intelligence IS NULL AND last_inbound_at IS NOT NULL"
        ),
    )
    op.execute("""
        CREATE FUNCTION pending_conversation_analysis()
        RETURNS TABLE (id uuid, tenant_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
            (SELECT c.id, c.tenant_id
             FROM public.conversations c
             WHERE c.analysis_due_at <= now()
             ORDER BY c.analysis_due_at, c.id LIMIT 100)
            UNION ALL
            (SELECT c.id, c.tenant_id
             FROM public.conversations c
             JOIN public.tenants t ON t.id = c.tenant_id
             JOIN public.contacts p ON p.id = c.contact_id
             WHERE c.analysis_due_at IS NULL AND c.intelligence IS NULL
               AND c.last_inbound_at IS NOT NULL AND t.is_active AND t.deleted_at IS NULL
               AND NOT p.blocked AND NOT p.is_group
             ORDER BY c.last_inbound_at DESC LIMIT 20)
        $$
    """)
    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    op.execute("REVOKE ALL ON FUNCTION pending_conversation_analysis() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION pending_conversation_analysis() TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION pending_conversation_analysis()")
    op.drop_index("ix_conversations_analysis_due_at", table_name="conversations")
    op.drop_index("ix_conversations_analysis_backfill", table_name="conversations")
    op.drop_column("contacts", "communication_updated_at")
    op.drop_column("contacts", "communication_message_id")
    op.drop_column("contacts", "opted_out_at")
    op.drop_column("conversations", "analysis_due_at")
    op.drop_column("conversations", "analysis_attempts")
    op.drop_column("conversations", "intelligence")
    op.drop_column("tenants", "intent_categories")
