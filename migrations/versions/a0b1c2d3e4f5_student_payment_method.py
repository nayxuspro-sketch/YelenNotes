"""Mode de règlement conservé pour l'afficher sur les reçus."""

from alembic import op
import sqlalchemy as sa

revision = "a0b1c2d3e4f5"
down_revision = "9f0a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "student_payments",
        sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="Espèces"),
    )


def downgrade():
    with op.batch_alter_table("student_payments") as batch_op:
        batch_op.drop_column("payment_method")
