"""Gestion des élèves, historique pluriannuel, import/export Excel et passage d'année (§7 CdC)."""

from __future__ import annotations

from datetime import datetime
import io

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    AcademicClass,
    ClassEnrollment,
    Establishment,
    EstablishmentSettings,
    Grade,
    GradeHistory,
    PaperAssessmentSheet,
    SchoolYear,
    Student,
    StudentAbsenceRecord,
    StudentStatus,
    Subject,
)
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_current_establishment_id,
    has_permission,
    is_strictly_scoped_parent,
    is_strictly_scoped_teacher,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_create_enrollment,
    user_can_edit_class_students,
    user_can_view_class,
    user_can_view_enrollment,
)
from yelen_notes.services.excel_service import export_students_to_excel
from yelen_notes.services.finance_service import financially_blocked_enrollment_ids
from yelen_notes.services.license_feature_service import is_feature_enabled
from yelen_notes.services.educational_cycles import available_cycles
from yelen_notes.services.student_card_service import PhotoValidationError, photo_path, store_student_photo
from yelen_notes.services.student_status_service import (
    StudentStatusError,
    ensure_default_student_statuses,
    normalize_student_status_label,
    replace_enrollment_student_statuses,
    validate_student_status_ids,
)
from yelen_notes.services.student_service import (
    StudentValidationError,
    enroll_registered_student,
    register_student_record,
    update_student_record,
    promote_or_repeat_students,
    renumber_class_alphabetically,
    toggle_enrollment_active_state,
    update_student_and_enrollment,
)

students_bp = Blueprint("students", __name__)


def _network_student_data_enabled() -> bool:
    return is_feature_enabled("network_student_data.emergency_contacts")


def _network_student_family_details_enabled() -> bool:
    return is_feature_enabled("network_student_data.family_details")


def _network_student_photos_enabled() -> bool:
    return is_feature_enabled("network_student_data.photos")
