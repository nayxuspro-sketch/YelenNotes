"""Crée le registre des titulaires par établissement et par cycle."""

from alembic import op
import sqlalchemy as sa


revision = "l1b2c3d4e5f6"
down_revision = "k0a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "titulars" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "titulars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "establishment_id",
            sa.Integer(),
            sa.ForeignKey("establishments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("sex", sa.String(length=1), nullable=False),
        sa.Column("cycle_names_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("sex IN ('H', 'F')", name="ck_titulars_sex"),
    )
    op.create_index("ix_titulars_establishment_id", "titulars", ["establishment_id"])


def downgrade():
    bind = op.get_bind()
    if "titulars" not in sa.inspect(bind).get_table_names():
        return
    op.drop_index("ix_titulars_establishment_id", table_name="titulars")
    op.drop_table("titulars")
