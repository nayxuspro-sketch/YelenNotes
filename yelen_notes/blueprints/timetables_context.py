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
