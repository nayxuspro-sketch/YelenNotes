"""Timetable routes for views."""

from __future__ import annotations
from yelen_notes.blueprints.timetables_context import *  # noqa: F401,F403
from yelen_notes.blueprints.timetables_context import (
    _accessible_years,
    _available_teachers,
    _can_manage,
    _class_cycle,
    _class_options,
    _get_entry_or_404,
    _select_year,
)


@timetables_bp.route("/emplois-temps")
@permission_required("timetables.view", module="timetables")
def week_view():
    years = _accessible_years()
    selected_year = _select_year(years, request.args.get("year_id", type=int))
    cycle_code = request.args.get("cycle", CYCLE_PRIMARY)
    if cycle_code not in {CYCLE_PRIMARY, CYCLE_POST_SECONDARY}:
        cycle_code = CYCLE_PRIMARY
    cycle_classes = _class_options(selected_year, cycle_code)
    teachers_by_class = {
        item.id: _available_teachers(item)
        for item in cycle_classes
    }
    teacher_map = {
        teacher.id: teacher
        for class_teachers in teachers_by_class.values()
        for teacher in class_teachers
    }
    teacher_options = sorted(
        teacher_map.values(),
        key=lambda teacher: (teacher.full_name.casefold(), teacher.id),
    )
    requested_teacher_id = request.args.get("teacher_id", type=int)
    selected_teacher = teacher_map.get(requested_teacher_id)
    classes = cycle_classes
    if selected_teacher:
        classes = [
            item for item in cycle_classes
            if selected_teacher.id in {teacher.id for teacher in teachers_by_class[item.id]}
        ]
    requested_class_value = (request.args.get("class_id") or "").strip()
    all_classes_view = bool(
        selected_teacher
        and cycle_code == CYCLE_POST_SECONDARY
        and requested_class_value in {"", "all"}
    )
    requested_class_id = request.args.get("class_id", type=int)
    selected_class = (
        classes[0]
        if all_classes_view and classes
        else next((item for item in classes if item.id == requested_class_id), None)
    )
    if selected_class is None and classes:
        selected_class = classes[0]
    if selected_class is not None and not user_can_access_establishment(
        current_user, selected_class.establishment_id or selected_class.school_year.establishment_id
    ):
        abort(404)

    edit_entry = None
    edit_id = request.args.get("edit_id", type=int)
    if edit_id:
        candidate = _get_entry_or_404(edit_id)
        if candidate.school_year_id != (selected_year.id if selected_year else None):
            abort(404)
        if _class_cycle(candidate.academic_class) != cycle_code:
            abort(404)
        edit_entry = candidate
        selected_class = candidate.academic_class
        all_classes_view = False

    cycle_signatory = None
    if selected_class:
        cycle_name = selected_class.cycle_name or (
            selected_class.educational_cycle.name if selected_class.educational_cycle else ""
        )
        settings = EstablishmentSettings.get_singleton()
        cycle_signatory = cycle_director_for(
            settings,
            cycle_name,
            establishment_id=(
                selected_class.establishment_id
                or selected_class.school_year.establishment_id
                or get_current_establishment_id(current_user)
            ),
        ) or {"title": "Responsable du cycle", "name": ""}

    entries = []
    entries_by_day = {day: [] for day, _label in WEEKDAYS}
    if selected_year and selected_class:
        schedule_class_ids = (
            [item.id for item in classes]
            if all_classes_view
            else [selected_class.id]
        )
        entries = (
            TimetableEntry.query.filter(
                TimetableEntry.school_year_id == selected_year.id,
                TimetableEntry.class_id.in_(schedule_class_ids),
            )
            .order_by(TimetableEntry.weekday, TimetableEntry.start_time, TimetableEntry.end_time)
            .all()
        )
        for entry in entries:
            if selected_teacher and entry.teacher_id != selected_teacher.id:
                continue
            entries_by_day[entry.weekday].append(entry)

    subjects = (
        [item for item in selected_class.subjects if item.is_active]
        if selected_class else []
    )
    teachers = _available_teachers(selected_class) if selected_class else []
    can_create = not all_classes_view and _can_manage("create", selected_class, selected_year)
    can_update = not all_classes_view and _can_manage("update", selected_class, selected_year)
    can_delete = not all_classes_view and _can_manage("delete", selected_class, selected_year)

    return render_template(
        "timetables/week.html",
        years=years,
        selected_year=selected_year,
        cycle_options=CYCLE_OPTIONS,
        cycle_code=cycle_code,
        classes=classes,
        teacher_options=teacher_options,
        selected_teacher=selected_teacher,
        selected_class=selected_class,
        all_classes_view=all_classes_view,
        cycle_signatory=cycle_signatory,
        signature_date=date.today(),
        weekdays=WEEKDAYS,
        entries=entries,
        entries_by_day=entries_by_day,
        subjects=subjects,
        teachers=teachers,
        edit_entry=edit_entry,
        can_create=can_create,
        can_update=can_update,
        can_delete=can_delete,
    )
