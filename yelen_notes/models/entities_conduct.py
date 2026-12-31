"""Configuration et journal de conduite scolaire par période."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403


class ConductPeriodPolicy(db.Model):
    """Barème et validateurs applicables à une période d'évaluation."""

    __tablename__ = "conduct_period_policies"
    __table_args__ = (
        UniqueConstraint("period_id", name="uq_conduct_policy_period"),
        CheckConstraint("minimum_score <= initial_score", name="ck_conduct_min_initial"),
        CheckConstraint("initial_score <= maximum_score", name="ck_conduct_initial_max"),
        CheckConstraint("minimum_score >= 0", name="ck_conduct_min_nonnegative"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id = db.Column(Integer, ForeignKey("evaluation_periods.id", ondelete="CASCADE"), nullable=False, index=True)
    initial_score = db.Column(Numeric(6, 2), nullable=False, default=20)
    minimum_score = db.Column(Numeric(6, 2), nullable=False, default=0)
    maximum_score = db.Column(Numeric(6, 2), nullable=False, default=20)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    period = db.relationship("EvaluationPeriod")
    validators = db.relationship("ConductPeriodValidator", back_populates="policy", cascade="all, delete-orphan")


class ConductPeriodValidator(db.Model):
    """Compte autorisé à valider des événements pour une période."""

    __tablename__ = "conduct_period_validators"
    __table_args__ = (UniqueConstraint("policy_id", "user_id", name="uq_conduct_validator"),)

    id = db.Column(Integer, primary_key=True)
    policy_id = db.Column(Integer, ForeignKey("conduct_period_policies.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    policy = db.relationship("ConductPeriodPolicy", back_populates="validators")
    user = db.relationship("User")


class ConductCategory(db.Model):
    """Motif configurable de retenue ou de bonification."""

    __tablename__ = "conduct_categories"
    __table_args__ = (
        UniqueConstraint("establishment_id", "label", name="uq_conduct_category_label"),
        CheckConstraint("points > 0", name="ck_conduct_category_points_positive"),
        CheckConstraint("kind IN ('PENALTY', 'BONUS')", name="ck_conduct_category_kind"),
        CheckConstraint("source_type IN ('MANUAL', 'ABSENCE', 'RETARD', 'BEHAVIOR')", name="ck_conduct_category_source"),
        CheckConstraint("justification_filter IN ('ANY', 'JUSTIFIED', 'UNJUSTIFIED')", name="ck_conduct_justification_filter"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(String(100), nullable=False)
    kind = db.Column(String(12), nullable=False)
    points = db.Column(Numeric(6, 2), nullable=False)
    source_type = db.Column(String(12), nullable=False, default="MANUAL")
    justification_filter = db.Column(String(12), nullable=False, default="ANY")
    active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)


class StudentConductEvent(db.Model):
    """Événement de conduite soumis à validation et historisé."""

    __tablename__ = "student_conduct_events"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'APPROVED', 'REJECTED')", name="ck_conduct_event_status"),
        CheckConstraint("kind_snapshot IN ('PENALTY', 'BONUS')", name="ck_conduct_event_kind_snapshot"),
        CheckConstraint("council_status IN ('NONE', 'REFERRED', 'DECIDED')", name="ck_conduct_council_status"),
        Index("ix_conduct_enrollment_period", "enrollment_id", "period_id"),
        Index("ix_conduct_period_status", "period_id", "status"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    period_id = db.Column(Integer, ForeignKey("evaluation_periods.id", ondelete="RESTRICT"), nullable=False, index=True)
    category_id = db.Column(Integer, ForeignKey("conduct_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    absence_record_id = db.Column(Integer, ForeignKey("student_absence_records.id", ondelete="SET NULL"), nullable=True, unique=True)
    event_date = db.Column(Date, nullable=False, index=True)
    points_snapshot = db.Column(Numeric(6, 2), nullable=False)
    kind_snapshot = db.Column(String(12), nullable=False)
    description = db.Column(String(500), nullable=True)
    status = db.Column(String(10), nullable=False, default="PENDING", index=True)
    council_status = db.Column(String(10), nullable=False, default="NONE")
    council_decision_note = db.Column(String(500), nullable=True)
    submitted_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    validated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    validated_at = db.Column(DateTime, nullable=True)
    validation_note = db.Column(String(500), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    period = db.relationship("EvaluationPeriod")
    category = db.relationship("ConductCategory")
    absence_record = db.relationship("StudentAbsenceRecord")
    submitted_by = db.relationship("User", foreign_keys=[submitted_by_id])
    validated_by = db.relationship("User", foreign_keys=[validated_by_id])


__all__ = ["ConductPeriodPolicy", "ConductPeriodValidator", "ConductCategory", "StudentConductEvent"]
