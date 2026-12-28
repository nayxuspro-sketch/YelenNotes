"""Associe le compte utilisateur au responsable de chaque cycle."""

from alembic import op
import sqlalchemy as sa


revision = "z7a8b9c0d1e2"
down_revision = "z6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("cycle_directors") as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_cycle_directors_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_cycle_directors_user_id", "cycle_directors", ["user_id"], unique=False)


def downgrade():
    op.drop_index("ix_cycle_directors_user_id", table_name="cycle_directors")
    with op.batch_alter_table("cycle_directors") as batch_op:
        batch_op.drop_constraint("fk_cycle_directors_user_id_users", type_="foreignkey")
        batch_op.drop_column("user_id")
