"""Timetable routes for mutations."""

from __future__ import annotations
from yelen_notes.blueprints.timetables_context import *  # noqa: F401,F403
from yelen_notes.blueprints.timetables_context import (
    _accessible_years,
    _can_manage,
    _class_cycle,
    _class_options,
    _find_conflict,
    _get_entry_or_404,
    _parse_form,
    _redirect_to_week,
    _select_year,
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
