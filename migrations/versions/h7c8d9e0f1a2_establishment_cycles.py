"""Ajoute la configuration des cycles d'enseignement de l'établissement."""

from alembic import op
import sqlalchemy as sa


revision = "h7c8d9e0f1a2"
down_revision = "g6b7c8d9e0f1"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "educational_cycles_json" not in columns:
        op.add_column(
            "establishment_settings",
            sa.Column("educational_cycles_json", sa.Text(), nullable=False, server_default="[]"),
        )
    if "custom_cycles_json" not in columns:
        op.add_column(
            "establishment_settings",
            sa.Column("custom_cycles_json", sa.Text(), nullable=False, server_default="[]"),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "custom_cycles_json" in columns:
        op.drop_column("establishment_settings", "custom_cycles_json")
    if "educational_cycles_json" in columns:
        op.drop_column("establishment_settings", "educational_cycles_json")
