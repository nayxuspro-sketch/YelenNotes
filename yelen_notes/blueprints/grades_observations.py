"""Grade routes for observations."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import (
    _resolve_class_and_period,
)


@grades_bp.route("/notes/observations", methods=["GET", "POST"])
@permission_required("grades.view", module="grades")
def period_observations():
    if is_multipostes_network_teacher(current_user):
        abort(403)
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    if selected_class and is_subject_limited_teacher_for_class(current_user, selected_class):
        abort(403)
    scope = request.args.get("scope") or request.form.get("scope") or "PERIODE"
    if scope not in ("PERIODE", "ANNUEL"):
        scope = "PERIODE"

    can_edit = False
    blocked_ids = financially_blocked_enrollment_ids(
        [enrollment.id for enrollment in selected_class.enrollments]
    ) if selected_class else set()
    can_validate_director = has_permission(current_user, "grades.validate")
    if selected_class:
        if scope == "ANNUEL":
            can_edit = (
                has_any_permission(current_user, "grades.create", "grades.update")
                and user_can_view_class(current_user, selected_class.id)
                and not selected_class.school_year.is_closed
            )
        elif selected_period:
            can_edit, _ = user_can_edit_grades(current_user, selected_class, selected_period)

    if request.method == "POST" and selected_class:
        if not can_edit:
            abort(403)
        for enr in selected_class.enrollments:
            if not enr.is_active or enr.id in blocked_ids:
                continue
            t_obs = request.form.get(f"t_obs_{enr.id}")
            d_obs = (
                request.form.get(f"d_obs_{enr.id}")
                if can_validate_director
                else None
            )
            mention = request.form.get(f"mention_{enr.id}")
            if not can_validate_director:
                # Préserver l'observation éventuelle du directeur
                existing = StudentPeriodObservation.query.filter_by(
                    enrollment_id=enr.id,
                    period_id=(selected_period.id if scope == "PERIODE" and selected_period else None),
                    scope=scope,
                ).first()
                d_obs = existing.director_observation if existing else None

            save_student_observation(
                enrollment=enr,
                period=selected_period if scope == "PERIODE" else None,
                scope=scope,
                teacher_observation=t_obs,
                director_observation=d_obs,
                honors_mention=mention,
                actor=current_user,
                commit=False,
            )
            if scope == "ANNUEL" and has_permission(current_user, "bulletins.validate"):
                dec = (request.form.get(f"decision_{enr.id}") or "").strip()
                enr.annual_decision = dec[:40] or None

        record_audit_log(
            "OBSERVATIONS_SAVE",
            f"Enregistrement des appréciations/observations ({scope}) pour {selected_class.name}",
            target_type="AcademicClass",
            target_id=selected_class.id,
            commit=True,
        )
        flash("Les observations de bulletins ont été enregistrées.", "success")
        return redirect(
            url_for(
                "grades.period_observations",
                class_id=selected_class.id,
                period_id=selected_period.id if selected_period else None,
                scope=scope,
            )
        )

    obs_by_enrollment: dict[int, StudentPeriodObservation] = {}
    active_enrollments = []
    computed_results = None
    student_results_by_enrollment = {}
    if selected_class:
        active_enrollments = [e for e in selected_class.enrollments if e.is_active and e.id not in blocked_ids]
        enr_ids = [e.id for e in active_enrollments]
        if enr_ids:
            q = StudentPeriodObservation.query.filter(
                StudentPeriodObservation.enrollment_id.in_(enr_ids),
                StudentPeriodObservation.scope == scope,
            )
            if scope == "PERIODE" and selected_period:
                q = q.filter(StudentPeriodObservation.period_id == selected_period.id)
            for item in q.all():
                obs_by_enrollment[item.enrollment_id] = item

        if scope == "ANNUEL":
            computed_results = compute_annual_class_results(selected_class, periods)
            student_results_by_enrollment = computed_results.all_rows_by_enrollment
        elif selected_period:
            computed_results = compute_period_class_results(selected_class, selected_period)
            student_results_by_enrollment = computed_results.all_rows_by_enrollment

    return render_template(
        "grades/observations.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        scope=scope,
        active_enrollments=active_enrollments,
        obs_by_enrollment=obs_by_enrollment,
        computed_results=computed_results,
        student_results_by_enrollment=student_results_by_enrollment,
        can_edit=can_edit,
    )
