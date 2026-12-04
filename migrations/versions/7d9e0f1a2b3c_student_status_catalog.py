"""Catalogue configurable de statuts d'élèves et affectations multiples par inscription."""

from alembic import op
import sqlalchemy as sa

revision = "7d9e0f1a2b3c"
down_revision = "6c8d9e0f1a2b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_statuses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(length=60), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("establishment_id", "label", name="uq_student_status_est_label"),
        sa.CheckConstraint("display_order > 0", name="ck_student_status_order_positive"),
    )
    op.create_index("ix_student_statuses_establishment_id", "student_statuses", ["establishment_id"])

    op.create_table(
        "enrollment_student_statuses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enrollment_id", sa.Integer(), sa.ForeignKey("class_enrollments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status_id", sa.Integer(), sa.ForeignKey("student_statuses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("enrollment_id", "status_id", name="uq_enrollment_student_status"),
    )
    op.create_index("ix_enrollment_student_statuses_enrollment_id", "enrollment_student_statuses", ["enrollment_id"])
    op.create_index("ix_enrollment_student_statuses_status_id", "enrollment_student_statuses", ["status_id"])


def downgrade():
    op.drop_index("ix_enrollment_student_statuses_status_id", table_name="enrollment_student_statuses")
    op.drop_index("ix_enrollment_student_statuses_enrollment_id", table_name="enrollment_student_statuses")
    op.drop_table("enrollment_student_statuses")
    op.drop_index("ix_student_statuses_establishment_id", table_name="student_statuses")
    op.drop_table("student_statuses")
