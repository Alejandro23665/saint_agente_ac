"""Descripción del negocio: columna nueva en tenants (se pide en el registro).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-17 12:45:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tenants", "description")
