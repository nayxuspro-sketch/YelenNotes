"""Ajoute le contact d’urgence aux dossiers permanents des élèves."""

from alembic import op
import sqlalchemy as sa


revision = "f5a6b7c8d9e0"
down_revision = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "students" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("students")}
    if "emergency_contact_name" not in columns:
        op.add_column("students", sa.Column("emergency_contact_name", sa.String(length=150), nullable=True))
    if "emergency_contact_phone" not in columns:
        op.add_column("students", sa.Column("emergency_contact_phone", sa.String(length=40), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "students" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("students")}
    if "emergency_contact_phone" in columns:
        op.drop_column("students", "emergency_contact_phone")
    if "emergency_contact_name" in columns:
        op.drop_column("students", "emergency_contact_name")
