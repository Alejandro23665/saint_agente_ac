"""Renovar los tokens de Instagram que están por vencer.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-18 12:00:00+00:00
"""

import re
from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REFRESH_FUNCTION = "instagram_tokens_to_refresh(interval, integer)"

# El token de Instagram Login dura ~60 días; el cron lo renueva antes de que venza. Salta
# RLS (SECURITY DEFINER) pero solo devuelve id y negocio.
REFRESH_SQL = """
CREATE FUNCTION instagram_tokens_to_refresh(p_within interval, p_limit integer)
RETURNS TABLE (id uuid, tenant_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT ci.id, ci.tenant_id
    FROM channel_instances ci
    WHERE ci.channel = 'instagram'
      AND ci.deleted_at IS NULL
      AND ci.status = 'open'
      AND ci.settings->>'connect_method' = 'instagram'
      AND ci.settings->>'token_expires_at' IS NOT NULL
      AND (ci.settings->>'token_expires_at')::timestamptz < now() + p_within
    ORDER BY (ci.settings->>'token_expires_at')::timestamptz
    LIMIT p_limit
$$;
"""


def app_role() -> str:
    """Igual que en 0001: el usuario de la app, validado porque va dentro del SQL."""
    role = get_settings().app_db_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"APP_DB_USER no válido: {role!r}")
    return role


def upgrade() -> None:
    op.execute(REFRESH_SQL)
    op.execute(f"REVOKE ALL ON FUNCTION {REFRESH_FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {REFRESH_FUNCTION} TO {app_role()}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {REFRESH_FUNCTION}")
