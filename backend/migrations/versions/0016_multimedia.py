"""Procesamiento y conservación de adjuntos de conversaciones."""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE transcription_status ADD VALUE IF NOT EXISTS 'processing'")
    op.add_column("messages", sa.Column("media_event_id", sa.Uuid()))
    op.add_column("messages", sa.Column("media_due_at", sa.DateTime(timezone=True)))
    op.add_column("messages", sa.Column("media_attempts", sa.Integer(), server_default="0",
                                       nullable=False))
    op.add_column("messages", sa.Column("audio_data", sa.LargeBinary()))
    op.add_column("messages", sa.Column("audio_mime", sa.Text()))
    op.add_column("messages", sa.Column("audio_expires_at", sa.DateTime(timezone=True)))
    op.add_column(
        "llm_runs", sa.Column("purpose", sa.Text(), server_default="reply", nullable=False)
    )

    for name, column, condition in (
        ("due", "media_due_at", "media_event_id IS NOT NULL"),
        ("event_id", "media_event_id", "media_event_id IS NOT NULL"),
        ("expiry", "audio_expires_at", "audio_expires_at IS NOT NULL"),
    ):
        op.create_index(f"ix_messages_media_{name}", "messages", [column],
                        postgresql_where=sa.text(condition))

    op.execute("""
        CREATE FUNCTION pending_message_media()
        RETURNS TABLE (id uuid, tenant_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
            SELECT m.id, m.tenant_id FROM public.messages m
            WHERE m.media_event_id IS NOT NULL AND m.media_due_at <= now()
            ORDER BY m.media_due_at, m.id LIMIT 100
        $$
    """)
    op.execute("""
        CREATE FUNCTION purge_expired_audio()
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
            UPDATE public.messages SET audio_data = NULL, audio_mime = NULL, audio_expires_at = NULL
            WHERE audio_expires_at <= now()
        $$
    """)
    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    for function in ("pending_message_media()", "purge_expired_audio()"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION purge_expired_audio()")
    op.execute("DROP FUNCTION pending_message_media()")
    op.execute("UPDATE messages SET transcription_status = 'pending' "
               "WHERE transcription_status = 'processing'")
    for name in ("due", "event_id", "expiry"):
        op.drop_index(f"ix_messages_media_{name}", table_name="messages")
    for column in (
        "audio_expires_at", "audio_mime", "audio_data", "media_attempts",
        "media_due_at", "media_event_id",
    ):
        op.drop_column("messages", column)
    op.drop_column("llm_runs", "purpose")
    # PostgreSQL no permite eliminar de forma segura un valor de un enum en uso.
