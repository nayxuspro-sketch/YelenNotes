"""Report routes for end of year."""

from __future__ import annotations
from yelen_notes.blueprints.reports_context import *  # noqa: F401,F403
from yelen_notes.blueprints.reports_context import (
    _archive_document,
    _select_context,
)


def _build_proposition_trace_payload(proposition) -> dict:
    """Construit l'empreinte détaillée des résultats ayant servi à établir la Proposition de fin d'année."""
    ac = proposition.academic_class
    ann = proposition.annual_results
    return {
        "school_year": ac.school_year.label,
        "class_id": ac.id,
        "class_name": ac.name,
        "general_scale": format_compact_decimal_fr(ann.general_scale),
        "pass_threshold": format_decimal_fr(proposition.pass_threshold, 2, ann.rounding_mode),
        "annual_mode": ann.annual_mode,
        "total_students": proposition.total_students,
        "passe_count": proposition.passe_count,
        "redouble_count": proposition.redouble_count,
        "undetermined_count": proposition.undetermined_count,
        "period_headers": [s.header_label for s in proposition.period_slots],
        "rows": [
            {
                "order": r.order_number,
                "enrollment_id": r.enrollment.id,
                "student": r.full_name,
                "periods": r.slot_displays,
                "annual_average": r.display_annual_average_2dec,
                "rank": r.display_rank,
                "auto_proposition": r.auto_proposition,
                "validated_decision": r.validated_decision,
            }
            for r in proposition.rows
        ],
    }


@reports_bp.route("/resultats/proposition-fin-annee")
@permission_required("proposition.view", module="proposition")
def end_of_year_proposition():
    """Fiche annuelle « PROPOSITION DE FIN D'ANNÉE » (consultation écran, impression et gestion des décisions)."""
    from datetime import datetime

    requested_year_id = request.args.get("year_id", type=int)
    if requested_year_id is not None:
        yr_obj = db.session.get(SchoolYear, requested_year_id)
        if yr_obj is not None and user_can_access_establishment(current_user, yr_obj.establishment_id):
            session["selected_school_year_id"] = yr_obj.id

    all_years = get_accessible_years_query(current_user).all()
    selected_year, classes, periods, selected_class, _ = _select_context()

    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    has_logo = bool(
        settings.logo_filename and (paths.logos_dir / settings.logo_filename).is_file()
    )

    proposition = None
    trace_logs = []
    can_validate_decisions = False

    if selected_class:
        proposition = compute_end_of_year_proposition_report(selected_class, periods)
        can_validate_decisions = (
            has_permission(current_user, "proposition.validate")
            and not selected_class.school_year.is_closed
        )
        trace_logs = (
            AuditLog.query.filter(
                AuditLog.target_type == "AcademicClass",
                AuditLog.target_id == str(selected_class.id),
                AuditLog.action.in_(
                    [
                        "PROPOSITION_FIN_ANNEE_PDF",
                        "PROPOSITION_FIN_ANNEE_EXCEL",
                        "PROPOSITION_FIN_ANNEE_TRACE",
                        "PROPOSITION_FIN_ANNEE_VALIDATION",
                    ]
                ),
            )
            .order_by(AuditLog.created_at.desc())
            .limit(8)
            .all()
        )

    return render_template(
        "reports/proposition_fin_annee.html",
        settings=settings,
        has_logo=has_logo,
        all_years=all_years,
        selected_year=selected_year,
        classes=classes,
        selected_class=selected_class,
        proposition=proposition,
        can_validate_decisions=can_validate_decisions,
        trace_logs=trace_logs,
        generated_at=datetime.now(),
    )


@reports_bp.route("/resultats/proposition-fin-annee/archiver-trace", methods=["POST"])
@permission_required("proposition.create", module="proposition")
def archive_proposition_trace():
    """Enregistre explicitement une trace horodatée des résultats utilisés pour la fiche (§6.7)."""
    class_id = request.form.get("class_id", type=int)
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    proposition = compute_end_of_year_proposition_report(ac)
    record_audit_log(
        "PROPOSITION_FIN_ANNEE_TRACE",
        (
            f"Trace officielle Proposition de fin d'année — {ac.name} ({ac.school_year.label}) : "
            f"{proposition.passe_count} Passe, {proposition.redouble_count} Redouble, "
            f"{proposition.undetermined_count} Non déterminé (effectif {proposition.total_students})"
        ),
        target_type="AcademicClass",
        target_id=ac.id,
        details=_build_proposition_trace_payload(proposition),
        commit=True,
    )
    flash("La trace horodatée des résultats de la fiche de proposition a été enregistrée.", "success")
    return redirect(url_for("reports.end_of_year_proposition", class_id=ac.id))


@reports_bp.route("/resultats/proposition-fin-annee/valider-decisions", methods=["POST"])
@permission_required("proposition.validate", module="proposition")
def validate_end_of_year_decisions():
    """Permet à la direction de modifier et valider les décisions définitives de fin d'année (§8)."""
    class_id = request.form.get("class_id", type=int)
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)
    if ac.school_year.is_closed:
        flash("Impossible de modifier les décisions d'une année scolaire clôturée.", "warning")
        return redirect(url_for("reports.end_of_year_proposition", class_id=ac.id))

    mode_action = request.form.get("mode_action", "save_custom")
    proposition = compute_end_of_year_proposition_report(ac)

    updated_count = 0
    for row in proposition.rows:
        enr = row.enrollment
        if mode_action == "apply_auto":
            new_dec = row.auto_proposition if row.auto_proposition != "Non déterminé" else ""
        else:
            new_dec = (request.form.get(f"decision_{enr.id}") or "").strip()[:40]

        if (enr.annual_decision or "") != new_dec:
            enr.annual_decision = new_dec or None
            updated_count += 1

    # Recalculer la charge utile avec les décisions mises à jour pour archivage fidèle
    db.session.flush()
    refreshed = compute_end_of_year_proposition_report(ac)
    record_audit_log(
        "PROPOSITION_FIN_ANNEE_VALIDATION",
        (
            f"Validation des décisions de fin d'année ({updated_count} mise(s) à jour) — "
            f"{ac.name} ({ac.school_year.label})"
        ),
        target_type="AcademicClass",
        target_id=ac.id,
        details=_build_proposition_trace_payload(refreshed),
        commit=True,
    )
    flash(
        f"Décisions définitives enregistrées ({updated_count} élève(s) mis à jour) et trace conservée.",
        "success",
    )
    return redirect(url_for("reports.end_of_year_proposition", class_id=ac.id))


@reports_bp.route("/resultats/proposition-fin-annee/pdf")
@permission_required("proposition.print", module="proposition")
def end_of_year_proposition_pdf():
    from datetime import datetime

    class_id = request.args.get("class_id", type=int)
    inline = request.args.get("inline") == "1"

    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    proposition = compute_end_of_year_proposition_report(ac)
    pdf_bytes = generate_end_of_year_proposition_pdf(settings, paths, proposition)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = f"proposition_fin_annee_{ac.name.replace(' ', '_')}_{ac.school_year.label}.pdf"
    archived_name = f"proposition_fin_annee_{ac.name.replace(' ', '_')}_{ac.school_year.label}_{stamp}.pdf"
    _archive_document(paths.releves_dir, archived_name, pdf_bytes)

    record_audit_log(
        "PROPOSITION_FIN_ANNEE_PDF",
        (
            f"Édition PDF Proposition de fin d'année — {ac.name} ({ac.school_year.label}) : "
            f"{proposition.passe_count} Passe, {proposition.redouble_count} Redouble, "
            f"{proposition.undetermined_count} Non déterminé"
        ),
        target_type="AcademicClass",
        target_id=ac.id,
        details=_build_proposition_trace_payload(proposition),
        commit=True,
    )

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=(not inline),
        download_name=fname,
    )


@reports_bp.route("/resultats/proposition-fin-annee/excel")
@permission_required("proposition.export", module="proposition")
def end_of_year_proposition_excel():
    class_id = request.args.get("class_id", type=int)
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    proposition = compute_end_of_year_proposition_report(ac)
    xlsx_bytes = export_end_of_year_proposition_to_excel(settings, proposition)
    fname = f"proposition_fin_annee_{ac.name.replace(' ', '_')}_{ac.school_year.label}.xlsx"

    record_audit_log(
        "PROPOSITION_FIN_ANNEE_EXCEL",
        f"Export Excel Proposition de fin d'année — {ac.name} ({ac.school_year.label})",
        target_type="AcademicClass",
        target_id=ac.id,
        details=_build_proposition_trace_payload(proposition),
        commit=True,
    )

    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=fname,
    )
