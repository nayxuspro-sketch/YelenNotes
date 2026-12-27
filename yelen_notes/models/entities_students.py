"""Modèles ORM — domaine students."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

class Student(db.Model):
    """Identité permanente d'un élève conservée sur plusieurs années scolaires (§7 CdC)."""

    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("sex IN ('M', 'F')", name="ck_student_sex"),
        Index("idx_students_identity", "last_name", "first_names", "birth_date"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    unique_code = db.Column(String(40), unique=True, nullable=False, index=True)
    last_name = db.Column(String(100), nullable=False)
    first_names = db.Column(String(150), nullable=False)
    sex = db.Column(String(1), nullable=False)
    birth_date = db.Column(Date, nullable=False)
    birth_place = db.Column(String(120), nullable=True)
    father_name = db.Column(String(150), nullable=True)
    mother_name = db.Column(String(150), nullable=True)
    emergency_contact_name = db.Column(String(150), nullable=True)
    emergency_contact_phone = db.Column(String(40), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollments = db.relationship(
        "ClassEnrollment",
        back_populates="student",
        order_by="ClassEnrollment.created_at.desc()",
    )
    transferred_histories = db.relationship(
        "StudentTransferRecord",
        back_populates="student",
        order_by="StudentTransferRecord.imported_at.desc()",
    )

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_names}".strip()

    def age_at(self, ref_date: date) -> int:
        """Calcule l'âge exact en années révolues à `ref_date` (§7.1 CdC)."""
        before_birthday = (ref_date.month, ref_date.day) < (
            self.birth_date.month,
            self.birth_date.day,
        )
        return ref_date.year - self.birth_date.year - (1 if before_birthday else 0)

class ClassEnrollment(db.Model):
    """Inscription d'un élève dans une classe pour une année donnée (§7, §7.1 CdC)."""

    __tablename__ = "class_enrollments"
    __table_args__ = (
        UniqueConstraint("class_id", "student_id", name="uq_enrollment_class_student"),
        UniqueConstraint("student_id", "school_year_id", name="uq_enrollment_student_school_year"),
        CheckConstraint("roll_number > 0", name="ck_enrollment_roll_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    student_id = db.Column(
        Integer,
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    roll_number = db.Column(Integer, nullable=False)
    schooling_status = db.Column(String(120), nullable=True)
    repeated_class_detail = db.Column(String(150), nullable=True)
    observations = db.Column(Text, nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True)
    deactivated_at = db.Column(DateTime, nullable=True)
    deactivation_reason = db.Column(String(200), nullable=True)
    annual_decision = db.Column(String(40), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    student = db.relationship("Student", back_populates="enrollments")
    academic_class = db.relationship("AcademicClass", back_populates="enrollments")
    school_year = db.relationship("SchoolYear")
    grades = db.relationship("Grade", back_populates="enrollment")
    period_observations = db.relationship(
        "StudentPeriodObservation",
        back_populates="enrollment",
        cascade="all, delete-orphan",
    )
    student_status_links = db.relationship(
        "EnrollmentStudentStatus",
        back_populates="enrollment",
        cascade="all, delete-orphan",
        order_by="EnrollmentStudentStatus.id",
    )

    @property
    def student_statuses(self):
        return [link.status for link in self.student_status_links]

class StudentStatus(db.Model):
    """Statut personnalisable d'élève, configurable par établissement."""

    __tablename__ = "student_statuses"
    __table_args__ = (
        UniqueConstraint("establishment_id", "label", name="uq_student_status_est_label"),
        CheckConstraint("display_order > 0", name="ck_student_status_order_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(String(60), nullable=False)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    is_schooling_mandatory = db.Column(Boolean, nullable=False, default=False, server_default="0")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment_links = db.relationship("EnrollmentStudentStatus", back_populates="status")

class EnrollmentStudentStatus(db.Model):
    """Association multi-statut entre une inscription scolaire et un statut."""

    __tablename__ = "enrollment_student_statuses"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "status_id", name="uq_enrollment_student_status"),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="CASCADE"), nullable=False, index=True)
    status_id = db.Column(Integer, ForeignKey("student_statuses.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="student_status_links")
    status = db.relationship("StudentStatus", back_populates="enrollment_links")

class Grade(db.Model):
    """Note d'un élève pour une période et une matière (§8, §8.3 CdC)."""

    __tablename__ = "grades"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "period_id", "subject_id", name="uq_grade_cell"),
        CheckConstraint(
            "status IN ('NON_SAISIE', 'NUMERIQUE', 'ABSENT', 'DISPENSE')",
            name="ck_grade_status",
        ),
        CheckConstraint(
            "(status = 'NUMERIQUE' AND numeric_value IS NOT NULL) OR "
            "(status IN ('NON_SAISIE', 'ABSENT', 'DISPENSE') AND numeric_value IS NULL)",
            name="ck_grade_value_consistency",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    period_id = db.Column(
        Integer,
        ForeignKey("evaluation_periods.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject_id = db.Column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status = db.Column(String(15), nullable=False, default=GRADE_NON_SAISIE)
    numeric_value = db.Column(Numeric(8, 3), nullable=True)
    comment = db.Column(String(255), nullable=True)
    version = db.Column(Integer, nullable=False, default=1)
    entered_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="grades")
    period = db.relationship("EvaluationPeriod")
    subject = db.relationship("Subject")
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])
    histories = db.relationship(
        "GradeHistory",
        back_populates="grade",
        cascade="all, delete-orphan",
        order_by="GradeHistory.changed_at.desc()",
    )

class GradeHistory(db.Model):
    """Historique horodaté des saisies et corrections de notes (§8.2 CdC)."""

    __tablename__ = "grade_histories"

    id = db.Column(Integer, primary_key=True)
    grade_id = db.Column(Integer, ForeignKey("grades.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, nullable=False, index=True)
    period_id = db.Column(Integer, nullable=False, index=True)
    subject_id = db.Column(Integer, nullable=False, index=True)
    old_status = db.Column(String(15), nullable=True)
    old_value = db.Column(Numeric(8, 3), nullable=True)
    new_status = db.Column(String(15), nullable=False)
    new_value = db.Column(Numeric(8, 3), nullable=True)
    changed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    changed_by_username = db.Column(String(64), nullable=False)
    changed_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    grade = db.relationship("Grade", back_populates="histories")

class PaperAssessment(db.Model):
    """Évaluation papier à choix multiples préparée pour saisie assistée par photo."""

    __tablename__ = "paper_assessments"
    __table_args__ = (
        CheckConstraint("question_count BETWEEN 5 AND 30", name="ck_paper_assessment_question_count"),
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_paper_assessment_status"),
        Index("ix_paper_assessment_establishment_created", "establishment_id", "created_at"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id = db.Column(Integer, ForeignKey("evaluation_periods.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True)
    title = db.Column(String(120), nullable=False)
    question_count = db.Column(Integer, nullable=False)
    answer_key_json = db.Column(Text, nullable=False)
    status = db.Column(String(12), nullable=False, default="OPEN")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    establishment = db.relationship("Establishment")
    academic_class = db.relationship("AcademicClass")
    period = db.relationship("EvaluationPeriod")
    subject = db.relationship("Subject")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    sheets = db.relationship("PaperAssessmentSheet", back_populates="assessment", cascade="all, delete-orphan")

class PaperAssessmentSheet(db.Model):
    """Copie nominative à QR opaque et résultat photo soumis à validation humaine."""

    __tablename__ = "paper_assessment_sheets"
    __table_args__ = (
        UniqueConstraint("assessment_id", "enrollment_id", name="uq_paper_sheet_assessment_enrollment"),
        UniqueConstraint("token", name="uq_paper_sheet_token"),
        CheckConstraint("status IN ('READY', 'TO_REVIEW', 'CONFIRMED')", name="ck_paper_sheet_status"),
        Index("ix_paper_sheet_enrollment", "enrollment_id"),
    )

    id = db.Column(Integer, primary_key=True)
    assessment_id = db.Column(Integer, ForeignKey("paper_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="CASCADE"), nullable=False)
    token = db.Column(String(32), nullable=False)
    detected_answers_json = db.Column(Text, nullable=True)
    reviewed_answers_json = db.Column(Text, nullable=True)
    confidence_json = db.Column(Text, nullable=True)
    status = db.Column(String(16), nullable=False, default="READY")
    scanned_at = db.Column(DateTime, nullable=True)
    confirmed_at = db.Column(DateTime, nullable=True)
    confirmed_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    assessment = db.relationship("PaperAssessment", back_populates="sheets")
    enrollment = db.relationship("ClassEnrollment")
    confirmed_by = db.relationship("User", foreign_keys=[confirmed_by_id])

class StudentPeriodObservation(db.Model):
    """Observations du titulaire et du directeur sur bulletin périodique ou annuel (§12 CdC)."""

    __tablename__ = "student_period_observations"
    __table_args__ = (
        CheckConstraint("scope IN ('PERIODE', 'ANNUEL')", name="ck_obs_scope"),
        UniqueConstraint("enrollment_id", "period_id", "scope", name="uq_student_obs"),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_id = db.Column(
        Integer,
        ForeignKey("evaluation_periods.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    scope = db.Column(String(15), nullable=False, default="PERIODE")
    teacher_observation = db.Column(Text, nullable=True)
    director_observation = db.Column(Text, nullable=True)
    honors_mention = db.Column(String(100), nullable=True)
    updated_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="period_observations")
    period = db.relationship("EvaluationPeriod")

class StudentAbsenceRecord(db.Model):
    """Suivi des absences, retards et discipline d'un élève (§3.7, §4 RBAC)."""

    __tablename__ = "student_absence_records"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        default=1,
        index=True,
    )
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_date = db.Column(Date, nullable=False, index=True)
    event_type = db.Column(String(30), nullable=False, default="ABSENCE")
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True)
    start_time = db.Column(Time, nullable=True)
    end_time = db.Column(Time, nullable=True)
    justified = db.Column(Boolean, nullable=False, default=False)
    notes = db.Column(String(255), nullable=True)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    subject = db.relationship("Subject")

class StudentTransferRecord(db.Model):
    """Historique scolaire hors ligne importé, conservé en lecture seule et hors des calculs locaux."""

    __tablename__ = "student_transfer_records"
    __table_args__ = (
        UniqueConstraint("transfer_id", name="uq_student_transfer_id"),
        UniqueConstraint("package_sha256", name="uq_student_transfer_package_hash"),
        Index("ix_student_transfer_student_imported", "student_id", "imported_at"),
    )

    id = db.Column(Integer, primary_key=True)
    transfer_id = db.Column(String(36), nullable=False)
    package_sha256 = db.Column(String(64), nullable=False)
    student_id = db.Column(Integer, ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_establishment_code = db.Column(String(50), nullable=False)
    source_establishment_name = db.Column(String(200), nullable=False)
    source_key_fingerprint = db.Column(String(64), nullable=False)
    source_student_code = db.Column(String(40), nullable=False)
    history_json = db.Column(Text, nullable=False)
    family_authorization_confirmed = db.Column(Boolean, nullable=False, default=False)
    imported_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    imported_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    student = db.relationship("Student", back_populates="transferred_histories")
    enrollment = db.relationship("ClassEnrollment")
    imported_by = db.relationship("User")

__all__ = ['Student', 'ClassEnrollment', 'StudentStatus', 'EnrollmentStudentStatus', 'Grade', 'GradeHistory', 'PaperAssessment', 'PaperAssessmentSheet', 'StudentPeriodObservation', 'StudentAbsenceRecord', 'StudentTransferRecord']
