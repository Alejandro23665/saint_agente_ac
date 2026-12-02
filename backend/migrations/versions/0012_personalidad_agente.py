"""Personalidad del agente: tono, uso de emojis y reglas en agents y agent_versions.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-19 14:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("tone", sa.Text(), nullable=False, server_default="amigable"))
    op.add_column(
        "agents",
        sa.Column("use_emojis", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("agents", sa.Column("rules", sa.Text(), nullable=False, server_default=""))

    op.add_column(
        "agent_versions", sa.Column("tone", sa.Text(), nullable=False, server_default="amigable")
    )
    op.add_column(
        "agent_versions",
        sa.Column("use_emojis", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "agent_versions", sa.Column("rules", sa.Text(), nullable=False, server_default="")
    )


def downgrade() -> None:
    op.drop_column("agent_versions", "rules")
    op.drop_column("agent_versions", "use_emojis")
    op.drop_column("agent_versions", "tone")

    op.drop_column("agents", "rules")
    op.drop_column("agents", "use_emojis")
    op.drop_column("agents", "tone")
