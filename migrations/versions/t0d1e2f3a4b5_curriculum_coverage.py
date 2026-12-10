"""Ajoute le suivi de couverture du programme par classe et matière."""

from alembic import op
import sqlalchemy as sa


revision = "t0d1e2f3a4b5"
down_revision = "s9c0d1e2f3a4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "curriculum_coverage_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("class_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("last_taught_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('NOT_TAUGHT', 'COVERED', 'TO_REVIEW')",
            name="ck_curriculum_coverage_status",
        ),
        sa.ForeignKeyConstraint(["class_id"], ["academic_classes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("class_id", "subject_id", "topic", name="uq_curriculum_coverage_topic"),
    )
    op.create_index("ix_curriculum_coverage_entries_class_id", "curriculum_coverage_entries", ["class_id"])
    op.create_index("ix_curriculum_coverage_entries_subject_id", "curriculum_coverage_entries", ["subject_id"])
    op.create_index(
        "ix_curriculum_coverage_class_subject",
        "curriculum_coverage_entries",
        ["class_id", "subject_id"],
    )


def downgrade():
    op.drop_index("ix_curriculum_coverage_class_subject", table_name="curriculum_coverage_entries")
    op.drop_index("ix_curriculum_coverage_entries_subject_id", table_name="curriculum_coverage_entries")
    op.drop_index("ix_curriculum_coverage_entries_class_id", table_name="curriculum_coverage_entries")
    op.drop_table("curriculum_coverage_entries")
