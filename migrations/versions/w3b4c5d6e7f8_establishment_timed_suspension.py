"""Ajoute la suspension temporaire des comptes d'établissement."""

from alembic import op
import sqlalchemy as sa


revision = "w3b4c5d6e7f8"
down_revision = "v2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("establishments", sa.Column("suspended_until", sa.DateTime(), nullable=True))
    op.add_column("establishments", sa.Column("suspension_reason", sa.String(length=255), nullable=True))


def downgrade():
    op.drop_column("establishments", "suspension_reason")
    op.drop_column("establishments", "suspended_until")
