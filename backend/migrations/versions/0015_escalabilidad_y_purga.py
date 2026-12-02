"""Índices pg_trgm para búsqueda en mensajes y función de purga periódica de tablas operativas.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-02 01:00:00+00:00
"""

import re
from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURGE_FN = "purge_old_operational_records(integer, integer, integer)"


def app_role() -> str:
    role = get_settings().app_db_user
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError(f"APP_DB_USER no es un identificador válido: {role!r}")
    return role


def upgrade() -> None:
    role = app_role()

    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_messages_text_trgm "
        "ON messages USING gin (text gin_trgm_ops) WHERE text IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_messages_transcript_trgm "
        "ON messages USING gin (transcript gin_trgm_ops) WHERE transcript IS NOT NULL"
    )

    op.execute(
        """
CREATE OR REPLACE FUNCTION purge_old_operational_records(
    p_webhook_days integer DEFAULT 30,
    p_token_days integer DEFAULT 30,
    p_llm_days integer DEFAULT 90
)
RETURNS TABLE (
    webhook_events_deleted bigint,
    refresh_tokens_deleted bigint,
    llm_runs_deleted bigint
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $$
DECLARE
    v_webhooks bigint := 0;
    v_tokens bigint := 0;
    v_llm bigint := 0;
BEGIN
    DELETE FROM webhook_events
    WHERE status IN ('processed', 'ignored')
      AND received_at < now() - make_interval(days => GREATEST(p_webhook_days, 1));
    GET DIAGNOSTICS v_webhooks = ROW_COUNT;

    DELETE FROM refresh_tokens
    WHERE (revoked_at IS NOT NULL OR expires_at < now())
      AND created_at < now() - make_interval(days => GREATEST(p_token_days, 1));
    GET DIAGNOSTICS v_tokens = ROW_COUNT;

    DELETE FROM llm_runs
    WHERE created_at < now() - make_interval(days => GREATEST(p_llm_days, 7));
    GET DIAGNOSTICS v_llm = ROW_COUNT;

    RETURN QUERY SELECT v_webhooks, v_tokens, v_llm;
END;
$$;
"""
    )
    op.execute(f"REVOKE ALL ON FUNCTION {PURGE_FN} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {PURGE_FN} TO {role}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {PURGE_FN}")
    op.execute("DROP INDEX IF EXISTS ix_messages_transcript_trgm")
    op.execute("DROP INDEX IF EXISTS ix_messages_text_trgm")
