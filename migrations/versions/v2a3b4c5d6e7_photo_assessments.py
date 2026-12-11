"""Ajoute les évaluations QCM sur papier avec préremplissage photo hors ligne."""

from alembic import op
import sqlalchemy as sa


revision = "v2a3b4c5d6e7"
down_revision = "u1d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "paper_assessments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("class_id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("answer_key_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("question_count BETWEEN 5 AND 30", name="ck_paper_assessment_question_count"),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_paper_assessment_status"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["class_id"], ["academic_classes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["evaluation_periods.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_paper_assessments_establishment_id", "paper_assessments", ["establishment_id"])
    op.create_index("ix_paper_assessments_class_id", "paper_assessments", ["class_id"])
    op.create_index("ix_paper_assessments_period_id", "paper_assessments", ["period_id"])
    op.create_index("ix_paper_assessments_subject_id", "paper_assessments", ["subject_id"])
    op.create_index(
        "ix_paper_assessment_establishment_created",
        "paper_assessments",
        ["establishment_id", "created_at"],
    )

    op.create_table(
        "paper_assessment_sheets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("assessment_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(length=32), nullable=False),
        sa.Column("detected_answers_json", sa.Text(), nullable=True),
        sa.Column("reviewed_answers_json", sa.Text(), nullable=True),
        sa.Column("confidence_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("scanned_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_by_id", sa.Integer(), nullable=True),
        sa.CheckConstraint("status IN ('READY', 'TO_REVIEW', 'CONFIRMED')", name="ck_paper_sheet_status"),
        sa.ForeignKeyConstraint(["assessment_id"], ["paper_assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["class_enrollments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["confirmed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assessment_id", "enrollment_id", name="uq_paper_sheet_assessment_enrollment"),
        sa.UniqueConstraint("token", name="uq_paper_sheet_token"),
    )
    op.create_index("ix_paper_assessment_sheets_assessment_id", "paper_assessment_sheets", ["assessment_id"])
    op.create_index("ix_paper_sheet_enrollment", "paper_assessment_sheets", ["enrollment_id"])


def downgrade():
    op.drop_index("ix_paper_sheet_enrollment", table_name="paper_assessment_sheets")
    op.drop_index("ix_paper_assessment_sheets_assessment_id", table_name="paper_assessment_sheets")
    op.drop_table("paper_assessment_sheets")
    op.drop_index("ix_paper_assessment_establishment_created", table_name="paper_assessments")
    op.drop_index("ix_paper_assessments_subject_id", table_name="paper_assessments")
    op.drop_index("ix_paper_assessments_period_id", table_name="paper_assessments")
    op.drop_index("ix_paper_assessments_class_id", table_name="paper_assessments")
    op.drop_index("ix_paper_assessments_establishment_id", table_name="paper_assessments")
    op.drop_table("paper_assessments")
