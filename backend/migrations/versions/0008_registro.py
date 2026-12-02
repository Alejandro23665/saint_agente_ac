"""Registro de negocios: columnas nuevas en tenants y enlaces de registro de un solo uso.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-17 11:30:00+00:00

- tenants gana business_type, business_phone, location, payment_methods y delivery_methods
  (los datos que se piden en el asistente de registro).
- registration_links guarda los enlaces que damos a cada cliente para crear su negocio.
  Como las invitaciones, la base guarda solo la huella (SHA-256) del enlace, no el enlace.
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = "open_registration_link(text)"
CREATE_TENANT_FUNCTION = "create_tenant_for_registration(uuid, text, text, character, text)"


def app_role() -> str:
    """Igual que en 0001/0006: el usuario de la app, validado porque va dentro del SQL."""
    role = get_settings().app_db_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"APP_DB_USER no válido: {role!r}")
    return role


def upgrade() -> None:
    # --- Datos que se piden en el asistente de registro ---
    op.add_column("tenants", sa.Column("business_type", sa.Text(), nullable=True))
    op.add_column("tenants", sa.Column("business_phone", sa.Text(), nullable=True))
    op.add_column(
        "tenants",
        sa.Column(
            "location",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "payment_methods",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "delivery_methods",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )

    # --- Enlaces de registro (un solo uso) ---
    op.create_table(
        "registration_links",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("plan", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_tenant_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_registration_links_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["used_tenant_id"],
            ["tenants.id"],
            name=op.f("fk_registration_links_used_tenant_id_tenants"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_registration_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_registration_links_token_hash")),
    )
    op.create_index(
        "ix_registration_links_open",
        "registration_links",
        ["expires_at"],
        postgresql_where=sa.text("used_at IS NULL"),
    )

    role = app_role()
    # Tabla de plataforma (como users): sin RLS, porque el enlace se resuelve antes de
    # saber el negocio. Los permisos van por el rol de la app.
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON registration_links TO {role}")
    # Quien abre el enlace todavía no tiene sesión ni negocio. Como open_invitation (0006),
    # esta función salta RLS, pero solo devuelve el id y el plan de UN enlace abierto, y
    # solo a quien ya tiene la huella del enlace.
    op.execute(
        """
CREATE FUNCTION open_registration_link(p_token_hash text)
RETURNS TABLE (id uuid, plan text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT l.id, l.plan
    FROM registration_links l
    WHERE l.token_hash = p_token_hash
      AND l.used_at IS NULL
      AND l.expires_at > now()
$$;
"""
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO {role}")

    # Crear un negocio nuevo salta RLS (el negocio no existe todavía y el dueño de las
    # tablas es superusuario, como en las funciones de 0001/0004/0005/0006). Devuelve el
    # negocio creado y deja a la persona como dueña. El slug se hace único aquí.
    op.execute(
        """
CREATE FUNCTION create_tenant_for_registration(
    p_user_id uuid, p_name text, p_slug text, p_country_code char(2), p_timezone text
)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $$
DECLARE
    v_id uuid := gen_random_uuid();
    v_slug text := nullif(trim(p_slug), '');
BEGIN
    IF v_slug IS NULL THEN
        v_slug := 'negocio';
    END IF;
    IF EXISTS (SELECT 1 FROM tenants t WHERE t.slug = v_slug) THEN
        v_slug := v_slug || '-' || substr(replace(v_id::text, '-', ''), 1, 6);
    END IF;
    INSERT INTO tenants (id, name, slug, country_code, timezone)
    VALUES (v_id, p_name, v_slug, p_country_code, p_timezone);
    INSERT INTO tenant_memberships (tenant_id, user_id, role)
    VALUES (v_id, p_user_id, 'owner');
    RETURN v_id;
END
$$;
"""
    )
    op.execute(f"REVOKE ALL ON FUNCTION {CREATE_TENANT_FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {CREATE_TENANT_FUNCTION} TO {role}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {CREATE_TENANT_FUNCTION}")
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}")
    op.drop_index(
        "ix_registration_links_open",
        table_name="registration_links",
        postgresql_where=sa.text("used_at IS NULL"),
    )
    op.drop_table("registration_links")
    op.drop_column("tenants", "delivery_methods")
    op.drop_column("tenants", "payment_methods")
    op.drop_column("tenants", "location")
    op.drop_column("tenants", "business_phone")
    op.drop_column("tenants", "business_type")
