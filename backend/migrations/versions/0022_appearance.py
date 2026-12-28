"""Preferencias opcionales de la cuenta."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("appearance", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "appearance")
