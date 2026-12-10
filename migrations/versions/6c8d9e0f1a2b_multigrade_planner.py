"""Planificateur journalier multigrade avec rotations et activités différenciées."""

from alembic import op
import sqlalchemy as sa

revision = "6c8d9e0f1a2b"
down_revision = "5b7c8d9e0f12"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "multigrade_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("school_year_id", sa.Integer(), sa.ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("plan_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_multigrade_plans_establishment_id", "multigrade_plans", ["establishment_id"])
    op.create_index("ix_multigrade_plans_school_year_id", "multigrade_plans", ["school_year_id"])
    op.create_index("ix_multigrade_plans_created_by_id", "multigrade_plans", ["created_by_id"])
    op.create_index("ix_multigrade_plans_plan_date", "multigrade_plans", ["plan_date"])

    op.create_table(
        "multigrade_plan_classes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("plan_id", "class_id", name="uq_multigrade_plan_class"),
    )
    op.create_index("ix_multigrade_plan_classes_plan_id", "multigrade_plan_classes", ["plan_id"])
    op.create_index("ix_multigrade_plan_classes_class_id", "multigrade_plan_classes", ["class_id"])

    op.create_table(
        "multigrade_plan_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(length=5), nullable=False),
        sa.Column("end_time", sa.String(length=5), nullable=False),
        sa.Column("subject", sa.String(length=100), nullable=False),
        sa.Column("shared_activity", sa.Text(), nullable=True),
        sa.Column("teacher_focus_class_id", sa.Integer(), sa.ForeignKey("academic_classes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("teacher_activity", sa.Text(), nullable=True),
        sa.UniqueConstraint("plan_id", "display_order", name="uq_multigrade_session_order"),
        sa.CheckConstraint("start_time < end_time", name="ck_multigrade_session_time_order"),
    )
    op.create_index("ix_multigrade_plan_sessions_plan_id", "multigrade_plan_sessions", ["plan_id"])

    op.create_table(
        "multigrade_group_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("multigrade_plan_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("activity", sa.Text(), nullable=False),
        sa.UniqueConstraint("session_id", "class_id", name="uq_multigrade_activity_group"),
    )
    op.create_index("ix_multigrade_group_activities_session_id", "multigrade_group_activities", ["session_id"])
    op.create_index("ix_multigrade_group_activities_class_id", "multigrade_group_activities", ["class_id"])


def downgrade():
    op.drop_index("ix_multigrade_group_activities_class_id", table_name="multigrade_group_activities")
    op.drop_index("ix_multigrade_group_activities_session_id", table_name="multigrade_group_activities")
    op.drop_table("multigrade_group_activities")
    op.drop_index("ix_multigrade_plan_sessions_plan_id", table_name="multigrade_plan_sessions")
    op.drop_table("multigrade_plan_sessions")
    op.drop_index("ix_multigrade_plan_classes_class_id", table_name="multigrade_plan_classes")
    op.drop_index("ix_multigrade_plan_classes_plan_id", table_name="multigrade_plan_classes")
    op.drop_table("multigrade_plan_classes")
    op.drop_index("ix_multigrade_plans_plan_date", table_name="multigrade_plans")
    op.drop_index("ix_multigrade_plans_created_by_id", table_name="multigrade_plans")
    op.drop_index("ix_multigrade_plans_school_year_id", table_name="multigrade_plans")
    op.drop_index("ix_multigrade_plans_establishment_id", table_name="multigrade_plans")
    op.drop_table("multigrade_plans")
