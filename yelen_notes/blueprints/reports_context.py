"""Relevés de notes, classements par ordre de mérite et bulletins PDF périodiques & annuels (§10, §11, §12 CdC)."""

from __future__ import annotations

import io
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user, login_required

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.blueprints.licensing import super_admin_only
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    STATUS_OUVERTE,
    AcademicClass,
    AuditLog,
    EstablishmentSettings,
    EvaluationPeriod,
    SchoolYear,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_accessible_years_query,
    has_permission,
    is_super_admin,
    is_strictly_scoped_parent,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_view_class,
)
from yelen_notes.services.finance_service import is_financially_blocked
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_end_of_year_proposition_report,
    compute_period_class_results,
    compute_synoptic_period_report,
    format_compact_decimal_fr,
    format_decimal_fr,
)
from yelen_notes.services.excel_service import (
    export_annual_ranking_to_excel,
    export_end_of_year_proposition_to_excel,
    export_period_ranking_to_excel,
    export_period_releve_to_excel,
    export_synoptic_period_to_excel,
)
from yelen_notes.services.pdf_service import (
    generate_annual_bulletins_pdf,
    generate_end_of_year_proposition_pdf,
    generate_merit_ranking_pdf,
    generate_period_releve_pdf,
    generate_periodic_bulletins_pdf,
    generate_synoptic_period_pdf,
)
from yelen_notes.services.bulletin_signature_service import (
    BulletinSignatureError,
    export_bulletin_public_key,
    verify_bulletin_pdf,
)
from yelen_notes.services.speech_service import (
    MAX_BULLETIN_AUDIO_CHARS,
    SpeechSynthesisError,
    synthesize_french_bulletin_audio,
)
from yelen_notes.services.family_sms_service import SMS_RESULTS, enqueue_for_student

reports_bp = Blueprint("reports", __name__)


def _select_context():
    selected_year = get_selected_school_year()
    classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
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
        open_p = [p for p in periods if p.status == STATUS_OUVERTE]
        selected_period = open_p[0] if open_p else periods[0]

    return selected_year, classes, periods, selected_class, selected_period


def _archive_document(folder: Path, filename: str, content: bytes) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_bytes(content)
    except OSError:
        pass


def synthesize_french_bulletin_audio_for_route(*args, **kwargs):
    """Honor replacements made through the legacy reports module."""
    from yelen_notes.blueprints.reports import synthesize_french_bulletin_audio

    return synthesize_french_bulletin_audio(*args, **kwargs)
