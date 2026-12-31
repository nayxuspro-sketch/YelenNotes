"""Façade de compatibilité pour les modèles ORM, regroupés par domaines.

Les constantes et modèles restent importables depuis ``yelen_notes.models.entities``;
les déclarations de tables sont rangées dans des modules métier dédiés.
"""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

from yelen_notes.models.entities_core import (
    Establishment,
    Role,
    Permission,
    RolePermission,
    UserRole,
    UserPermissionOverride,
    UserEstablishmentScope,
    ParentStudentLink,
    FamilySmsPreference,
    FamilySmsOutbox,
    FamilySmsGatewayConfig,
    User,
    EstablishmentSettings,
)

from yelen_notes.models.entities_academics import (
    EducationalCycle,
    EducationalLevel,
    CycleDirector,
    Titulaire,
    TitulaireCycle,
    SchoolYear,
    AcademicClass,
    TeacherClassAssignment,
    TimetableEntry,
    MultigradePlan,
    MultigradePlanClass,
    MultigradePlanSession,
    MultigradeGroupActivity,
    EvaluationPeriod,
    CalculationPolicy,
    GradingScaleItem,
    Subject,
    CurriculumCoverageEntry,
    PedagogicalVisit,
    PedagogicalResource,
)

from yelen_notes.models.entities_students import (
    Student,
    ClassEnrollment,
    StudentStatus,
    EnrollmentStudentStatus,
    Grade,
    GradeHistory,
    PaperAssessment,
    PaperAssessmentSheet,
    StudentPeriodObservation,
    StudentAbsenceRecord,
    StudentTransferRecord,
)

from yelen_notes.models.entities_conduct import (
    ConductPeriodPolicy,
    ConductPeriodValidator,
    ConductCategory,
    StudentConductEvent,
)

from yelen_notes.models.entities_finance import (
    AccountingEntry,
    FinanceCategory,
    FeeCategoryTotal,
    FeeSchedule,
    StudentPaymentReceipt,
    StudentPayment,
    BackupRecord,
)

from yelen_notes.models.entities_audit import (
    AuditLog,
)

from yelen_notes.models.entities_licensing import (
    LicenseFeatureAvailability,
    IssuedLicense,
)

@event.listens_for(ClassEnrollment, "before_insert")
def _populate_enrollment_school_year(_mapper, connection, enrollment):
    """Keep the year key denormalized for a database-enforced one-enrollment-per-year rule."""
    if enrollment.school_year_id is None and enrollment.class_id is not None:
        enrollment.school_year_id = connection.execute(
            select(AcademicClass.school_year_id).where(AcademicClass.id == enrollment.class_id)
        ).scalar_one_or_none()
