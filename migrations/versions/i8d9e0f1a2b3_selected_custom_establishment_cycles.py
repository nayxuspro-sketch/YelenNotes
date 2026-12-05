"""Ajoute l'état activé des cycles personnalisés de l'établissement."""

from alembic import op
import sqlalchemy as sa


revision = "i8d9e0f1a2b3"
down_revision = "h7c8d9e0f1a2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "selected_custom_cycles_json" not in columns:
        op.add_column(
            "establishment_settings",
            sa.Column("selected_custom_cycles_json", sa.Text(), nullable=False, server_default="[]"),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "selected_custom_cycles_json" in columns:
        op.drop_column("establishment_settings", "selected_custom_cycles_json")
