"""Modules opérationnels complémentaires régis par RBAC : Portail Parent, Suivi Absences et Comptabilité."""

from __future__ import annotations

import base64
import csv
import io
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
import qrcode
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    AccountingEntry,
    ClassEnrollment,
    EstablishmentSettings,
    EvaluationPeriod,
    FeeCategoryTotal,
    FeeSchedule,
    FinanceCategory,
    StudentPayment,
    FamilySmsGatewayConfig,
    FamilySmsOutbox,
    FamilySmsPreference,
    ParentStudentLink,
    SchoolYear,
    Student,
    StudentAbsenceRecord,
    StudentPaymentReceipt,
    Subject,
    User,
    utcnow_naive,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_current_establishment_id,
    get_parent_linked_student_ids,
    get_user_accessible_establishment_ids,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_view_class,
    user_can_view_enrollment,
    user_can_view_subject,
)
from yelen_notes.services.finance_service import (
    ALL_ACADEMIC_LEVELS,
    FinanceValidationError,
    allocated_amount_for_fee_total,
    applicable_fee_schedules,
    ensure_default_finance_categories,
    is_financially_blocked,
    record_student_payment,
    remaining_for_schedule,
    total_paid_for_schedule,
    normalize_fee_level,
    schooling_balance_for_enrollment,
)
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_period_class_results,
)
from yelen_notes.services.pdf_service import (
    generate_annual_bulletins_pdf,
    generate_debtor_register_pdf,
    generate_payment_reminders_pdf,
    generate_non_debtor_certificate_pdf,
    generate_school_enrollment_certificate_pdf,
    generate_periodic_bulletins_pdf,
    generate_school_life_register_pdf,
)
from yelen_notes.services.license_feature_service import feature_for_endpoint, is_feature_enabled
from yelen_notes.services.family_sms_service import (
    FamilySmsError,
    SMS_ABSENCE,
    SMS_CANCELLED,
    SMS_PENDING_REVIEW,
    SMS_SENDING,
    SMS_SUBMITTED,
    SMS_FAILED,
    SMS_UNKNOWN,
    SMS_RESULTS,
    SMS_SOURCE_PARENT,
    SMS_SOURCE_SCHOOL,
    cancel_pending_for_link,
    enqueue_for_student,
    normalize_phone_number,
)
from yelen_notes.services.smsgate_local_service import (
    SmsGateEndpoint,
    SmsGateError,
    SmsGateOutcomeUnknown,
    SmsGateRejected,
    check_smsgate_health,
    decrypt_smsgate_password,
    encrypt_smsgate_password,
    normalize_smsgate_base_url,
    send_smsgate_sms,
)

operations_bp = Blueprint("operations", __name__)


def _normalized_class_cycle(academic_class: AcademicClass | None) -> str:
    if academic_class is None:
        return ""
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    return " ".join(
        unicodedata.normalize("NFKD", cycle_name)
        .encode("ascii", "ignore")
        .decode("ascii")
        .casefold()
        .replace("-", " ")
        .replace("_", " ")
        .split()
    )


def _is_secondary_class(academic_class: AcademicClass | None) -> bool:
    cycle = _normalized_class_cycle(academic_class)
    return "secondaire" in cycle or "secondary" in cycle


def _is_primary_class(academic_class: AcademicClass | None) -> bool:
    cycle_words = set(_normalized_class_cycle(academic_class).split())
    return bool(cycle_words & {"primaire", "primary"}) and "post" not in cycle_words


def _require_network_finance_license() -> None:
    feature_code = feature_for_endpoint(request.endpoint)
    if not is_feature_enabled("accounting") or (
        feature_code and not is_feature_enabled(feature_code)
    ):
        abort(403)


def _load_smsgate_endpoint(establishment_id: int) -> SmsGateEndpoint:
    config = FamilySmsGatewayConfig.query.filter_by(establishment_id=establishment_id).first()
    if config is None:
        raise SmsGateError("Aucun serveur local SMSGate n'est configuré pour cet établissement.")
    password = decrypt_smsgate_password(config.password_ciphertext, current_app.config["SECRET_KEY"])
    return SmsGateEndpoint(config.base_url, config.username, password)


def _call_legacy_operations_binding(name: str, *args, **kwargs):
    """Look up a replaceable operation dependency through the historical facade."""
    from yelen_notes.blueprints import operations as operations_facade

    return getattr(operations_facade, name)(*args, **kwargs)


def require_network_finance_license_for_route() -> None:
    """Resolve the legacy facade guard at request time for test and extension compatibility."""
    _call_legacy_operations_binding("_require_network_finance_license")


def check_smsgate_health_for_route(*args, **kwargs):
    """Honor integrations and tests that replace the function on the old facade."""
    return _call_legacy_operations_binding("check_smsgate_health", *args, **kwargs)


def send_smsgate_sms_for_route(*args, **kwargs):
    """Honor integrations and tests that replace the function on the old facade."""
    return _call_legacy_operations_binding("send_smsgate_sms", *args, **kwargs)
