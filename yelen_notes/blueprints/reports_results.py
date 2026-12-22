"""Report routes for results."""

from __future__ import annotations
from yelen_notes.blueprints.reports_context import *  # noqa: F401,F403
from yelen_notes.blueprints.reports_context import (
    _archive_document,
    _select_context,
)


@reports_bp.route("/resultats/releve")
@permission_required("bulletins.view", module="bulletins")
def period_releve():
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))
    selected_year, classes, periods, selected_class, selected_period = _select_context()
    settings = EstablishmentSettings.get_singleton()
    results = None
    if selected_class and selected_period:
        results = compute_period_class_results(selected_class, selected_period)

    return render_template(
        "reports/releve.html",
        settings=settings,
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        results=results,
    )


@reports_bp.route("/resultats/releve/pdf")
@permission_required("bulletins.print", module="bulletins")
def period_releve_pdf():
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    inline = request.args.get("inline") == "1"

    ac = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if not user_can_view_class(current_user, ac.id) or ac.school_year_id != period.school_year_id:
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    results = compute_period_class_results(ac, period)
    pdf_bytes = generate_period_releve_pdf(settings, paths, results)

    fname = f"releve_{ac.name.replace(' ', '_')}_{period.short_code}_{ac.school_year.label}.pdf"
    _archive_document(paths.releves_dir, fname, pdf_bytes)

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=(not inline),
        download_name=fname,
    )


@reports_bp.route("/resultats/releve/excel")
@permission_required("bulletins.export", module="bulletins")
def period_releve_excel():
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)

    ac = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if not user_can_view_class(current_user, ac.id) or ac.school_year_id != period.school_year_id:
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    results = compute_period_class_results(ac, period)
    xlsx_bytes = export_period_releve_to_excel(settings, results)
    fname = f"releve_{ac.name.replace(' ', '_')}_{period.short_code}_{ac.school_year.label}.xlsx"

    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=fname,
    )


@reports_bp.route("/resultats/classement")
@permission_required("bulletins.view", module="bulletins")
def merit_ranking():
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))
    selected_year, classes, periods, selected_class, selected_period = _select_context()
    scope = request.args.get("scope", "PERIODE")
    if scope not in ("PERIODE", "ANNUEL"):
        scope = "PERIODE"

    settings = EstablishmentSettings.get_singleton()
    period_results = None
    annual_results = None
    if selected_class:
        if scope == "ANNUEL":
            annual_results = compute_annual_class_results(selected_class, periods)
        elif selected_period:
            period_results = compute_period_class_results(selected_class, selected_period)

    return render_template(
        "reports/ranking.html",
        settings=settings,
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        scope=scope,
        period_results=period_results,
        annual_results=annual_results,
    )


@reports_bp.route("/resultats/classement/pdf")
@permission_required("bulletins.print", module="bulletins")
def merit_ranking_pdf():
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    scope = request.args.get("scope", "PERIODE")
    inline = request.args.get("inline") == "1"

    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]

    if scope == "ANNUEL":
        res = compute_annual_class_results(ac)
        pdf_bytes = generate_merit_ranking_pdf(settings, paths, res, is_annual=True)
        fname = f"classement_annuel_{ac.name.replace(' ', '_')}_{ac.school_year.label}.pdf"
    else:
        period = db.get_or_404(EvaluationPeriod, period_id)
        if period.school_year_id != ac.school_year_id:
            abort(403)
        res = compute_period_class_results(ac, period)
        pdf_bytes = generate_merit_ranking_pdf(settings, paths, res, is_annual=False)
        fname = f"classement_{ac.name.replace(' ', '_')}_{period.short_code}_{ac.school_year.label}.pdf"

    _archive_document(paths.releves_dir, fname, pdf_bytes)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=(not inline),
        download_name=fname,
    )


@reports_bp.route("/resultats/classement/excel")
@permission_required("bulletins.export", module="bulletins")
def merit_ranking_excel():
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    scope = request.args.get("scope", "PERIODE")

    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    if scope == "ANNUEL":
        ann_res = compute_annual_class_results(ac)
        xlsx_bytes = export_annual_ranking_to_excel(settings, ann_res)
        fname = f"classement_annuel_{ac.name.replace(' ', '_')}_{ac.school_year.label}.xlsx"
    else:
        period = db.get_or_404(EvaluationPeriod, period_id)
        if period.school_year_id != ac.school_year_id:
            abort(403)
        p_res = compute_period_class_results(ac, period)
        xlsx_bytes = export_period_ranking_to_excel(settings, p_res)
        fname = f"classement_{ac.name.replace(' ', '_')}_{period.short_code}_{ac.school_year.label}.xlsx"

    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=fname,
    )
