"""Grade routes for remediation."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import _resolve_class_and_period
from yelen_notes.services.license_feature_service import is_feature_enabled


@grades_bp.route("/notes/progression-remediation")
@any_permission_required("grades.view", "bulletins.view", module="grades")
def progress_remediation():
    """Repères transparents de progression et pistes imprimables, sans diagnostic automatisé."""
    if is_multipostes_network_teacher(current_user):
        abort(403)
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))

    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    previous_period = None
    subject_progress = []
    signals = []
    scenario = None
    scenario_error = None
    scenario_gain_raw = request.args.get("scenario_gain", "10")
    try:
        scenario_gain = Decimal(scenario_gain_raw.strip().replace(",", "."))
        if not scenario_gain.is_finite() or scenario_gain < 0 or scenario_gain > Decimal("50"):
            raise InvalidOperation
    except (InvalidOperation, AttributeError):
        scenario_gain = None
        scenario_error = "Saisissez un gain hypothétique entre 0 et 50 points."

    if selected_class is not None and selected_period is not None:
        limited_subject_ids = (
            {
                subject.id
                for subject in selected_class.subjects
                if user_can_view_subject(current_user, subject)
            }
            if is_subject_limited_teacher_for_class(current_user, selected_class)
            else None
        )
        ordered_periods = [p for p in periods if p.school_year_id == selected_period.school_year_id]
        period_index = next((i for i, period in enumerate(ordered_periods) if period.id == selected_period.id), -1)
        if period_index > 0:
            previous_period = ordered_periods[period_index - 1]
        current_results = compute_period_class_results(selected_class, selected_period)
        previous_results = (
            compute_period_class_results(selected_class, previous_period)
            if previous_period is not None
            else None
        )
        subject_progress = build_subject_progress(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        signals = build_remediation_signals(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        if scenario_gain is not None:
            scenario = simulate_remediation_scenario(
                current_results,
                expected_gain_points=scenario_gain,
                subject_ids=limited_subject_ids,
            )

    return render_template(
        "grades/progress_remediation.html",
        settings=EstablishmentSettings.get_singleton(),
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        previous_period=previous_period,
        subject_progress=subject_progress,
        signals=signals,
        scenario=scenario,
        scenario_gain_raw=scenario_gain_raw,
        scenario_error=scenario_error,
    )


def _absence_context_window(period: EvaluationPeriod, academic_year) -> tuple[date, date, str] | None:
    if period.start_date and period.end_date:
        return period.start_date, period.end_date, f"période {period.short_code or period.name}"
    if academic_year.start_date and academic_year.end_date:
        return academic_year.start_date, academic_year.end_date, "année scolaire (périodes non datées)"
    return None


def _remediation_assistant_context() -> dict:
    """Construit des pistes transparentes depuis les notes et la bibliothèque de l'établissement."""
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    requested_class_id = request.args.get("class_id", type=int)
    requested_period_id = request.args.get("period_id", type=int)
    if requested_class_id is not None and (
        selected_class is None or selected_class.id != requested_class_id
    ):
        abort(404)
    if requested_period_id is not None and (
        selected_period is None or selected_period.id != requested_period_id
    ):
        abort(404)
    previous_period = None
    advice_items = []
    absence_context_by_enrollment: dict[int, dict[str, int]] = {}
    can_view_absence_context = (
        has_permission(current_user, "absences.view")
        and is_feature_enabled("absences")
    )
    absence_context_window_label = None
    absence_context_unavailable = False
    if selected_class is not None and selected_period is not None:
        if selected_class.school_year_id != selected_period.school_year_id:
            abort(404)
        if not user_can_view_grade_class(current_user, selected_class.id):
            abort(404)
        limited_subject_ids = (
            {
                subject.id
                for subject in selected_class.subjects
                if user_can_view_subject(current_user, subject)
            }
            if is_subject_limited_teacher_for_class(current_user, selected_class)
            else None
        )
        ordered_periods = [item for item in periods if item.school_year_id == selected_period.school_year_id]
        period_index = next((index for index, item in enumerate(ordered_periods) if item.id == selected_period.id), -1)
        if period_index > 0:
            previous_period = ordered_periods[period_index - 1]
        current_results = compute_period_class_results(selected_class, selected_period)
        previous_results = (
            compute_period_class_results(selected_class, previous_period)
            if previous_period is not None
            else None
        )
        signals = build_remediation_signals(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        coverage_rows = CurriculumCoverageEntry.query.filter_by(
            class_id=selected_class.id, status="TO_REVIEW"
        ).all()
        topics_by_subject: dict[int, list[str]] = {}
        for entry in coverage_rows:
            topics_by_subject.setdefault(entry.subject_id, []).append(entry.topic)

        if can_view_absence_context:
            absence_window = _absence_context_window(selected_period, selected_year)
            if absence_window:
                absence_start, absence_end, absence_context_window_label = absence_window
                signal_enrollment_ids = {
                    signal.enrollment_id for signal in signals if signal.enrollment_id is not None
                }
                if signal_enrollment_ids:
                    attendance_rows = (
                        db.session.query(
                            StudentAbsenceRecord.enrollment_id,
                            StudentAbsenceRecord.event_type,
                            db.func.count(StudentAbsenceRecord.id),
                        )
                        .join(ClassEnrollment, StudentAbsenceRecord.enrollment_id == ClassEnrollment.id)
                        .filter(
                            ClassEnrollment.class_id == selected_class.id,
                            StudentAbsenceRecord.establishment_id == selected_class.establishment_id,
                            StudentAbsenceRecord.enrollment_id.in_(signal_enrollment_ids),
                            StudentAbsenceRecord.event_date >= absence_start,
                            StudentAbsenceRecord.event_date <= absence_end,
                            StudentAbsenceRecord.event_type.in_(("ABSENCE", "RETARD")),
                        )
                        .group_by(StudentAbsenceRecord.enrollment_id, StudentAbsenceRecord.event_type)
                        .all()
                    )
                    for enrollment_id, event_type, count in attendance_rows:
                        counts = absence_context_by_enrollment.setdefault(
                            enrollment_id, {"ABSENCE": 0, "RETARD": 0}
                        )
                        counts[event_type] = count
            else:
                absence_context_unavailable = True

        resources = PedagogicalResource.query.filter_by(
            establishment_id=get_current_establishment_id(current_user)
        ).order_by(PedagogicalResource.title, PedagogicalResource.id).all()
        subjects_by_name = {
            normalize_tag(subject.name): subject
            for subject in selected_class.subjects
            if limited_subject_ids is None or subject.id in limited_subject_ids
        }
        level_labels = (selected_class.level_label, selected_class.name)
        for signal in signals:
            subject = subjects_by_name.get(normalize_tag(signal.subject_name))
            review_topics = topics_by_subject.get(subject.id, []) if subject else []
            absence_counts = absence_context_by_enrollment.get(
                signal.enrollment_id,
                {"ABSENCE": 0, "RETARD": 0},
            )
            has_attendance_context = bool(
                can_view_absence_context
                and absence_context_window_label
                and (absence_counts["ABSENCE"] or absence_counts["RETARD"])
            )
            absence_context = (
                {
                    "absence_count": absence_counts["ABSENCE"],
                    "lateness_count": absence_counts["RETARD"],
                    "window_label": absence_context_window_label,
                }
                if can_view_absence_context and absence_context_window_label
                else None
            )
            advice_items.append({
                "signal": signal,
                "plan": build_remediation_plan(
                    signal,
                    review_topics=review_topics,
                    attendance_context=has_attendance_context,
                ),
                "absence_context": absence_context,
                "resources": match_library_resources(
                    resources,
                    level_labels=level_labels,
                    subject_name=signal.subject_name,
                    review_topics=review_topics,
                ),
            })

    return {
        "selected_year": selected_year,
        "classes": classes,
        "periods": periods,
        "selected_class": selected_class,
        "selected_period": selected_period,
        "previous_period": previous_period,
        "advice_items": advice_items,
        "can_view_absence_context": can_view_absence_context,
        "absence_context_window_label": absence_context_window_label,
        "absence_context_unavailable": absence_context_unavailable,
        "generated_on": date.today(),
    }


@grades_bp.route("/notes/assistant-remediation")
@permission_required("grades.view", module="grades")
@permission_required("grades.remediation_assistant.view", module="grades")
def remediation_assistant():
    """Assistant local à règles explicites; les décisions et actions restent à l'enseignant."""
    context = _remediation_assistant_context()
    return render_template("grades/remediation_assistant.html", **context)


@grades_bp.route("/notes/assistant-remediation/ressource/<int:resource_id>")
@permission_required("grades.view", module="grades")
@permission_required("grades.remediation_assistant.view", module="grades")
def remediation_assistant_resource(resource_id: int):
    """Télécharge seulement une ressource recommandée pour une classe accessible et sa période."""
    context = _remediation_assistant_context()
    selected_class = context["selected_class"]
    selected_period = context["selected_period"]
    if selected_class is None or selected_period is None:
        abort(404)
    recommended = any(
        match.resource.id == resource_id
        for item in context["advice_items"]
        for match in item["resources"]
    )
    if not recommended:
        abort(404)
    resource = PedagogicalResource.query.filter_by(
        id=resource_id,
        establishment_id=get_current_establishment_id(current_user),
    ).first_or_404()
    try:
        path = resource_file_path(
            current_app.config["RUNTIME_PATHS"],
            resource.establishment_id,
            resource.storage_key,
        )
    except PedagogicalLibraryError:
        abort(404)
    if not path.is_file():
        abort(404)
    response = send_file(
        path,
        mimetype=resource.media_type,
        as_attachment=True,
        download_name=resource.original_filename,
        conditional=True,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
