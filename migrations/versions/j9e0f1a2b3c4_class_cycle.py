"""Ajoute le cycle pédagogique à chaque classe."""

from alembic import op
import sqlalchemy as sa


revision = "j9e0f1a2b3c4"
down_revision = "i8d9e0f1a2b3"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "academic_classes" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("academic_classes")}
    if "cycle_name" not in columns:
        op.add_column("academic_classes", sa.Column("cycle_name", sa.String(length=80), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "academic_classes" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("academic_classes")}
    if "cycle_name" in columns:
        op.drop_column("academic_classes", "cycle_name")
