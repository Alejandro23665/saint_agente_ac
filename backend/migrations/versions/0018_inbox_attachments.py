"""Fotos privadas en la bandeja y reintentos de adjuntos."""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("image_data", sa.LargeBinary()))
    op.add_column("messages", sa.Column("image_mime", sa.Text()))
    op.add_column("messages", sa.Column("image_expires_at", sa.DateTime(timezone=True)))
    op.add_column("messages", sa.Column("media_error", sa.Text()))
    op.add_column("messages", sa.Column("media_retries", sa.Integer(), nullable=False,
                                       server_default="0"))
    op.create_index(
        "ix_messages_image_expiry", "messages", ["image_expires_at"],
        postgresql_where=sa.text("image_expires_at IS NOT NULL"),
    )
    op.execute("""
        CREATE FUNCTION purge_expired_images()
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
            UPDATE public.messages SET image_data = NULL, image_mime = NULL, image_expires_at = NULL
            WHERE image_expires_at <= now()
        $$
    """)
    role = op.get_bind().dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)
    op.execute("REVOKE ALL ON FUNCTION purge_expired_images() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION purge_expired_images() TO {role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION purge_expired_images()")
    op.drop_index("ix_messages_image_expiry", table_name="messages")
    for column in ("media_retries", "media_error", "image_expires_at", "image_mime", "image_data"):
        op.drop_column("messages", column)
