"""Ajoute une devise propre à l'établissement."""

from alembic import op
import sqlalchemy as sa


revision = "e4f5a6b7c8d9"
down_revision = "d3e4f5a6b7c8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "establishment_motto" not in columns:
        op.add_column(
            "establishment_settings",
            sa.Column("establishment_motto", sa.String(length=200), nullable=False, server_default=""),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "establishment_motto" in columns:
        op.drop_column("establishment_settings", "establishment_motto")
