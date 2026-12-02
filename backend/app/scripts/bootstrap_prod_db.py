"""Prepara los roles restringidos (saint_app, evolution) y la base `evolution` en producción.

Se ejecuta de forma idempotente antes de `alembic upgrade head` (Pre-Deploy Command en Railway),
usando la conexión owner (`DATABASE_ADMIN_URL`). Así PostgreSQL aplica RLS a `saint_app` y
aísla la base de datos de Evolution API igual que los scripts de Docker local.
"""

import asyncio
import os
import re

import asyncpg

from app.core.config import get_settings

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _ident(value: str, name: str) -> str:
    if not IDENT_RE.fullmatch(value):
        raise ValueError(f"{name} no es un identificador SQL válido: {value!r}")
    return value


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


async def main() -> None:
    settings = get_settings()
    dsn = settings.database_admin_url.replace("postgresql+asyncpg://", "postgresql://", 1)

    app_user = _ident(settings.app_db_user, "APP_DB_USER")
    app_pass = os.environ.get("APP_DB_PASSWORD", "")

    evo_user = _ident(os.environ.get("EVOLUTION_DB_USER", "evolution"), "EVOLUTION_DB_USER")
    evo_pass = os.environ.get("EVOLUTION_DB_PASSWORD", "")

    conn = await asyncpg.connect(dsn)
    try:
        if app_pass:
            exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", app_user)
            if not exists:
                await conn.execute(
                    f"CREATE ROLE {app_user} LOGIN PASSWORD {_quote_literal(app_pass)} "
                    "NOSUPERUSER NOBYPASSRLS"
                )
            else:
                await conn.execute(
                    f"ALTER ROLE {app_user} WITH LOGIN PASSWORD {_quote_literal(app_pass)} "
                    "NOSUPERUSER NOBYPASSRLS"
                )

        if evo_pass:
            exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", evo_user)
            if not exists:
                await conn.execute(
                    f"CREATE ROLE {evo_user} LOGIN PASSWORD {_quote_literal(evo_pass)} NOSUPERUSER"
                )
            else:
                await conn.execute(
                    f"ALTER ROLE {evo_user} WITH LOGIN PASSWORD {_quote_literal(evo_pass)} "
                    "NOSUPERUSER"
                )
            db_exists = await conn.fetchval(
                "SELECT 1 FROM pg_database WHERE datname = 'evolution'"
            )
            if not db_exists:
                await conn.execute(f"CREATE DATABASE evolution OWNER {evo_user}")
            await conn.execute("REVOKE ALL ON DATABASE evolution FROM PUBLIC")

        raw_admins = os.environ.get("SUPERADMIN_EMAILS", "")
        admin_emails = [e.strip().lower() for e in raw_admins.split(",") if e.strip()]
        if admin_emails:
            has_users = await conn.fetchval(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = 'users'"
            )
            if has_users:
                for email in admin_emails:
                    await conn.execute(
                        "UPDATE users SET is_platform_admin = true "
                        "WHERE lower(email::text) = $1 AND NOT is_platform_admin",
                        email,
                    )
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
