"""Modèles ORM — domaine academics."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

class EducationalCycle(db.Model):
    """Cycle d'enseignement normalisé et propre à un établissement."""

    __tablename__ = "educational_cycles"
    __table_args__ = (UniqueConstraint("establishment_id", "name", name="uq_educational_cycle_establishment_name"),)

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(80), nullable=False)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment")
    levels = db.relationship("EducationalLevel", back_populates="cycle", cascade="all, delete-orphan", order_by="EducationalLevel.name")
    classes = db.relationship("AcademicClass", back_populates="educational_cycle")
    subjects = db.relationship("Subject", back_populates="educational_cycle")
    titular_links = db.relationship("TitulaireCycle", back_populates="cycle", cascade="all, delete-orphan")
    director = db.relationship("CycleDirector", back_populates="cycle", uselist=False, cascade="all, delete-orphan")

class EducationalLevel(db.Model):
    """Niveau pédagogique rattaché à un cycle d'enseignement."""

    __tablename__ = "educational_levels"
    __table_args__ = (UniqueConstraint("cycle_id", "name", name="uq_educational_level_cycle_name"),)

    id = db.Column(Integer, primary_key=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(80), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    cycle = db.relationship("EducationalCycle", back_populates="levels")
    subjects = db.relationship("Subject", back_populates="educational_level")

class CycleDirector(db.Model):
    """Responsable d'établissement désigné pour un cycle."""

    __tablename__ = "cycle_directors"

    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), primary_key=True)
    title = db.Column(String(100), nullable=False)
    full_name = db.Column(String(150), nullable=False)
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    cycle = db.relationship("EducationalCycle", back_populates="director")
    user = db.relationship("User", foreign_keys=[user_id])

class Titulaire(db.Model):
    """Titulaire identifié, avec son sexe et les cycles d'enseignement auxquels il est lié."""

    __tablename__ = "titulars"
    __table_args__ = (
        CheckConstraint("sex IN ('H', 'F')", name="ck_titulars_sex"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name = db.Column(String(150), nullable=False)
    sex = db.Column(String(1), nullable=False)
    cycle_names_json = db.Column(Text, nullable=False, default="[]")
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)
    is_class_titular = db.Column(Boolean, nullable=False, default=False, server_default="0")
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment")
    user = db.relationship("User", foreign_keys=[user_id])
    cycle_links = db.relationship("TitulaireCycle", back_populates="titulaire", cascade="all, delete-orphan")

    @property
    def cycles(self) -> list[EducationalCycle]:
        return [link.cycle for link in self.cycle_links if link.cycle is not None]

class TitulaireCycle(db.Model):
    """Association relationnelle N–N entre titulaires et cycles."""

    __tablename__ = "titulaire_cycles"
    __table_args__ = (UniqueConstraint("titulaire_id", "cycle_id", name="uq_titulaire_cycle"),)

    id = db.Column(Integer, primary_key=True)
    titulaire_id = db.Column(Integer, ForeignKey("titulars.id", ondelete="CASCADE"), nullable=False, index=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), nullable=False, index=True)

    titulaire = db.relationship("Titulaire", back_populates="cycle_links")
    cycle = db.relationship("EducationalCycle", back_populates="titular_links")

class SchoolYear(db.Model):
    """Année scolaire (§4.1 CdC)."""

    __tablename__ = "school_years"
    __table_args__ = (
        CheckConstraint(
            "status IN ('BROUILLON', 'OUVERTE', 'CLOTUREE')",
            name="ck_school_years_status",
        ),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR start_date <= end_date",
            name="ck_school_years_dates",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    label = db.Column(String(32), unique=True, nullable=False)
    start_date = db.Column(Date, nullable=True)
    end_date = db.Column(Date, nullable=True)
    age_reference_date = db.Column(Date, nullable=False)
    status = db.Column(String(20), nullable=False, default=STATUS_OUVERTE)
    default_director_name = db.Column(String(150), nullable=True)
    default_director_title = db.Column(String(100), nullable=False, default="Le Directeur")
    closed_at = db.Column(DateTime, nullable=True)
    closed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    classes = db.relationship(
        "AcademicClass",
        back_populates="school_year",
        order_by="AcademicClass.display_order, AcademicClass.name",
    )
    periods = db.relationship(
        "EvaluationPeriod",
        back_populates="school_year",
        order_by="EvaluationPeriod.display_order",
    )
    policies = db.relationship(
        "CalculationPolicy",
        back_populates="school_year",
        cascade="all, delete-orphan",
    )

    @property
    def is_closed(self) -> bool:
        return self.status == STATUS_CLOTUREE

class AcademicClass(db.Model):
    """Classe rattachée à une année scolaire avec historisation direction/titulaire (§3.2, §4.2 CdC)."""

    __tablename__ = "academic_classes"
    __table_args__ = (
        UniqueConstraint("school_year_id", "name", name="uq_academic_class_year_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(60), nullable=False)
    cycle_name = db.Column(String(80), nullable=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="RESTRICT"), nullable=True, index=True)
    level_label = db.Column(String(30), nullable=True)
    director_name = db.Column(String(150), nullable=False)
    director_title = db.Column(String(100), nullable=False, default="Le Directeur")
    titulaire_name = db.Column(String(150), nullable=False)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="classes")
    educational_cycle = db.relationship("EducationalCycle", back_populates="classes")
    subjects = db.relationship(
        "Subject",
        back_populates="academic_class",
        order_by="Subject.display_order, Subject.name",
    )
    enrollments = db.relationship(
        "ClassEnrollment",
        back_populates="academic_class",
        order_by="ClassEnrollment.roll_number",
    )
    teacher_assignments = db.relationship(
        "TeacherClassAssignment",
        back_populates="academic_class",
        cascade="all, delete-orphan",
    )
    timetable_entries = db.relationship("TimetableEntry", back_populates="academic_class")
    policy_override = db.relationship(
        "CalculationPolicy",
        back_populates="academic_class",
        uselist=False,
    )

class TeacherClassAssignment(db.Model):
    """Affectation d'un compte enseignant à une classe donnée (§2 CdC)."""

    __tablename__ = "teacher_class_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "class_id", name="uq_teacher_class_assignment"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    can_edit_grades = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    user = db.relationship("User", back_populates="class_assignments")
    academic_class = db.relationship("AcademicClass", back_populates="teacher_assignments")

class TimetableEntry(db.Model):
    """Cours et activités hebdomadaires planifiés pour une classe."""

    __tablename__ = "timetable_entries"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 5", name="ck_timetable_weekday"),
        CheckConstraint("start_time < end_time", name="ck_timetable_time_order"),
        Index("ix_timetable_year_class_day", "school_year_id", "class_id", "weekday", "start_time"),
        Index("ix_timetable_year_teacher_day", "school_year_id", "teacher_id", "weekday", "start_time"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="RESTRICT"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True)
    teacher_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    weekday = db.Column(Integer, nullable=False)
    start_time = db.Column(Time, nullable=False)
    end_time = db.Column(Time, nullable=False)
    activity = db.Column(String(120), nullable=False)
    room = db.Column(String(80), nullable=False, default="")
    notes = db.Column(String(240), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear")
    academic_class = db.relationship("AcademicClass", back_populates="timetable_entries")
    subject = db.relationship("Subject")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])

class MultigradePlan(db.Model):
    """Planning journalier de rotations pour plusieurs classes/niveaux réunis."""

    __tablename__ = "multigrade_plans"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="RESTRICT"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    title = db.Column(String(140), nullable=False)
    plan_date = db.Column(Date, nullable=False, index=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear")
    creator = db.relationship("User")
    class_links = db.relationship("MultigradePlanClass", back_populates="plan", cascade="all, delete-orphan", order_by="MultigradePlanClass.display_order")
    sessions = db.relationship("MultigradePlanSession", back_populates="plan", cascade="all, delete-orphan", order_by="MultigradePlanSession.display_order")

class MultigradePlanClass(db.Model):
    """Niveau/classe participant au plan multigrade."""

    __tablename__ = "multigrade_plan_classes"
    __table_args__ = (UniqueConstraint("plan_id", "class_id", name="uq_multigrade_plan_class"),)

    id = db.Column(Integer, primary_key=True)
    plan_id = db.Column(Integer, ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    display_order = db.Column(Integer, nullable=False, default=1)

    plan = db.relationship("MultigradePlan", back_populates="class_links")
    academic_class = db.relationship("AcademicClass")

class MultigradePlanSession(db.Model):
    """Bloc horaire commun, avec temps guidé par l'enseignant et activités différenciées."""

    __tablename__ = "multigrade_plan_sessions"
    __table_args__ = (
        UniqueConstraint("plan_id", "display_order", name="uq_multigrade_session_order"),
        CheckConstraint("start_time < end_time", name="ck_multigrade_session_time_order"),
    )

    id = db.Column(Integer, primary_key=True)
    plan_id = db.Column(Integer, ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    display_order = db.Column(Integer, nullable=False)
    start_time = db.Column(String(5), nullable=False)
    end_time = db.Column(String(5), nullable=False)
    subject = db.Column(String(100), nullable=False)
    shared_activity = db.Column(Text, nullable=True)
    teacher_focus_class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="SET NULL"), nullable=True)
    teacher_activity = db.Column(Text, nullable=True)

    plan = db.relationship("MultigradePlan", back_populates="sessions")
    teacher_focus_class = db.relationship("AcademicClass")
    group_activities = db.relationship("MultigradeGroupActivity", back_populates="session", cascade="all, delete-orphan", order_by="MultigradeGroupActivity.id")

class MultigradeGroupActivity(db.Model):
    """Tâche adaptée à une classe pendant un bloc multigrade."""

    __tablename__ = "multigrade_group_activities"
    __table_args__ = (UniqueConstraint("session_id", "class_id", name="uq_multigrade_activity_group"),)

    id = db.Column(Integer, primary_key=True)
    session_id = db.Column(Integer, ForeignKey("multigrade_plan_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    activity = db.Column(Text, nullable=False)

    session = db.relationship("MultigradePlanSession", back_populates="group_activities")
    academic_class = db.relationship("AcademicClass")

class EvaluationPeriod(db.Model):
    """Période d'évaluation configurable (§4.3 CdC)."""

    __tablename__ = "evaluation_periods"
    __table_args__ = (
        UniqueConstraint("school_year_id", "name", name="uq_period_year_name"),
        UniqueConstraint("school_year_id", "display_order", name="uq_period_year_order"),
        CheckConstraint(
            "status IN ('BROUILLON', 'OUVERTE', 'CLOTUREE')",
            name="ck_periods_status",
        ),
        CheckConstraint("annual_weight > 0", name="ck_periods_weight_positive"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR start_date <= end_date",
            name="ck_periods_dates",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(100), nullable=False)
    short_code = db.Column(String(20), nullable=False)
    display_order = db.Column(Integer, nullable=False)
    annual_weight = db.Column(Numeric(8, 3), nullable=False, default=Decimal("1.000"))
    start_date = db.Column(Date, nullable=True)
    end_date = db.Column(Date, nullable=True)
    status = db.Column(String(20), nullable=False, default=STATUS_BROUILLON)
    closed_at = db.Column(DateTime, nullable=True)
    closed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="periods")

    @property
    def is_open_for_entry(self) -> bool:
        return self.status == STATUS_OUVERTE and not self.school_year.is_closed

class CalculationPolicy(db.Model):
    """Politique de calcul et d'arrondi rattachée à une année, un cycle ou une classe (§9.3 CdC)."""

    __tablename__ = "calculation_policies"
    __table_args__ = (
        UniqueConstraint("school_year_id", "class_id", name="uq_policy_year_class"),
        UniqueConstraint("school_year_id", "cycle_id", name="uq_policy_year_cycle"),
        CheckConstraint("general_average_scale > 0", name="ck_policy_scale_positive"),
        CheckConstraint("decimal_places >= 0 AND decimal_places <= 4", name="ck_policy_decimals"),
        CheckConstraint(
            "rounding_mode IN ('ROUND_HALF_UP', 'ROUND_HALF_EVEN', 'ROUND_DOWN')",
            name="ck_policy_rounding",
        ),
        CheckConstraint(
            "absence_policy IN ('ZERO', 'NEUTRALIZE', 'UNRANKED')",
            name="ck_policy_absence",
        ),
        CheckConstraint(
            "tie_breaking_mode IN ('COMPETITION', 'DENSE')",
            name="ck_policy_tie_breaking",
        ),
        CheckConstraint(
            "annual_average_mode IN ('SIMPLE', 'WEIGHTED')",
            name="ck_policy_annual_mode",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    cycle_id = db.Column(
        Integer,
        ForeignKey("educational_cycles.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    general_average_scale = db.Column(Numeric(8, 2), nullable=False)
    decimal_places = db.Column(Integer, nullable=False, default=2)
    rounding_mode = db.Column(String(25), nullable=False, default=ROUNDING_HALF_UP)
    absence_policy = db.Column(String(25), nullable=False, default=ABSENCE_ZERO)
    tie_breaking_mode = db.Column(String(25), nullable=False, default=TIE_COMPETITION)
    annual_average_mode = db.Column(String(25), nullable=False, default=ANNUAL_SIMPLE)
    annual_require_all_periods = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="policies")
    academic_class = db.relationship("AcademicClass", back_populates="policy_override")
    educational_cycle = db.relationship("EducationalCycle")
    scale_items = db.relationship(
        "GradingScaleItem",
        back_populates="policy",
        cascade="all, delete-orphan",
        order_by="GradingScaleItem.display_order, GradingScaleItem.min_score",
    )

class GradingScaleItem(db.Model):
    """Intervalle de la grille des appréciations (§6 CdC)."""

    __tablename__ = "grading_scale_items"
    __table_args__ = (
        CheckConstraint("min_score >= 0 AND max_score > min_score", name="ck_scale_bounds"),
    )

    id = db.Column(Integer, primary_key=True)
    policy_id = db.Column(
        Integer,
        ForeignKey("calculation_policies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    min_score = db.Column(Numeric(8, 3), nullable=False)
    max_score = db.Column(Numeric(8, 3), nullable=False)
    appreciation = db.Column(String(100), nullable=False)
    is_last_interval = db.Column(Boolean, nullable=False, default=False)
    display_order = db.Column(Integer, nullable=False, default=1)

    policy = db.relationship("CalculationPolicy", back_populates="scale_items")

class Subject(db.Model):
    """Matière ou élément d'évaluation configuré pour une classe (§5 CdC)."""

    __tablename__ = "subjects"
    __table_args__ = (
        UniqueConstraint("class_id", "name", name="uq_subject_class_name"),
        CheckConstraint("coefficient > 0", name="ck_subject_coef_positive"),
        CheckConstraint("min_score >= 0", name="ck_subject_min_non_negative"),
        CheckConstraint("max_score > min_score", name="ck_subject_max_gt_min"),
        CheckConstraint("reference_scale > 0", name="ck_subject_scale_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(120), nullable=False)
    short_label = db.Column(String(30), nullable=True)
    cycle_name = db.Column(String(80), nullable=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="RESTRICT"), nullable=True, index=True)
    level_label = db.Column(String(80), nullable=True)
    level_id = db.Column(Integer, ForeignKey("educational_levels.id", ondelete="RESTRICT"), nullable=True, index=True)
    teacher_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    titulaire_id = db.Column(Integer, ForeignKey("titulars.id", ondelete="SET NULL"), nullable=True, index=True)
    coefficient = db.Column(Numeric(8, 3), nullable=False, default=Decimal("1.000"))
    min_score = db.Column(Numeric(8, 3), nullable=False, default=Decimal("0.000"))
    max_score = db.Column(Numeric(8, 3), nullable=False)
    reference_scale = db.Column(Numeric(8, 3), nullable=False)
    include_in_average = db.Column(Boolean, nullable=False, default=True)
    allow_exemption = db.Column(Boolean, nullable=False, default=True)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass", back_populates="subjects")
    educational_cycle = db.relationship("EducationalCycle", back_populates="subjects")
    educational_level = db.relationship("EducationalLevel", back_populates="subjects")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    titulaire = db.relationship("Titulaire", foreign_keys=[titulaire_id])

class CurriculumCoverageEntry(db.Model):
    """Suivi local des notions abordées pour une matière et une classe."""

    __tablename__ = "curriculum_coverage_entries"
    __table_args__ = (
        UniqueConstraint("class_id", "subject_id", "topic", name="uq_curriculum_coverage_topic"),
        CheckConstraint(
            "status IN ('NOT_TAUGHT', 'COVERED', 'TO_REVIEW')",
            name="ck_curriculum_coverage_status",
        ),
        Index("ix_curriculum_coverage_class_subject", "class_id", "subject_id"),
    )

    id = db.Column(Integer, primary_key=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject_id = db.Column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    topic = db.Column(String(160), nullable=False)
    status = db.Column(String(20), nullable=False, default="NOT_TAUGHT")
    last_taught_on = db.Column(Date, nullable=True)
    note = db.Column(String(240), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    updated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass")
    subject = db.relationship("Subject")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])

class PedagogicalVisit(db.Model):
    """Carnet partagé de visites d'accompagnement, sans données nominatives d'élèves."""

    __tablename__ = "pedagogical_visits"
    __table_args__ = (
        CheckConstraint(
            "follow_up_status IN ('TO_FOLLOW', 'IN_PROGRESS', 'COMPLETED')",
            name="ck_pedagogical_visit_follow_up_status",
        ),
        Index("ix_pedagogical_visit_class_date", "class_id", "visit_date"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer, ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    class_id = db.Column(
        Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    visit_date = db.Column(Date, nullable=False, index=True)
    purpose = db.Column(String(160), nullable=False)
    discussion = db.Column(Text, nullable=False)
    agreed_actions = db.Column(Text, nullable=False)
    follow_up_date = db.Column(Date, nullable=True)
    follow_up_status = db.Column(String(20), nullable=False, default="TO_FOLLOW")
    follow_up_note = db.Column(String(1500), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    updated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])

class PedagogicalResource(db.Model):
    """Fichier pédagogique hors ligne, partagé au sein d'un établissement."""

    __tablename__ = "pedagogical_resources"
    __table_args__ = (
        Index("ix_pedagogical_resource_establishment_level", "establishment_id", "educational_level"),
        Index("ix_pedagogical_resource_establishment_subject", "establishment_id", "subject"),
        UniqueConstraint("storage_key", name="uq_pedagogical_resources_storage_key"),
        UniqueConstraint(
            "establishment_id", "sha256", "title",
            name="uq_pedagogical_resource_content_title",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(String(160), nullable=False)
    description = db.Column(String(500), nullable=False, default="")
    educational_level = db.Column(String(80), nullable=False)
    subject = db.Column(String(100), nullable=False)
    notion = db.Column(String(160), nullable=False, default="")
    storage_key = db.Column(String(64), nullable=False)
    original_filename = db.Column(String(255), nullable=False)
    file_extension = db.Column(String(10), nullable=False)
    media_type = db.Column(String(120), nullable=False)
    file_size = db.Column(Integer, nullable=False)
    sha256 = db.Column(String(64), nullable=False, index=True)
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    establishment = db.relationship("Establishment")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

__all__ = ['EducationalCycle', 'EducationalLevel', 'CycleDirector', 'Titulaire', 'TitulaireCycle', 'SchoolYear', 'AcademicClass', 'TeacherClassAssignment', 'TimetableEntry', 'MultigradePlan', 'MultigradePlanClass', 'MultigradePlanSession', 'MultigradeGroupActivity', 'EvaluationPeriod', 'CalculationPolicy', 'GradingScaleItem', 'Subject', 'CurriculumCoverageEntry', 'PedagogicalVisit', 'PedagogicalResource']
