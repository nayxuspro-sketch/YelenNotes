"""Grade routes for history."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import (
    _resolve_class_and_period,
)


@grades_bp.route("/notes/historique")
@permission_required("grades.view", module="grades")
def grade_history_view():
    """Consultation de l'historique horodaté des saisies et corrections de notes (§8.2 CdC)."""
    if is_multipostes_network_teacher(current_user):
        abort(403)
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    entries = []
    enr_lookup = {}
    subj_lookup = {}

    if selected_class and selected_period:
        if not user_can_view_grade_class(current_user, selected_class.id):
            abort(403)
        blocked_ids = financially_blocked_enrollment_ids([e.id for e in selected_class.enrollments])
        enr_lookup = {e.id: e for e in selected_class.enrollments if e.id not in blocked_ids}
        subj_lookup = {
            subject.id: subject
            for subject in selected_class.subjects
            if user_can_view_subject(current_user, subject)
        }
        if enr_lookup and subj_lookup:
            entries = (
                GradeHistory.query.filter(
                    GradeHistory.period_id == selected_period.id,
                    GradeHistory.enrollment_id.in_(list(enr_lookup.keys())),
                    GradeHistory.subject_id.in_(list(subj_lookup.keys())),
                )
                .order_by(GradeHistory.changed_at.desc(), GradeHistory.id.desc())
                .limit(300)
                .all()
            )

    return render_template(
        "grades/history.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        entries=entries,
        enr_lookup=enr_lookup,
        subj_lookup=subj_lookup,
    )
