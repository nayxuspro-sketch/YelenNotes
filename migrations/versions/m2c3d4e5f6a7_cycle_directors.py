"""Enregistre le responsable d'établissement séparément pour chaque cycle."""

from alembic import op
import sqlalchemy as sa


revision = "m2c3d4e5f6a7"
down_revision = "l1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "cycle_directors_json" not in columns:
        op.add_column(
            "establishment_settings",
            sa.Column("cycle_directors_json", sa.Text(), nullable=False, server_default="{}"),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "establishment_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("establishment_settings")}
    if "cycle_directors_json" in columns:
        op.drop_column("establishment_settings", "cycle_directors_json")
