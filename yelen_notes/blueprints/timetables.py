"""Gestion des emplois du temps hebdomadaires des cycles primaire et post-primaire/secondaire."""

from __future__ import annotations

from datetime import date, datetime
import unicodedata

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import select

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EstablishmentSettings, SchoolYear, Subject, TeacherClassAssignment, TimetableEntry, User
from yelen_notes.services.educational_cycles import cycle_director_for
from yelen_notes.security import (
    get_accessible_classes_query,
    get_accessible_years_query,
    get_current_establishment_id,
    has_permission,
    is_strictly_scoped_teacher,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
)


timetables_bp = Blueprint("timetables", __name__)

WEEKDAYS = (
    (0, "Lundi"),
    (1, "Mardi"),
    (2, "Mercredi"),
    (3, "Jeudi"),
    (4, "Vendredi"),
    (5, "Samedi"),
)
CYCLE_PRIMARY = "primaire"
CYCLE_POST_SECONDARY = "post_secondaire"
CYCLE_OPTIONS = (
    (CYCLE_PRIMARY, "Primaire"),
    (CYCLE_POST_SECONDARY, "Post-primaire & secondaire"),
)


def _normalise(value: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(plain.casefold().replace("_", " ").replace("-", " ").split())


def _class_cycle(academic_class: AcademicClass) -> str | None:
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    words = set(_normalise(cycle_name).split())
    if "post" in words and ("secondaire" in words or "secondary" in words):
        return CYCLE_POST_SECONDARY
    if ("primaire" in words or "primary" in words) and "post" not in words:
        return CYCLE_PRIMARY
    return None


def _accessible_years() -> list[SchoolYear]:
    return get_accessible_years_query(current_user).order_by(
        SchoolYear.start_date.desc(), SchoolYear.id.desc()
    ).all()


def _select_year(years: list[SchoolYear], requested_id: int | None) -> SchoolYear | None:
    if requested_id is not None:
        selected = next((item for item in years if item.id == requested_id), None)
        if selected is None:
            abort(404)
        return selected
    active = get_selected_school_year()
    return active if active in years else (years[0] if years else None)


def _class_options(year: SchoolYear | None, cycle_code: str) -> list[AcademicClass]:
    if year is None:
        return []
    return [
        item for item in get_accessible_classes_query(current_user, year.id).all()
        if item.is_active and _class_cycle(item) == cycle_code
    ]


def _get_entry_or_404(entry_id: int) -> TimetableEntry:
    entry = db.get_or_404(TimetableEntry, entry_id)
    if not user_can_access_establishment(
        current_user,
        entry.establishment_id,
    ):
        abort(404)
    if entry.academic_class not in get_accessible_classes_query(
        current_user, entry.school_year_id
    ).all():
        abort(404)
    if _class_cycle(entry.academic_class) is None:
        abort(404)
    return entry


def _available_teachers(academic_class: AcademicClass) -> list[User]:
    candidates: dict[int, User] = {}
    for assignment in academic_class.teacher_assignments:
        teacher = assignment.user
        if teacher and teacher.is_active and not teacher.is_suspended():
            candidates[teacher.id] = teacher
    for subject in academic_class.subjects:
        teacher = subject.teacher
        if teacher and teacher.is_active and not teacher.is_suspended():
            candidates[teacher.id] = teacher
    return sorted(candidates.values(), key=lambda teacher: (teacher.full_name.casefold(), teacher.id))


def _can_manage(action: str, academic_class: AcademicClass | None, year: SchoolYear | None) -> bool:
    if academic_class is None or year is None or year.is_closed or not academic_class.is_active:
        return False
    if is_strictly_scoped_teacher(current_user):
        return False
    return has_permission(current_user, f"timetables.{action}") and has_permission(
        current_user, "classes.update"
    )


def _parse_form(class_options: list[AcademicClass], year: SchoolYear) -> dict:
    class_id = request.form.get("class_id", type=int)
    academic_class = next((item for item in class_options if item.id == class_id), None)
    if academic_class is None or academic_class.school_year_id != year.id:
        raise ValueError("Sélectionnez une classe active du cycle et de l’année affichés.")

    weekday = request.form.get("weekday", type=int)
    if weekday not in dict(WEEKDAYS):
        raise ValueError("Sélectionnez un jour de classe valide (du lundi au samedi).")

    def parse_time(field: str, label: str):
        raw = (request.form.get(field) or "").strip()
        try:
            result = datetime.strptime(raw, "%H:%M").time()
        except ValueError as exc:
            raise ValueError(f"L’heure de {label} doit être au format HH:MM.") from exc
        if result.strftime("%H:%M") != raw:
            raise ValueError(f"L’heure de {label} doit être au format HH:MM.")
        return result

    start_time = parse_time("start_time", "début")
    end_time = parse_time("end_time", "fin")
    if start_time >= end_time:
        raise ValueError("L’heure de fin doit être postérieure à l’heure de début.")

    subject_id = request.form.get("subject_id", type=int)
    subject = None
    if subject_id:
        subject = next((item for item in academic_class.subjects if item.id == subject_id and item.is_active), None)
        if subject is None:
            raise ValueError("La matière choisie ne correspond pas à cette classe.")

    activity = (request.form.get("activity") or "").strip()
    if not activity and subject is not None:
        activity = subject.name
    if not activity or len(activity) > 120:
        raise ValueError("Indiquez l’intitulé du cours ou de l’activité (120 caractères maximum).")

    teacher_id = request.form.get("teacher_id", type=int)
    teacher = None
    available_teachers = _available_teachers(academic_class)
    if teacher_id:
        teacher = next((item for item in available_teachers if item.id == teacher_id), None)
        if teacher is None:
            raise ValueError("L’enseignant sélectionné n’est pas affecté à cette classe ou à l’une de ses matières.")
    elif subject is not None and subject.teacher and subject.teacher in available_teachers:
        teacher = subject.teacher

    room = (request.form.get("room") or "").strip()
    notes = (request.form.get("notes") or "").strip()
    if len(room) > 80 or len(notes) > 240:
        raise ValueError("La salle est limitée à 80 caractères et la note à 240 caractères.")

    return {
        "academic_class": academic_class,
        "weekday": weekday,
        "start_time": start_time,
        "end_time": end_time,
        "subject": subject,
        "teacher": teacher,
        "activity": activity,
        "room": room,
        "notes": notes,
    }


def _find_conflict(data: dict, year_id: int, exclude_id: int | None = None) -> TimetableEntry | None:
    query = TimetableEntry.query.filter(
        TimetableEntry.school_year_id == year_id,
        TimetableEntry.weekday == data["weekday"],
        TimetableEntry.start_time < data["end_time"],
        TimetableEntry.end_time > data["start_time"],
    )
    if exclude_id:
        query = query.filter(TimetableEntry.id != exclude_id)
    candidates = query.order_by(TimetableEntry.start_time).all()
    academic_class = data["academic_class"]

    for other in candidates:
        if other.class_id == academic_class.id:
            return other
    teacher = data["teacher"]
    if teacher:
        for other in candidates:
            if other.teacher_id == teacher.id:
                return other
    room_key = data["room"].casefold()
    if room_key:
        for other in candidates:
            if other.room.strip().casefold() == room_key:
                return other
    return None


def _redirect_to_week(year_id: int | None, cycle_code: str, class_id: int | None = None, edit_id: int | None = None):
    return redirect(url_for(
        "timetables.week_view",
        year_id=year_id,
        cycle=cycle_code,
        class_id=class_id,
        edit_id=edit_id,
    ))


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


@timetables_bp.route("/emplois-temps/enregistrer", methods=["POST"])
@permission_required("timetables.view", module="timetables")
def save_entry():
    entry_id = request.form.get("entry_id", type=int)
    action = "update" if entry_id else "create"
    required_permission = f"timetables.{action}"
    if not has_permission(current_user, required_permission) or not has_permission(current_user, "classes.update"):
        abort(403)
    year_id = request.form.get("year_id", type=int)
    years = _accessible_years()
    year = _select_year(years, year_id)
    if year is None or year.is_closed:
        flash("Une année scolaire ouverte est nécessaire pour modifier un emploi du temps.", "danger")
        return _redirect_to_week(year.id if year else None, request.form.get("cycle", CYCLE_PRIMARY))
    # Verrouiller l'année pendant la vérification + écriture, afin de sérialiser les
    # planifications simultanées du même établissement sous PostgreSQL.
    year = db.session.execute(
        select(SchoolYear).where(SchoolYear.id == year.id).with_for_update()
    ).scalar_one()

    cycle_code = request.form.get("cycle", CYCLE_PRIMARY)
    if cycle_code not in {CYCLE_PRIMARY, CYCLE_POST_SECONDARY}:
        abort(400)
    class_options = _class_options(year, cycle_code)
    existing = _get_entry_or_404(entry_id) if entry_id else None
    if existing and existing.school_year_id != year.id:
        abort(404)
    if existing and _class_cycle(existing.academic_class) != cycle_code:
        abort(404)
    try:
        data = _parse_form(class_options, year)
    except ValueError as exc:
        flash(str(exc), "danger")
        return _redirect_to_week(year.id, cycle_code, request.form.get("class_id", type=int), entry_id)
    if not _can_manage(action, data["academic_class"], year):
        abort(403)

    conflict = _find_conflict(data, year.id, existing.id if existing else None)
    if conflict:
        if conflict.class_id == data["academic_class"].id:
            reason = f"Cette classe a déjà « {conflict.activity} » sur ce créneau ({conflict.start_time.strftime('%H:%M')}–{conflict.end_time.strftime('%H:%M')})."
        elif data["teacher"] and conflict.teacher_id == data["teacher"].id:
            reason = f"{data['teacher'].full_name} est déjà affecté(e) à {conflict.academic_class.name} sur ce créneau."
        else:
            reason = f"La salle « {data['room']} » est déjà réservée pour {conflict.academic_class.name} sur ce créneau."
        flash(reason, "danger")
        return _redirect_to_week(year.id, cycle_code, data["academic_class"].id, existing.id if existing else None)

    academic_class = data.pop("academic_class")
    teacher = data.pop("teacher")
    subject = data.pop("subject")
    if existing:
        entry = existing
        for key, value in data.items():
            setattr(entry, key, value)
        entry.academic_class = academic_class
        entry.establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or get_current_establishment_id(current_user)
        entry.teacher = teacher
        entry.subject = subject
        action_code = "TIMETABLE_UPDATE"
        summary = f"Modification du créneau « {entry.activity} » de {academic_class.name}"
    else:
        entry = TimetableEntry(
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or get_current_establishment_id(current_user),
            school_year_id=year.id,
            class_id=academic_class.id,
            subject=subject,
            teacher=teacher,
            created_by_id=current_user.id,
            **data,
        )
        db.session.add(entry)
        action_code = "TIMETABLE_CREATE"
        summary = f"Ajout du créneau « {entry.activity} » à {academic_class.name}"
    db.session.flush()
    record_audit_log(
        action_code,
        summary,
        module="timetables",
        target_type="TimetableEntry",
        target_id=entry.id,
        details={
            "class_id": academic_class.id,
            "weekday": entry.weekday,
            "start": entry.start_time.strftime("%H:%M"),
            "end": entry.end_time.strftime("%H:%M"),
            "teacher_id": teacher.id if teacher else None,
            "subject_id": subject.id if subject else None,
        },
        commit=True,
    )
    flash("Créneau enregistré. Aucun conflit de classe, d’enseignant ou de salle détecté.", "success")
    return _redirect_to_week(year.id, cycle_code, academic_class.id)


@timetables_bp.route("/emplois-temps/<int:entry_id>/supprimer", methods=["POST"])
@permission_required("timetables.view", module="timetables")
def delete_entry(entry_id: int):
    if not has_permission(current_user, "timetables.delete") or not has_permission(current_user, "classes.update"):
        abort(403)
    entry = _get_entry_or_404(entry_id)
    if entry.school_year.is_closed or not entry.academic_class.is_active:
        abort(403)
    cycle_code = _class_cycle(entry.academic_class) or CYCLE_PRIMARY
    class_id, year_id = entry.class_id, entry.school_year_id
    summary = f"Suppression du créneau « {entry.activity} » de {entry.academic_class.name}"
    target_id = entry.id
    db.session.delete(entry)
    record_audit_log(
        "TIMETABLE_DELETE",
        summary,
        module="timetables",
        target_type="TimetableEntry",
        target_id=target_id,
        details={"class_id": class_id},
        commit=True,
    )
    flash("Créneau supprimé de l’emploi du temps.", "success")
    return _redirect_to_week(year_id, cycle_code, class_id)
