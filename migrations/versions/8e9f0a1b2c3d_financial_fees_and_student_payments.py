"""Rubriques financières, paiements individualisés et condition de scolarité obligatoire."""

from alembic import op
import sqlalchemy as sa

revision = "8e9f0a1b2c3d"
down_revision = "7d9e0f1a2b3c"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite batch migrations build a replacement table before swapping it in.
    # If the process was interrupted after CREATE TABLE but before the swap,
    # the next launch must remove that orphaned staging table before retrying.
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        inspector = sa.inspect(bind)
        table_names = set(inspector.get_table_names())
        if "_alembic_tmp_student_statuses" in table_names:
            if "student_statuses" not in table_names:
                raise RuntimeError(
                    "Migration interrompue : la table student_statuses est absente. "
                    "La table temporaire Alembic est conservée pour éviter toute perte de données."
                )
            op.drop_table("_alembic_tmp_student_statuses")

    # ADD COLUMN is supported directly by SQLite and leaves the parent table
    # in place. Batch mode rebuilds it, which fails when enrollments already
    # reference student_statuses and SQLite foreign-key checks are enabled.
    op.add_column(
        "student_statuses",
        sa.Column("is_schooling_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )

    op.create_table(
        "finance_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("is_schooling", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("establishment_id", "name", name="uq_finance_category_name"),
    )
    op.create_index("ix_finance_categories_establishment_id", "finance_categories", ["establishment_id"])

    op.create_table(
        "fee_schedules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("school_year_id", sa.Integer(), sa.ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("academic_level", sa.String(length=80), nullable=True),
        sa.Column("amount_due", sa.Numeric(12, 2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("amount_due > 0", name="ck_fee_schedule_amount_positive"),
        sa.UniqueConstraint("establishment_id", "school_year_id", "category_id", "name", "academic_level", name="uq_fee_schedule_scope_name"),
    )
    op.create_index("ix_fee_schedules_establishment_id", "fee_schedules", ["establishment_id"])
    op.create_index("ix_fee_schedules_school_year_id", "fee_schedules", ["school_year_id"])
    op.create_index("ix_fee_schedules_category_id", "fee_schedules", ["category_id"])
    op.create_index("ix_fee_schedules_academic_level", "fee_schedules", ["academic_level"])

    op.create_table(
        "student_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), sa.ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fee_schedule_id", sa.Integer(), sa.ForeignKey("fee_schedules.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("receipt_number", sa.String(length=40), nullable=False),
        sa.Column("fee_category_name_snapshot", sa.String(length=100), nullable=False),
        sa.Column("fee_name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("amount_due_snapshot", sa.Numeric(12, 2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_student_payment_amount_positive"),
        sa.UniqueConstraint("receipt_number", name="uq_student_payment_receipt"),
    )
    op.create_index("ix_student_payments_establishment_id", "student_payments", ["establishment_id"])
    op.create_index("ix_student_payments_enrollment_id", "student_payments", ["enrollment_id"])
    op.create_index("ix_student_payments_fee_schedule_id", "student_payments", ["fee_schedule_id"])
    op.create_index("ix_student_payments_payment_date", "student_payments", ["payment_date"])


def downgrade():
    op.drop_index("ix_student_payments_payment_date", table_name="student_payments")
    op.drop_index("ix_student_payments_fee_schedule_id", table_name="student_payments")
    op.drop_index("ix_student_payments_enrollment_id", table_name="student_payments")
    op.drop_index("ix_student_payments_establishment_id", table_name="student_payments")
    op.drop_table("student_payments")
    op.drop_index("ix_fee_schedules_academic_level", table_name="fee_schedules")
    op.drop_index("ix_fee_schedules_category_id", table_name="fee_schedules")
    op.drop_index("ix_fee_schedules_school_year_id", table_name="fee_schedules")
    op.drop_index("ix_fee_schedules_establishment_id", table_name="fee_schedules")
    op.drop_table("fee_schedules")
    op.drop_index("ix_finance_categories_establishment_id", table_name="finance_categories")
    op.drop_table("finance_categories")
    with op.batch_alter_table("student_statuses") as batch_op:
        batch_op.drop_column("is_schooling_mandatory")
