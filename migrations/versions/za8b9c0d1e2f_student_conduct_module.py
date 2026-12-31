"""Ajoute la configuration et le suivi des notes de conduite par période."""

from alembic import op
import sqlalchemy as sa

revision = "za8b9c0d1e2f"
down_revision = "z7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conduct_period_policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("initial_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("minimum_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("maximum_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("minimum_score <= initial_score", name="ck_conduct_min_initial"),
        sa.CheckConstraint("initial_score <= maximum_score", name="ck_conduct_initial_max"),
        sa.CheckConstraint("minimum_score >= 0", name="ck_conduct_min_nonnegative"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["period_id"], ["evaluation_periods.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("period_id", name="uq_conduct_policy_period"),
    )
    op.create_index("ix_conduct_period_policies_establishment_id", "conduct_period_policies", ["establishment_id"])
    op.create_index("ix_conduct_period_policies_period_id", "conduct_period_policies", ["period_id"])

    op.create_table(
        "conduct_period_validators",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("policy_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["policy_id"], ["conduct_period_policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("policy_id", "user_id", name="uq_conduct_validator"),
    )
    op.create_index("ix_conduct_period_validators_policy_id", "conduct_period_validators", ["policy_id"])
    op.create_index("ix_conduct_period_validators_user_id", "conduct_period_validators", ["user_id"])

    op.create_table(
        "conduct_categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=False),
        sa.Column("source_type", sa.String(length=12), nullable=False),
        sa.Column("justification_filter", sa.String(length=12), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("points > 0", name="ck_conduct_category_points_positive"),
        sa.CheckConstraint("kind IN ('PENALTY', 'BONUS')", name="ck_conduct_category_kind"),
        sa.CheckConstraint("source_type IN ('MANUAL', 'ABSENCE', 'RETARD', 'BEHAVIOR')", name="ck_conduct_category_source"),
        sa.CheckConstraint("justification_filter IN ('ANY', 'JUSTIFIED', 'UNJUSTIFIED')", name="ck_conduct_justification_filter"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("establishment_id", "label", name="uq_conduct_category_label"),
    )
    op.create_index("ix_conduct_categories_establishment_id", "conduct_categories", ["establishment_id"])

    op.create_table(
        "student_conduct_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("absence_record_id", sa.Integer(), nullable=True),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("points_snapshot", sa.Numeric(6, 2), nullable=False),
        sa.Column("kind_snapshot", sa.String(length=12), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("council_status", sa.String(length=10), nullable=False),
        sa.Column("council_decision_note", sa.String(length=500), nullable=True),
        sa.Column("submitted_by_id", sa.Integer(), nullable=True),
        sa.Column("validated_by_id", sa.Integer(), nullable=True),
        sa.Column("validated_at", sa.DateTime(), nullable=True),
        sa.Column("validation_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('PENDING', 'APPROVED', 'REJECTED')", name="ck_conduct_event_status"),
        sa.CheckConstraint("kind_snapshot IN ('PENALTY', 'BONUS')", name="ck_conduct_event_kind_snapshot"),
        sa.CheckConstraint("council_status IN ('NONE', 'REFERRED', 'DECIDED')", name="ck_conduct_council_status"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["class_enrollments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["period_id"], ["evaluation_periods.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["category_id"], ["conduct_categories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["absence_record_id"], ["student_absence_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["submitted_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["validated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("absence_record_id", name="uq_student_conduct_events_absence_record_id"),
    )
    op.create_index("ix_student_conduct_events_establishment_id", "student_conduct_events", ["establishment_id"])
    op.create_index("ix_student_conduct_events_enrollment_id", "student_conduct_events", ["enrollment_id"])
    op.create_index("ix_student_conduct_events_period_id", "student_conduct_events", ["period_id"])
    op.create_index("ix_student_conduct_events_category_id", "student_conduct_events", ["category_id"])
    op.create_index("ix_student_conduct_events_event_date", "student_conduct_events", ["event_date"])
    op.create_index("ix_student_conduct_events_status", "student_conduct_events", ["status"])
    op.create_index("ix_conduct_enrollment_period", "student_conduct_events", ["enrollment_id", "period_id"])
    op.create_index("ix_conduct_period_status", "student_conduct_events", ["period_id", "status"])


def downgrade():
    op.drop_index("ix_conduct_period_status", table_name="student_conduct_events")
    op.drop_index("ix_conduct_enrollment_period", table_name="student_conduct_events")
    for name in (
        "ix_student_conduct_events_status",
        "ix_student_conduct_events_event_date",
        "ix_student_conduct_events_category_id",
        "ix_student_conduct_events_period_id",
        "ix_student_conduct_events_enrollment_id",
        "ix_student_conduct_events_establishment_id",
    ):
        op.drop_index(name, table_name="student_conduct_events")
    op.drop_table("student_conduct_events")
    op.drop_index("ix_conduct_categories_establishment_id", table_name="conduct_categories")
    op.drop_table("conduct_categories")
    op.drop_index("ix_conduct_period_validators_user_id", table_name="conduct_period_validators")
    op.drop_index("ix_conduct_period_validators_policy_id", table_name="conduct_period_validators")
    op.drop_table("conduct_period_validators")
    op.drop_index("ix_conduct_period_policies_period_id", table_name="conduct_period_policies")
    op.drop_index("ix_conduct_period_policies_establishment_id", table_name="conduct_period_policies")
    op.drop_table("conduct_period_policies")
