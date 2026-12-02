"""Instagram: resolver la cuenta por su id de Instagram (los webhooks de Meta).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-18 10:00:00+00:00
"""

import re
from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INSTAGRAM_FUNCTION = "resolve_instagram_instance(text)"
INDEX_NAME = "ix_channel_instances_ig_user_id"

# Meta manda el id de la cuenta de Instagram en el webhook, no nuestro public_id. Como
# resolve_channel_instance: salta RLS (SECURITY DEFINER) pero solo devuelve id y negocio,
# y solo de una cuenta activa de un negocio activo.
RESOLVE_SQL = """
CREATE OR REPLACE FUNCTION resolve_instagram_instance(p_ig_user_id text)
RETURNS TABLE (id uuid, tenant_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT ci.id, ci.tenant_id
    FROM channel_instances ci
    WHERE ci.channel = 'instagram'
      AND ci.settings->>'ig_user_id' = p_ig_user_id
      AND ci.deleted_at IS NULL
      AND EXISTS (
          SELECT 1 FROM tenants t
          WHERE t.id = ci.tenant_id AND t.is_active AND t.deleted_at IS NULL
      )
$$;
"""


def app_role() -> str:
    """Igual que en 0001: el usuario de la app, validado porque va dentro del SQL."""
    role = get_settings().app_db_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"APP_DB_USER no válido: {role!r}")
    return role


def upgrade() -> None:
    op.execute(RESOLVE_SQL)
    op.execute(f"REVOKE ALL ON FUNCTION {INSTAGRAM_FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {INSTAGRAM_FUNCTION} TO {app_role()}")

    # Buscar la cuenta por su id de Instagram en cada webhook. Índice parcial: solo las
    # instancias que ya tienen ese id guardado.
    op.execute(
        f"CREATE INDEX {INDEX_NAME} ON channel_instances ((settings->>'ig_user_id')) "
        "WHERE settings->>'ig_user_id' IS NOT NULL"
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
    op.execute(f"DROP FUNCTION IF EXISTS {INSTAGRAM_FUNCTION}")
