"""Saisie individuelle/collective des notes, autosave AJAX CSRF/409, observations et historique (§8 CdC)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    STATUS_OUVERTE,
    AcademicClass,
    ClassEnrollment,
    CurriculumCoverageEntry,
    EvaluationPeriod,
    EstablishmentSettings,
    Grade,
    GradeHistory,
    PedagogicalResource,
    StudentAbsenceRecord,
    StudentPeriodObservation,
    Subject,
)
from yelen_notes.security import (
    any_permission_required,
    get_accessible_grade_classes_query,
    get_current_establishment_id,
    has_any_permission,
    is_multipostes_network_teacher,
    is_strictly_scoped_parent,
    has_permission,
    is_strictly_scoped_teacher,
    is_subject_limited_teacher_for_class,
    permission_required,
    record_audit_log,
    user_can_edit_grades,
    user_can_view_class,
    user_can_view_grade_class,
    user_can_view_subject,
)
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_period_class_results,
    format_compact_decimal_fr,
)
from yelen_notes.services.finance_service import financially_blocked_enrollment_ids, is_financially_blocked
from yelen_notes.services.grade_service import (
    GradeConflictError,
    GradeValidationError,
    format_grade_raw_input,
    save_student_observation,
    upsert_single_grade,
)
from yelen_notes.services.educational_cycles import cycle_director_for
from yelen_notes.services.offline_class_analysis import analyze_class_period
from yelen_notes.services.pedagogy_service import (
    build_remediation_signals,
    build_subject_progress,
    simulate_remediation_scenario,
)
from yelen_notes.services.pedagogical_library_service import PedagogicalLibraryError, resource_file_path
from yelen_notes.services.remediation_assistant_service import (
    build_remediation_plan,
    match_library_resources,
    normalize_tag,
)

grades_bp = Blueprint("grades", __name__)


def _class_cycle_label(academic_class: AcademicClass | None) -> str:
    if academic_class is None:
        return ""
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    return " ".join((cycle_name or "").casefold().replace("_", " ").replace("-", " ").split())


def _is_primary_class(academic_class: AcademicClass | None) -> bool:
    cycle_label = _class_cycle_label(academic_class)
    return ("primaire" in cycle_label or "primary" in cycle_label) and "post" not in cycle_label.split()


def _is_post_primary_secondary_class(academic_class: AcademicClass | None) -> bool:
    cycle_label = _class_cycle_label(academic_class)
    return ("post" in cycle_label.split() and "primaire" in cycle_label) or "secondaire" in cycle_label or "secondary" in cycle_label


def _resolve_class_and_period():
    selected_year = get_selected_school_year()
    classes = (
        get_accessible_grade_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=selected_year.id)
        .order_by(EvaluationPeriod.display_order)
        .all()
        if selected_year
        else []
    )

    class_id = request.args.get("class_id", type=int) or request.form.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int) or request.form.get("period_id", type=int)

    selected_class = next((c for c in classes if c.id == class_id), None) if class_id else None
    if selected_class is None and classes:
        selected_class = classes[0]

    selected_period = next((p for p in periods if p.id == period_id), None) if period_id else None
    if selected_period is None and periods:
        open_periods = [p for p in periods if p.status == STATUS_OUVERTE]
        selected_period = open_periods[0] if open_periods else periods[0]

    return selected_year, classes, periods, selected_class, selected_period
