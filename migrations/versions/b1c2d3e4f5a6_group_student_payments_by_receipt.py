"""Permettre plusieurs lignes de paiement sur un reçu unique."""

from alembic import op
import sqlalchemy as sa

revision = "b1c2d3e4f5a6"
down_revision = "a0b1c2d3e4f5"
branch_labels = None
depends_on = None


def upgrade():
    # If a previous non-transactional SQLite run stopped before adding receipt_id,
    # its staging header rows are derived data and can be rebuilt from the source payments.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    has_receipt_table = inspector.has_table("student_payment_receipts")
    has_receipt_id = "receipt_id" in {column["name"] for column in inspector.get_columns("student_payments")}
    if has_receipt_table and has_receipt_id:
        # Resume safely if the process stopped after the SQLite table rebuild.
        op.execute(
            sa.text(
                """
                UPDATE student_payments
                SET receipt_id = (
                    SELECT receipts.id FROM student_payment_receipts AS receipts
                    WHERE receipts.receipt_number = student_payments.receipt_number
                )
                WHERE receipt_id IS NULL
                """
            )
        )
        return
    if has_receipt_table:
        # Header data are derivable while the old payment schema remains intact.
        op.drop_table("student_payment_receipts")

    op.create_table(
        "student_payment_receipts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), sa.ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("receipt_number", sa.String(length=40), nullable=True, unique=True),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="Espèces"),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_student_payment_receipts_establishment_id", "student_payment_receipts", ["establishment_id"])
    op.create_index("ix_student_payment_receipts_enrollment_id", "student_payment_receipts", ["enrollment_id"])
    op.create_index("ix_student_payment_receipts_payment_date", "student_payment_receipts", ["payment_date"])

    # Chaque ancien paiement devient un reçu d'une ligne afin de conserver
    # tous les numéros et liens existants sans fusionner l'historique passé.
    op.execute(
        sa.text(
            """
            INSERT INTO student_payment_receipts
                (establishment_id, enrollment_id, receipt_number, payment_date, payment_method, recorded_by_id, created_at)
            SELECT establishment_id, enrollment_id, receipt_number, payment_date,
                   payment_method, recorded_by_id, created_at
            FROM student_payments
            ORDER BY id
            """
        )
    )
    with op.batch_alter_table("student_payments", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("receipt_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_student_payments_receipt_id",
            "student_payment_receipts",
            ["receipt_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index("ix_student_payments_receipt_id", ["receipt_id"])
    op.execute(
        sa.text(
            """
            UPDATE student_payments
            SET receipt_id = (
                SELECT receipts.id FROM student_payment_receipts AS receipts
                WHERE receipts.receipt_number = student_payments.receipt_number
            )
            """
        )
    )


def downgrade():
    op.drop_index("ix_student_payments_receipt_id", table_name="student_payments")
    with op.batch_alter_table("student_payments") as batch_op:
        batch_op.drop_column("receipt_id")
    op.drop_index("ix_student_payment_receipts_payment_date", table_name="student_payment_receipts")
    op.drop_index("ix_student_payment_receipts_enrollment_id", table_name="student_payment_receipts")
    op.drop_index("ix_student_payment_receipts_establishment_id", table_name="student_payment_receipts")
    op.drop_table("student_payment_receipts")
