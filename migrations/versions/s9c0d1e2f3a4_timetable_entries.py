"""Ajoute les séances hebdomadaires des emplois du temps."""

from alembic import op
import sqlalchemy as sa


revision = "s9c0d1e2f3a4"
down_revision = "r8b9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "timetable_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("school_year_id", sa.Integer(), nullable=False),
        sa.Column("class_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=True),
        sa.Column("teacher_id", sa.Integer(), nullable=True),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("activity", sa.String(length=120), nullable=False),
        sa.Column("room", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("notes", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("weekday BETWEEN 0 AND 5", name="ck_timetable_weekday"),
        sa.CheckConstraint("start_time < end_time", name="ck_timetable_time_order"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["school_year_id"], ["school_years.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["class_id"], ["academic_classes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["teacher_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_timetable_entries_establishment_id", "timetable_entries", ["establishment_id"])
    op.create_index("ix_timetable_entries_school_year_id", "timetable_entries", ["school_year_id"])
    op.create_index("ix_timetable_entries_class_id", "timetable_entries", ["class_id"])
    op.create_index("ix_timetable_entries_subject_id", "timetable_entries", ["subject_id"])
    op.create_index("ix_timetable_entries_teacher_id", "timetable_entries", ["teacher_id"])
    op.create_index("ix_timetable_year_class_day", "timetable_entries", ["school_year_id", "class_id", "weekday", "start_time"])
    op.create_index("ix_timetable_year_teacher_day", "timetable_entries", ["school_year_id", "teacher_id", "weekday", "start_time"])


def downgrade():
    op.drop_index("ix_timetable_year_teacher_day", table_name="timetable_entries")
    op.drop_index("ix_timetable_year_class_day", table_name="timetable_entries")
    op.drop_index("ix_timetable_entries_teacher_id", table_name="timetable_entries")
    op.drop_index("ix_timetable_entries_subject_id", table_name="timetable_entries")
    op.drop_index("ix_timetable_entries_class_id", table_name="timetable_entries")
    op.drop_index("ix_timetable_entries_school_year_id", table_name="timetable_entries")
    op.drop_index("ix_timetable_entries_establishment_id", table_name="timetable_entries")
    op.drop_table("timetable_entries")
