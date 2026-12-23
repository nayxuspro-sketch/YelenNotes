"""Lie les titulaires de classe aux comptes enseignants."""

from alembic import op
import sqlalchemy as sa


revision = "y5d6e7f8a9b0"
down_revision = "x4c5d6e7f8a9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("titulars") as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("is_class_titular", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.create_foreign_key(
            "fk_titulars_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_titulars_user_id", "titulars", ["user_id"], unique=True)


def downgrade():
    op.drop_index("ix_titulars_user_id", table_name="titulars")
    with op.batch_alter_table("titulars") as batch_op:
        batch_op.drop_constraint("fk_titulars_user_id_users", type_="foreignkey")
        batch_op.drop_column("is_class_titular")
        batch_op.drop_column("user_id")
