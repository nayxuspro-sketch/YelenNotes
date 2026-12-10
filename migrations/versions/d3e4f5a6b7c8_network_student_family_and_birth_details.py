"""Ajoute les informations de naissance et des parents aux dossiers élèves."""

from alembic import op
import sqlalchemy as sa


revision = "d3e4f5a6b7c8"
down_revision = "c2d3e4f5a6b7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "students" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("students")}
    if "birth_place" not in existing:
        op.add_column("students", sa.Column("birth_place", sa.String(length=120), nullable=True))
    if "father_name" not in existing:
        op.add_column("students", sa.Column("father_name", sa.String(length=150), nullable=True))
    if "mother_name" not in existing:
        op.add_column("students", sa.Column("mother_name", sa.String(length=150), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "students" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("students")}
    for column_name in ("mother_name", "father_name", "birth_place"):
        if column_name in existing:
            op.drop_column("students", column_name)
