"""Estados comerciales (demo/pago/suspendido), panel superadmin e índice único de Instagram.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-01 19:25:00+00:00
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SUBSCRIPTION_ENUM = ("demo", "active", "suspended")
IG_UNIQUE_INDEX = "uq_channel_instances_active_ig_user_id"

ADMIN_LIST_TENANTS_FN = "admin_list_tenants()"
ADMIN_UPDATE_TENANT_FN = (
    "admin_update_tenant(uuid, subscription_status, text, timestamp with time zone, "
    "timestamp with time zone, integer, boolean, text)"
)
ADMIN_LIST_USERS_FN = "admin_list_users(text, integer)"
ADMIN_LIST_LINKS_FN = "admin_list_registration_links(integer)"
COUNT_OWNED_TENANTS_FN = "count_user_owned_tenants(uuid)"


def app_role() -> str:
    """Igual que en 0001: el usuario de la app, validado porque va dentro del SQL."""
    role = get_settings().app_db_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"APP_DB_USER no válido: {role!r}")
    return role


FUNCTIONS_SQL: tuple[str, ...] = (
    """
CREATE FUNCTION admin_list_tenants()
RETURNS TABLE (
    id uuid,
    name text,
    slug text,
    business_type text,
    country_code character(2),
    timezone text,
    is_active boolean,
    subscription_status subscription_status,
    plan text,
    trial_ends_at timestamp with time zone,
    paid_until timestamp with time zone,
    demo_ai_limit integer,
    admin_notes text,
    created_at timestamp with time zone,
    owner_name text,
    owner_email text,
    whatsapp_connected integer,
    instagram_connected integer,
    ai_replies_total bigint
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT
        t.id,
        t.name,
        t.slug,
        t.business_type,
        t.country_code,
        t.timezone,
        t.is_active,
        t.subscription_status,
        t.plan,
        t.trial_ends_at,
        t.paid_until,
        t.demo_ai_limit,
        t.admin_notes,
        t.created_at,
        owner_u.full_name AS owner_name,
        owner_u.email::text AS owner_email,
        COALESCE(ch.wa_open, 0)::integer AS whatsapp_connected,
        COALESCE(ch.ig_open, 0)::integer AS instagram_connected,
        COALESCE(ai.replies, 0)::bigint AS ai_replies_total
    FROM tenants t
    LEFT JOIN LATERAL (
        SELECT u.full_name, u.email
        FROM tenant_memberships m
        JOIN users u ON u.id = m.user_id
        WHERE m.tenant_id = t.id AND m.role = 'owner' AND u.deleted_at IS NULL
        ORDER BY m.created_at ASC
        LIMIT 1
    ) owner_u ON true
    LEFT JOIN LATERAL (
        SELECT
            count(*) FILTER (WHERE ci.channel = 'whatsapp' AND ci.status = 'open') AS wa_open,
            count(*) FILTER (WHERE ci.channel = 'instagram' AND ci.status = 'open') AS ig_open
        FROM channel_instances ci
        WHERE ci.tenant_id = t.id AND ci.deleted_at IS NULL
    ) ch ON true
    LEFT JOIN LATERAL (
        SELECT count(*) AS replies
        FROM llm_runs lr
        WHERE lr.tenant_id = t.id AND lr.status = 'ok'
    ) ai ON true
    WHERE t.deleted_at IS NULL
    ORDER BY t.created_at DESC
$$;
""",
    """
CREATE FUNCTION admin_update_tenant(
    p_tenant_id uuid,
    p_subscription_status subscription_status,
    p_plan text,
    p_trial_ends_at timestamp with time zone,
    p_paid_until timestamp with time zone,
    p_demo_ai_limit integer,
    p_is_active boolean,
    p_admin_notes text
)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE tenants
    SET
        subscription_status = p_subscription_status,
        plan = p_plan,
        trial_ends_at = p_trial_ends_at,
        paid_until = p_paid_until,
        demo_ai_limit = p_demo_ai_limit,
        is_active = p_is_active,
        admin_notes = p_admin_notes,
        updated_at = now()
    WHERE id = p_tenant_id AND deleted_at IS NULL;
    RETURN FOUND;
END
$$;
""",
    """
CREATE FUNCTION admin_list_users(p_search text, p_limit integer)
RETURNS TABLE (
    id uuid,
    email text,
    full_name text,
    is_active boolean,
    is_platform_admin boolean,
    last_login_at timestamp with time zone,
    created_at timestamp with time zone,
    tenant_names text
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT
        u.id,
        u.email::text,
        u.full_name,
        u.is_active,
        u.is_platform_admin,
        u.last_login_at,
        u.created_at,
        COALESCE(
            (
                SELECT string_agg(t.name, ', ' ORDER BY t.name)
                FROM tenant_memberships m
                JOIN tenants t ON t.id = m.tenant_id
                WHERE m.user_id = u.id AND t.deleted_at IS NULL
            ),
            ''
        ) AS tenant_names
    FROM users u
    WHERE u.deleted_at IS NULL
      AND (
          p_search IS NULL
          OR p_search = ''
          OR u.email::text ILIKE '%' || p_search || '%'
          OR u.full_name ILIKE '%' || p_search || '%'
      )
    ORDER BY u.created_at DESC
    LIMIT p_limit
$$;
""",
    """
CREATE FUNCTION admin_list_registration_links(p_limit integer)
RETURNS TABLE (
    id uuid,
    plan text,
    initial_status subscription_status,
    trial_days integer,
    expires_at timestamp with time zone,
    created_at timestamp with time zone,
    used_at timestamp with time zone,
    used_tenant_name text
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT
        l.id,
        l.plan,
        l.initial_status,
        l.trial_days,
        l.expires_at,
        l.created_at,
        l.used_at,
        t.name AS used_tenant_name
    FROM registration_links l
    LEFT JOIN tenants t ON t.id = l.used_tenant_id
    ORDER BY l.created_at DESC
    LIMIT p_limit
$$;
""",
    """
CREATE FUNCTION count_user_owned_tenants(p_user_id uuid)
RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $$
    SELECT count(*)::integer
    FROM tenant_memberships m
    JOIN tenants t ON t.id = m.tenant_id
    WHERE m.user_id = p_user_id
      AND m.role = 'owner'
      AND t.deleted_at IS NULL
$$;
""",
)


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*SUBSCRIPTION_ENUM, name="subscription_status").create(bind, checkfirst=True)

    # --- Columnas comerciales en tenants ---
    op.add_column(
        "tenants",
        sa.Column(
            "subscription_status",
            postgresql.ENUM(name="subscription_status", create_type=False),
            server_default="active",
            nullable=False,
        ),
    )
    op.add_column(
        "tenants",
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("paid_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("demo_ai_limit", sa.Integer(), server_default="150", nullable=False),
    )
    op.add_column(
        "tenants",
        sa.Column("admin_notes", sa.Text(), nullable=True),
    )

    # --- Columnas adicionales en registration_links ---
    op.add_column(
        "registration_links",
        sa.Column(
            "initial_status",
            postgresql.ENUM(name="subscription_status", create_type=False),
            server_default="active",
            nullable=False,
        ),
    )
    op.add_column(
        "registration_links",
        sa.Column("trial_days", sa.Integer(), nullable=True),
    )
    op.add_column(
        "registration_links",
        sa.Column("used_by_user_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_registration_links_used_by_user_id_users"),
        "registration_links",
        "users",
        ["used_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # --- Índice único para evitar colisión multi-tenant en Instagram ---
    op.execute(
        f"CREATE UNIQUE INDEX {IG_UNIQUE_INDEX} "
        "ON channel_instances ((settings->>'ig_user_id')) "
        "WHERE channel = 'instagram' AND deleted_at IS NULL "
        "AND settings->>'ig_user_id' IS NOT NULL"
    )

    # --- Funciones SECURITY DEFINER para Superadmin y límite de negocios ---
    role = app_role()
    for stmt in FUNCTIONS_SQL:
        op.execute(stmt)
    for fn in (
        ADMIN_LIST_TENANTS_FN,
        ADMIN_UPDATE_TENANT_FN,
        ADMIN_LIST_USERS_FN,
        ADMIN_LIST_LINKS_FN,
        COUNT_OWNED_TENANTS_FN,
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO {role}")


def downgrade() -> None:
    for fn in (
        COUNT_OWNED_TENANTS_FN,
        ADMIN_LIST_LINKS_FN,
        ADMIN_LIST_USERS_FN,
        ADMIN_UPDATE_TENANT_FN,
        ADMIN_LIST_TENANTS_FN,
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")

    op.execute(f"DROP INDEX IF EXISTS {IG_UNIQUE_INDEX}")

    op.drop_constraint(
        op.f("fk_registration_links_used_by_user_id_users"),
        "registration_links",
        type_="foreignkey",
    )
    op.drop_column("registration_links", "used_by_user_id")
    op.drop_column("registration_links", "trial_days")
    op.drop_column("registration_links", "initial_status")

    op.drop_column("tenants", "admin_notes")
    op.drop_column("tenants", "demo_ai_limit")
    op.drop_column("tenants", "paid_until")
    op.drop_column("tenants", "trial_ends_at")
    op.drop_column("tenants", "subscription_status")

    postgresql.ENUM(name="subscription_status").drop(op.get_bind(), checkfirst=True)
