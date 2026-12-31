"""Report routes for bulletins."""

from __future__ import annotations
from yelen_notes.blueprints.reports_context import *  # noqa: F401,F403
from yelen_notes.blueprints.reports_context import (
    _archive_document,
    _select_context,
    synthesize_french_bulletin_audio_for_route as synthesize_french_bulletin_audio,
)
from yelen_notes.models import ConductPeriodPolicy
from yelen_notes.services.conduct_service import conduct_score, is_supported_conduct_class


def _build_bulletin_audio_summary(
    student_row,
    academic_class,
    scope: str,
    period=None,
    general_scale=None,
) -> str:
    """Résumé vocal concis dérivé du bulletin, sans inclure les observations privées par défaut."""
    student = student_row.enrollment.student
    year_label = academic_class.school_year.label
    if scope == "ANNUEL":
        average = student_row.display_annual_average
        heading = (
            f"Bulletin annuel de {student.full_name}, classe {academic_class.name}, "
            f"année scolaire {year_label}."
        )
        appreciation = student_row.appreciation
        rank_label = student_row.rank_label
    else:
        average = student_row.display_average
        heading = (
            f"Bulletin de {period.name} de {student.full_name}, classe {academic_class.name}, "
            f"année scolaire {year_label}."
        )
        appreciation = student_row.appreciation
        rank_label = student_row.rank_label

    parts = [heading]
    if average and average != "—" and general_scale is not None:
        parts.append(f"Moyenne générale : {average} sur {format_compact_decimal_fr(general_scale)}.")
    if rank_label and rank_label not in ("Non classé", "Inactif"):
        parts.append(f"Rang : {rank_label}.")
    if appreciation:
        parts.append(f"Appréciation : {appreciation}.")
    return " ".join(parts)[:MAX_BULLETIN_AUDIO_CHARS]


def _bulletin_conduct_context(enrollment_ids, periods, selected_period=None):
    """Prépare les notes approuvées de conduite sans inclure les événements en attente."""
    result = {}
    for enrollment_id in enrollment_ids:
        if selected_period is not None:
            policy = ConductPeriodPolicy.query.filter_by(period_id=selected_period.id).first()
            if policy:
                result[enrollment_id] = {
                    "period": conduct_score(enrollment_id, selected_period.id),
                    "period_name": selected_period.name,
                    "maximum": policy.maximum_score,
                    "annual": [],
                }
            continue
        period_rows = []
        for period in periods or []:
            policy = ConductPeriodPolicy.query.filter_by(period_id=period.id).first()
            if policy:
                period_rows.append({
                    "name": period.short_code or period.name,
                    "score": conduct_score(enrollment_id, period.id),
                    "maximum": policy.maximum_score,
                })
        if period_rows:
            result[enrollment_id] = {"period": None, "annual": period_rows}
    return result


@reports_bp.route("/resultats/bulletins")
@permission_required("bulletins.view", module="bulletins")
def bulletins_center():

    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))
    selected_year, classes, periods, selected_class, selected_period = _select_context()
    scope = request.args.get("scope", "PERIODE")
    if scope not in ("PERIODE", "ANNUEL"):
        scope = "PERIODE"

    settings = EstablishmentSettings.get_singleton()
    period_results = None
    annual_results = None
    preview_enrollment_id = request.args.get("preview_id", type=int)

    if selected_class:
        if scope == "ANNUEL":
            annual_results = compute_annual_class_results(selected_class, periods)
        elif selected_period:
            period_results = compute_period_class_results(selected_class, selected_period)

    bulletin_results = annual_results if scope == "ANNUEL" else period_results
    audio_summary = ""
    if bulletin_results and bulletin_results.active_rows:
        audio_row = next(
            (row for row in bulletin_results.active_rows if row.enrollment.id == preview_enrollment_id),
            bulletin_results.active_rows[0],
        )
        audio_summary = _build_bulletin_audio_summary(
            audio_row,
            selected_class,
            scope,
            period=selected_period,
            general_scale=bulletin_results.general_scale,
        )

    conduct_summaries = _bulletin_conduct_context(
        [row.enrollment.id for row in (bulletin_results.active_rows if bulletin_results else [])]
        if selected_class and is_supported_conduct_class(selected_class) else [],
        annual_results.periods if scope == "ANNUEL" and annual_results else periods,
        selected_period if scope == "PERIODE" else None,
    )

    return render_template(
        "reports/bulletins.html",
        settings=settings,
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        scope=scope,
        period_results=period_results,
        annual_results=annual_results,
        preview_enrollment_id=preview_enrollment_id,
        audio_summary=audio_summary,
        conduct_summaries=conduct_summaries,
        can_generate_bulletin_audio=has_permission(current_user, "bulletins.print"),
        can_manage_bulletin_keys=is_super_admin(current_user),
    )


@reports_bp.route("/resultats/bulletins/audio", methods=["POST"])
@permission_required("bulletins.print", module="bulletins")
def bulletin_audio():
    """Génère à la demande un WAV local à partir du texte relu par l'enseignant."""
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))

    class_id = request.form.get("class_id", type=int)
    enrollment_id = request.form.get("enrollment_id", type=int)
    scope = request.form.get("scope", "PERIODE")
    if not class_id or not enrollment_id or scope not in ("PERIODE", "ANNUEL"):
        abort(400)

    academic_class = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, academic_class.id):
        abort(403)
    if is_financially_blocked(enrollment_id):
        abort(403)

    period = None
    if scope == "ANNUEL":
        results = compute_annual_class_results(academic_class)
    else:
        period_id = request.form.get("period_id", type=int)
        if not period_id:
            abort(400)
        period = db.get_or_404(EvaluationPeriod, period_id)
        if period.school_year_id != academic_class.school_year_id:
            abort(403)
        results = compute_period_class_results(academic_class, period)

    student_row = results.all_rows_by_enrollment.get(enrollment_id)
    if student_row is None or not student_row.enrollment.is_active:
        abort(404)

    summary = (request.form.get("summary") or "").strip()
    try:
        audio_bytes = synthesize_french_bulletin_audio(summary)
    except (SpeechSynthesisError, ValueError) as exc:
        flash(str(exc), "warning")
        return redirect(
            url_for(
                "reports.bulletins_center",
                class_id=academic_class.id,
                period_id=period.id if period else None,
                scope=scope,
                preview_id=enrollment_id,
            )
        )

    response = send_file(
        io.BytesIO(audio_bytes),
        mimetype="audio/wav",
        as_attachment=True,
        download_name=f"ovicloud_bulletin_vocal_{scope.lower()}.wav",
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@reports_bp.route("/resultats/bulletins/pdf", methods=["GET", "POST"])
@permission_required("bulletins.print", module="bulletins")
def bulletins_pdf():
    class_id = request.values.get("class_id", type=int)
    period_id = request.values.get("period_id", type=int)
    scope = request.values.get("scope", "PERIODE")
    inline = request.values.get("inline") == "1"

    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    # Sélection : soit 1 élève (`enrollment_id`), soit une sélection cochée (`enrollment_ids[]`), soit toute la classe
    single_id = request.values.get("enrollment_id", type=int)
    multi_ids_raw = request.values.getlist("enrollment_ids[]") or request.values.getlist("enrollment_ids")
    selected_ids: list[int] | None = None

    if single_id:
        selected_ids = [single_id]
    elif multi_ids_raw:
        selected_ids = [int(x) for x in multi_ids_raw if str(x).isdigit()]
    elif request.method == "POST" and request.form.get("selection_mode") == "selected":
        flash("Veuillez cocher au moins un élève pour générer une sélection de bulletins.", "warning")
        return redirect(
            url_for("reports.bulletins_center", class_id=ac.id, period_id=period_id, scope=scope)
        )

    if selected_ids and any(is_financially_blocked(enrollment_id) for enrollment_id in selected_ids):
        abort(403)

    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]

    if scope == "ANNUEL":
        ann_res = compute_annual_class_results(ac)
        try:
            pdf_bytes = generate_annual_bulletins_pdf(
                settings,
                paths,
                ann_res,
                enrollment_ids=selected_ids,
                printed_by=(current_user.full_name or current_user.username),
            )
        except BulletinSignatureError as exc:
            flash(f"Signature du bulletin impossible : {exc}", "danger")
            return redirect(url_for("reports.bulletins_center", class_id=ac.id, scope=scope))
        suffix = f"eleve_{single_id}" if single_id else "classe_entiere"
        fname = f"bulletins_annuels_{ac.name.replace(' ', '_')}_{ac.school_year.label}_{suffix}.pdf"
    else:
        period = db.get_or_404(EvaluationPeriod, period_id)
        if period.school_year_id != ac.school_year_id:
            abort(403)
        p_res = compute_period_class_results(ac, period)
        try:
            pdf_bytes = generate_periodic_bulletins_pdf(
                settings,
                paths,
                p_res,
                enrollment_ids=selected_ids,
                printed_by=(current_user.full_name or current_user.username),
            )
        except BulletinSignatureError as exc:
            flash(f"Signature du bulletin impossible : {exc}", "danger")
            return redirect(
                url_for("reports.bulletins_center", class_id=ac.id, period_id=period.id, scope=scope)
            )
        suffix = f"eleve_{single_id}" if single_id else "classe_entiere"
        fname = f"bulletins_{ac.name.replace(' ', '_')}_{period.short_code}_{ac.school_year.label}_{suffix}.pdf"

    _archive_document(paths.bulletins_dir, fname, pdf_bytes)
    issued_results = ann_res if scope == "ANNUEL" else p_res
    issued_rows = issued_results.active_rows + issued_results.inactive_rows
    selected_set = set(selected_ids) if selected_ids is not None else None
    actual_bulletin_count = sum(
        1 for row in issued_rows if selected_set is None or row.enrollment.id in selected_set
    )
    result_period_key = "annuel" if scope == "ANNUEL" else f"periode-{period_id}"
    prepared_sms_count = 0
    for row in issued_rows:
        enrollment = row.enrollment
        if selected_set is not None and enrollment.id not in selected_set:
            continue
        prepared_sms_count += enqueue_for_student(
            student_id=enrollment.student_id,
            establishment_id=ac.establishment_id or 1,
            category=SMS_RESULTS,
            source_key=f"bulletin:{ac.school_year_id}:{result_period_key}:{enrollment.id}",
            created_by_id=current_user.id,
        )
    _public_key_pem, signing_key_id = export_bulletin_public_key(paths)
    record_audit_log(
        "OFFICIAL_BULLETIN_SIGNED",
        f"Émission d'un lot de bulletins {scope.lower()} signé pour la classe {ac.name}",
        module="bulletins",
        details={
            "class_id": ac.id,
            "scope": scope,
            "bulletin_count": actual_bulletin_count,
            "signing_key_id": signing_key_id,
            "family_sms_prepared": prepared_sms_count,
            "filename": fname,
        },
        commit=True,
    )
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=(not inline),
        download_name=fname,
    )


@reports_bp.route("/administration/bulletins/cle-publique")
@super_admin_only
def bulletin_signature_public_key_download():
    """Exporte le certificat public que la CEB doit approuver par un canal indépendant."""
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    try:
        public_pem, key_id = export_bulletin_public_key(paths)
    except BulletinSignatureError as exc:
        flash(f"Clé publique indisponible : {exc}", "danger")
        return redirect(url_for("reports.bulletins_center"))
    record_audit_log(
        "BULLETIN_PUBLIC_KEY_EXPORTED",
        f"Export de la clé publique de signature des bulletins ({key_id})",
        module="bulletins",
        details={"key_id": key_id},
        commit=True,
    )
    response = send_file(
        io.BytesIO(public_pem),
        mimetype="application/x-pem-file",
        as_attachment=True,
        download_name=f"ovicloud-bulletin-{key_id}.pem",
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-OviCloud-Bulletin-Key-Id"] = key_id
    return response


@reports_bp.route("/administration/bulletins/verifier", methods=["GET", "POST"])
@super_admin_only
def bulletin_verify_offline():
    verification = None
    error_message = None
    if request.method == "POST":
        uploaded_pdf = request.files.get("bulletin_pdf")
        uploaded_key = request.files.get("trusted_public_key")
        if not uploaded_pdf or not uploaded_pdf.filename or not uploaded_pdf.filename.lower().endswith(".pdf"):
            error_message = "Sélectionnez le bulletin PDF à vérifier."
        elif not uploaded_key or not uploaded_key.filename or not uploaded_key.filename.lower().endswith((".pem", ".pub")):
            error_message = "Sélectionnez la clé publique de confiance remise par l'école."
        else:
            pdf_bytes = uploaded_pdf.stream.read(64 * 1024 * 1024 + 1)
            public_pem = uploaded_key.stream.read(16 * 1024 + 1)
            if len(pdf_bytes) > 64 * 1024 * 1024 or len(public_pem) > 16 * 1024:
                error_message = "Le PDF dépasse 64 Mio ou le fichier de clé dépasse 16 Kio."
            else:
                try:
                    verification = verify_bulletin_pdf(
                        pdf_bytes,
                        trusted_public_key_pem=public_pem,
                    )
                except BulletinSignatureError as exc:
                    error_message = str(exc)
    return render_template(
        "reports/verify_bulletin.html",
        verification=verification,
        error_message=error_message,
    )
