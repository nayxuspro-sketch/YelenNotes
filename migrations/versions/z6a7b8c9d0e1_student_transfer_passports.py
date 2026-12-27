"""Ajoute l'historique des passeports scolaires transférés hors ligne."""

from alembic import op
import sqlalchemy as sa


revision = "z6a7b8c9d0e1"
down_revision = "y5d6e7f8a9b0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_transfer_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("transfer_id", sa.String(length=36), nullable=False),
        sa.Column("package_sha256", sa.String(length=64), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("source_establishment_code", sa.String(length=50), nullable=False),
        sa.Column("source_establishment_name", sa.String(length=200), nullable=False),
        sa.Column("source_key_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_student_code", sa.String(length=40), nullable=False),
        sa.Column("history_json", sa.Text(), nullable=False),
        sa.Column("family_authorization_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("imported_by_id", sa.Integer(), nullable=True),
        sa.Column("imported_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["enrollment_id"], ["class_enrollments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["imported_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_sha256", name="uq_student_transfer_package_hash"),
        sa.UniqueConstraint("transfer_id", name="uq_student_transfer_id"),
    )
    op.create_index("ix_student_transfer_records_student_id", "student_transfer_records", ["student_id"], unique=False)
    op.create_index("ix_student_transfer_records_enrollment_id", "student_transfer_records", ["enrollment_id"], unique=False)
    op.create_index("ix_student_transfer_student_imported", "student_transfer_records", ["student_id", "imported_at"], unique=False)


def downgrade():
    op.drop_index("ix_student_transfer_student_imported", table_name="student_transfer_records")
    op.drop_index("ix_student_transfer_records_enrollment_id", table_name="student_transfer_records")
    op.drop_index("ix_student_transfer_records_student_id", table_name="student_transfer_records")
    op.drop_table("student_transfer_records")
