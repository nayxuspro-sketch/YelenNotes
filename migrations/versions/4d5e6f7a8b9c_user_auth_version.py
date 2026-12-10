"""Ajout d'une version d'identifiants pour invalider les sessions après changement de mot de passe.

Revision ID: 4d5e6f7a8b9c
Revises: 3c4d5e6f7a8b
Create Date: 2026-11-25
"""
from alembic import op
import sqlalchemy as sa


revision = "4d5e6f7a8b9c"
down_revision = "3c4d5e6f7a8b"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "users" in set(insp.get_table_names()):
        columns = {column["name"] for column in insp.get_columns("users")}
        if "auth_version" not in columns:
            op.add_column(
                "users",
                sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
            )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "users" in set(insp.get_table_names()):
        columns = {column["name"] for column in insp.get_columns("users")}
        if "auth_version" in columns:
            op.drop_column("users", "auth_version")
