"""Grade routes for entry."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import (
    _is_post_primary_secondary_class,
    _is_primary_class,
    _resolve_class_and_period,
)


@grades_bp.route("/notes")
@permission_required("grades.view", module="grades")
def grade_entry():
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    subject_filter_id = request.args.get("subject_id", type=int)
    only_missing = request.args.get("missing") == "1"
    search_q = (request.args.get("q") or "").strip().lower()

    can_edit = False
    edit_lock_reason = ""
    results = None
    subject_limited = bool(
        selected_class and is_subject_limited_teacher_for_class(current_user, selected_class)
    )
    all_subjects: list[Subject] = []
    displayed_subjects: list[Subject] = []
    grade_inputs: dict[tuple[int, int], tuple[str, int]] = {}
    displayed_rows = []

    if selected_class and selected_period:
        can_edit, edit_lock_reason = user_can_edit_grades(
            current_user, selected_class, selected_period
        )
        results = compute_period_class_results(selected_class, selected_period)
        all_subjects = [subject for subject in results.subjects if user_can_view_subject(current_user, subject)]
        if subject_filter_id:
            displayed_subjects = [s for s in all_subjects if s.id == subject_filter_id]
            if subject_limited and not displayed_subjects:
                abort(403)
        else:
            displayed_subjects = list(all_subjects)

        enr_ids = [r.enrollment.id for r in results.active_rows]
        subj_ids = [s.id for s in all_subjects]
        if enr_ids and subj_ids:
            grades_list = Grade.query.filter(
                Grade.period_id == selected_period.id,
                Grade.enrollment_id.in_(enr_ids),
                Grade.subject_id.in_(subj_ids),
            ).all()
            for g in grades_list:
                grade_inputs[(g.enrollment_id, g.subject_id)] = (
                    format_grade_raw_input(g),
                    g.version,
                )

        for row in results.active_rows:
            if search_q:
                st = row.enrollment.student
                hay = f"{row.enrollment.roll_number} {st.last_name} {st.first_names} {st.unique_code}".lower()
                if search_q not in hay:
                    continue
            if only_missing:
                if subject_filter_id:
                    cell = row.subject_cells.get(subject_filter_id)
                    if cell and cell.status != "NON_SAISIE":
                        continue
                elif subject_limited:
                    if not any(
                        (cell := row.subject_cells.get(subject.id)) is not None
                        and cell.status == "NON_SAISIE"
                        and subject.include_in_average
                        for subject in displayed_subjects
                    ):
                        continue
                elif row.missing_count == 0:
                    continue
            displayed_rows.append(row)

    return render_template(
        "grades/entry.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        all_subjects=all_subjects,
        displayed_subjects=displayed_subjects,
        subject_filter_id=subject_filter_id,
        only_missing=only_missing,
        search_q=search_q,
        results=results,
        displayed_rows=displayed_rows,
        grade_inputs=grade_inputs,
        can_edit=can_edit,
        edit_lock_reason=edit_lock_reason,
        subject_limited=subject_limited,
        primary_class=_is_primary_class(selected_class),
        secondary_class=_is_post_primary_secondary_class(selected_class),
    )
