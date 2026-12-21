"""Modèles ORM — domaine finance."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

class AccountingEntry(db.Model):
    """Écriture comptable d'établissement : frais scolaires, paiements, dépenses (§3.6, §4 RBAC)."""

    __tablename__ = "accounting_entries"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        default=1,
        index=True,
    )
    entry_date = db.Column(Date, nullable=False, index=True)
    entry_type = db.Column(String(30), nullable=False, default="PAIEMENT")
    reference = db.Column(String(60), nullable=False)
    label = db.Column(String(200), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    is_validated = db.Column(Boolean, nullable=False, default=False)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

class FinanceCategory(db.Model):
    """Catégorie configurable de frais et paiements d'un établissement."""

    __tablename__ = "finance_categories"
    __table_args__ = (
        UniqueConstraint("establishment_id", "name", name="uq_finance_category_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(100), nullable=False)
    is_schooling = db.Column(Boolean, nullable=False, default=False, server_default="0")
    is_active = db.Column(Boolean, nullable=False, default=True, server_default="1")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    schedules = db.relationship("FeeSchedule", back_populates="category")
    level_totals = db.relationship("FeeCategoryTotal", back_populates="category")

class FeeCategoryTotal(db.Model):
    """Montant total d'une catégorie pour un niveau et une année scolaire."""

    __tablename__ = "fee_category_totals"
    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_fee_category_total_positive"),
        UniqueConstraint(
            "establishment_id", "school_year_id", "category_id", "academic_level",
            name="uq_fee_category_total_scope",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = db.Column(Integer, ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    # « * » désigne une configuration applicable à tous les niveaux.
    academic_level = db.Column(String(80), nullable=False, default="*", server_default="*")
    total_amount = db.Column(Numeric(12, 2), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    category = db.relationship("FinanceCategory", back_populates="level_totals")
    school_year = db.relationship("SchoolYear")

class FeeSchedule(db.Model):
    """Rubrique de frais applicable à un niveau ou à tous les niveaux pour une année."""

    __tablename__ = "fee_schedules"
    __table_args__ = (
        CheckConstraint("amount_due > 0", name="ck_fee_schedule_amount_positive"),
        UniqueConstraint("establishment_id", "school_year_id", "category_id", "name", "academic_level", name="uq_fee_schedule_scope_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = db.Column(Integer, ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    name = db.Column(String(120), nullable=False)
    academic_level = db.Column(String(80), nullable=True, index=True)
    amount_due = db.Column(Numeric(12, 2), nullable=False)
    due_date = db.Column(Date, nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True, server_default="1")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    category = db.relationship("FinanceCategory", back_populates="schedules")
    school_year = db.relationship("SchoolYear")
    payments = db.relationship("StudentPayment", back_populates="fee_schedule")

class StudentPaymentReceipt(db.Model):
    """En-tête d'un reçu pouvant regrouper plusieurs lignes de paiement."""

    __tablename__ = "student_payment_receipts"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    receipt_number = db.Column(String(40), nullable=True, unique=True)
    payment_date = db.Column(Date, nullable=False, index=True)
    payment_method = db.Column(String(30), nullable=False, default="Espèces", server_default="Espèces")
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    recorded_by = db.relationship("User")
    payments = db.relationship("StudentPayment", back_populates="receipt", order_by="StudentPayment.id")

class StudentPayment(db.Model):
    """Ligne de paiement associée à un élève, une rubrique et un reçu commun."""

    __tablename__ = "student_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_student_payment_amount_positive"),
        UniqueConstraint("receipt_number", name="uq_student_payment_receipt"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    fee_schedule_id = db.Column(Integer, ForeignKey("fee_schedules.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = db.Column(Numeric(12, 2), nullable=False)
    payment_method = db.Column(String(30), nullable=False, default="Espèces", server_default="Espèces")
    payment_date = db.Column(Date, nullable=False, index=True)
    receipt_number = db.Column(String(40), nullable=False)
    receipt_id = db.Column(
        Integer,
        ForeignKey("student_payment_receipts.id", ondelete="RESTRICT", name="fk_student_payments_receipt_id"),
        nullable=True,
        index=True,
    )
    fee_category_name_snapshot = db.Column(String(100), nullable=False)
    fee_name_snapshot = db.Column(String(120), nullable=False)
    amount_due_snapshot = db.Column(Numeric(12, 2), nullable=False)
    due_date = db.Column(Date, nullable=True)
    notes = db.Column(String(255), nullable=True)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    fee_schedule = db.relationship("FeeSchedule", back_populates="payments")
    recorded_by = db.relationship("User")
    receipt = db.relationship("StudentPaymentReceipt", back_populates="payments")

class BackupRecord(db.Model):
    """Registre des sauvegardes créées et vérifiées (§14 CdC)."""

    __tablename__ = "backup_records"

    id = db.Column(Integer, primary_key=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive, index=True)
    filename = db.Column(String(255), nullable=False)
    file_path = db.Column(String(500), nullable=False)
    size_bytes = db.Column(Integer, nullable=False)
    sha256_hash = db.Column(String(64), nullable=False)
    trigger_type = db.Column(String(30), nullable=False, default="MANUAL")
    integrity_verified = db.Column(Boolean, nullable=False, default=True)
    app_version = db.Column(String(32), nullable=False)
    schema_version = db.Column(String(32), nullable=False)
    created_by_username = db.Column(String(64), nullable=False, default="système")
    notes = db.Column(String(255), nullable=True)

__all__ = ['AccountingEntry', 'FinanceCategory', 'FeeCategoryTotal', 'FeeSchedule', 'StudentPaymentReceipt', 'StudentPayment', 'BackupRecord']
