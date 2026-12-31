"""État annuel des effectifs par statut d'élève."""

from __future__ import annotations

import io

from flask import abort, render_template, request, send_file
from flask_login import current_user

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.blueprints.students_context import students_bp
from yelen_notes.extensions import db
from yelen_notes.models import EstablishmentSettings
from yelen_notes.security import (
    get_accessible_classes_query,
    get_accessible_years_query,
    has_permission,
    is_strictly_scoped_parent,
    permission_required,
    record_audit_log,
)
from yelen_notes.services.student_status_report_service import (
    build_student_status_report,
    export_student_status_report_to_excel,
)


EXCEL_MIMETYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _student_status_report_context():
    if is_strictly_scoped_parent(current_user):
        abort(403)

    years = get_accessible_years_query(current_user).all()
    requested_year_id = request.args.get("year_id", type=int)
    if requested_year_id is not None:
        selected_year = next((year for year in years if year.id == requested_year_id), None)
        if selected_year is None:
            abort(403)
    else:
        active_year = get_selected_school_year()
        selected_year = next(
            (year for year in years if active_year and year.id == active_year.id),
            years[0] if years else None,
        )

    classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    report = build_student_status_report(selected_year, classes) if selected_year else None
    settings = EstablishmentSettings.get_singleton()
    return years, selected_year, classes, report, settings


@students_bp.route("/eleves/etat-par-statut")
@permission_required("students.view", module="students")
def student_status_report():
    """Affiche l'état des effectifs par statut, classe, genre et année scolaire."""
    years, selected_year, classes, report, settings = _student_status_report_context()
    return render_template(
        "students/status_report.html",
        years=years,
        selected_year=selected_year,
        classes=classes,
        report=report,
        settings=settings,
        can_export=has_permission(current_user, "students.export"),
    )


@students_bp.route("/eleves/etat-par-statut/excel")
@permission_required("students.export", module="students")
def student_status_report_excel():
    """Télécharge le détail par classe et la synthèse annuelle au format Excel."""
    _years, selected_year, _classes, report, settings = _student_status_report_context()
    if selected_year is None or report is None:
        abort(404)
    content = export_student_status_report_to_excel(report, settings.school_name or "")
    record_audit_log(
        "STUDENT_STATUS_REPORT_EXPORTED",
        f"Export Excel de l'état par statut d'élève pour l'année {selected_year.label}",
        module="students",
        commit=True,
    )
    safe_year = "".join(char if char.isalnum() or char in "-_" else "_" for char in selected_year.label)
    return send_file(
        io.BytesIO(content),
        mimetype=EXCEL_MIMETYPE,
        as_attachment=True,
        download_name=f"etat_par_statut_{safe_year}.xlsx",
    )
