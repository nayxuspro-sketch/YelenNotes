"""Suivi de la couverture du programme, disponible entièrement hors ligne."""

from __future__ import annotations

from datetime import date
import re
import unicodedata

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.services.class_titular_service import class_titular_display

from yelen_notes.models import (
    AcademicClass,
    CurriculumCoverageEntry,
    EstablishmentSettings,
    SchoolYear,
    Subject,
    TeacherClassAssignment,
)
from yelen_notes.services.educational_cycles import cycle_director_for
from yelen_notes.security import (
    get_accessible_classes_query,
    get_accessible_years_query,
    has_any_permission,
    has_permission,
    is_strictly_scoped_teacher,
    is_subject_limited_teacher_for_class,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_view_class,
    user_can_view_subject,
)

curriculum_coverage_bp = Blueprint("curriculum_coverage", __name__)

STATUS_LABELS = {
    "NOT_TAUGHT": "Non abordée",
    "COVERED": "Abordée",
    "TO_REVIEW": "À reprendre",
}
STATUS_BADGES = {
    "NOT_TAUGHT": "text-bg-secondary",
    "COVERED": "text-bg-success",
    "TO_REVIEW": "text-bg-warning",
}


def _normalise_school_label(value: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.casefold().replace("_", " ").replace("-", " ").split())


def _is_primary_class(academic_class: AcademicClass | None) -> bool:
    if academic_class is None:
        return False
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    cycle = _normalise_school_label(cycle_name)
    words = set(cycle.split())
    if "primaire" in words or "primary" in words:
        return "post" not in words
    if "secondaire" in words or "secondary" in words or "college" in words or "lycee" in words:
        return False

    level = _normalise_school_label(academic_class.level_label or academic_class.name)
    if re.match(r"^(?:ci|cp(?:1|2)?|ce[12]|cm[12])(?:\b|$)", level):
        return True
    if re.match(r"^(?:6e|5e|4e|3e|2nde|seconde|premiere|terminale)(?:\b|$)", level):
        return False
    return not cycle


def _class_signatories(
    academic_class: AcademicClass,
    subjects: list[Subject],
    settings: EstablishmentSettings,
) -> tuple[bool, list[dict[str, str]]]:
    is_primary = _is_primary_class(academic_class)
    signatories = []
    if is_primary:
        signatories.append({
            "role": "Titulaire de la classe",
            "name": class_titular_display(academic_class),
        })
    else:
        for subject in subjects:
            teacher_name = (
                subject.teacher.full_name if subject.teacher
                else subject.titulaire.full_name if subject.titulaire
                else "Enseignant(e) non affecté(e)"
            )
            signatories.append({"role": "Enseignant(e)", "subject": subject.name, "name": teacher_name})

    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    if not cycle_name and is_primary:
        cycle_name = "Primaire"
    director = cycle_director_for(
        settings,
        cycle_name,
        establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or 1,
    )
    signatories.append({
        "role": director["title"] if director else "Responsable de cycle",
        "name": director["name"] if director and director.get("name") else "Responsable de cycle non renseigné",
        "is_cycle_director": True,
    })
    return is_primary, signatories


def _selected_context():
    years = get_accessible_years_query(current_user).order_by(
        SchoolYear.start_date.desc(), SchoolYear.id.desc()
    ).all()
    requested_year_id = request.values.get("year_id", type=int)
    if requested_year_id is not None:
        selected_year = next((year for year in years if year.id == requested_year_id), None)
        if selected_year is None:
            abort(404)
    else:
        active_year = get_selected_school_year()
        selected_year = active_year if active_year in years else (years[0] if years else None)

    classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year is not None
        else []
    )
    requested_class_id = request.values.get("class_id", type=int)
    if requested_class_id is not None:
        selected_class = next((item for item in classes if item.id == requested_class_id), None)
        if selected_class is None:
            abort(404)
    else:
        selected_class = classes[0] if classes else None

    return years, selected_year, classes, selected_class


def _can_edit_coverage(academic_class: AcademicClass, subject: Subject) -> bool:
    if (
        not academic_class.is_active
        or academic_class.school_year.is_closed
        or subject.class_id != academic_class.id
        or not user_can_access_establishment(
            current_user,
            academic_class.establishment_id or academic_class.school_year.establishment_id,
        )
    ):
        return False

    if not has_permission(current_user, "curriculum_coverage.update"):
        return False

    if is_strictly_scoped_teacher(current_user):
        assignment = TeacherClassAssignment.query.filter_by(
            user_id=current_user.id,
            class_id=academic_class.id,
        ).first()
        if (
            assignment is None
            or not assignment.can_edit_grades
            or not has_any_permission(current_user, "grades.create", "grades.update")
        ):
            return False
        if (
            is_subject_limited_teacher_for_class(current_user, academic_class)
            and subject.teacher_id != current_user.id
        ):
            return False
        return True

    return has_any_permission(
        current_user,
        "classes.update",
        "subjects.update",
        "grades.create",
        "grades.update",
    )


def _entry_or_404(entry_id: int) -> CurriculumCoverageEntry:
    entry = db.session.get(CurriculumCoverageEntry, entry_id)
    if (
        entry is None
        or not user_can_view_class(current_user, entry.class_id)
        or not user_can_view_subject(current_user, entry.subject)
    ):
        abort(404)
    return entry


def _redirect_to_class(academic_class: AcademicClass):
    return redirect(
        url_for(
            "curriculum_coverage.overview",
            year_id=academic_class.school_year_id,
            class_id=academic_class.id,
        )
    )


def _topic_exists(class_id: int, subject_id: int, topic: str, *, exclude_id: int | None = None) -> bool:
    entries = CurriculumCoverageEntry.query.filter_by(class_id=class_id, subject_id=subject_id).all()
    return any(
        entry.topic.strip().casefold() == topic.strip().casefold()
        for entry in entries
        if entry.id != exclude_id
    )


@curriculum_coverage_bp.route("/couverture-programme")
@permission_required("classes.view", module="classes")
@permission_required("curriculum_coverage.view", module="curriculum_coverage")
def overview():
    years, selected_year, classes, selected_class = _selected_context()
    subjects = []
    entries = []
    entry_editable: dict[int, bool] = {}
    can_add = False
    print_subject = None
    raw_print_subject_id = request.args.get("print_subject_id")
    requested_print_subject_id = request.args.get("print_subject_id", type=int)
    if raw_print_subject_id and requested_print_subject_id is None:
        abort(404)
    print_mode = requested_print_subject_id is not None
    if print_mode and selected_class is None:
        abort(404)
    settings = EstablishmentSettings.get_singleton()

    if selected_class is not None:
        subjects = [
            subject
            for subject in Subject.query.filter_by(class_id=selected_class.id, is_active=True)
            .order_by(Subject.display_order, Subject.name)
            .all()
            if user_can_view_subject(current_user, subject)
        ]
        if print_mode:
            if _is_primary_class(selected_class):
                abort(404)
            print_subject = next(
                (subject for subject in subjects if subject.id == requested_print_subject_id),
                None,
            )
            if print_subject is None:
                abort(404)
            subjects = [print_subject]

        entry_query = CurriculumCoverageEntry.query.join(Subject).filter(
            CurriculumCoverageEntry.class_id == selected_class.id
        )
        if print_subject is not None:
            entry_query = entry_query.filter(CurriculumCoverageEntry.subject_id == print_subject.id)
        entries = entry_query.order_by(
            Subject.display_order, Subject.name, CurriculumCoverageEntry.topic
        ).all()
        entry_editable = {
            entry.id: _can_edit_coverage(selected_class, entry.subject) for entry in entries
        }
        can_add = any(_can_edit_coverage(selected_class, subject) for subject in subjects)

    counts = {status: sum(entry.status == status for entry in entries) for status in STATUS_LABELS}
    total = len(entries)
    covered_percent = round(counts["COVERED"] * 100 / total) if total else 0
    is_primary_class, signatories = (
        _class_signatories(selected_class, subjects, settings) if selected_class else (False, [])
    )
    cycle_label = ""
    if selected_class:
        cycle_label = (
            selected_class.cycle_name
            or (selected_class.educational_cycle.name if selected_class.educational_cycle else "")
            or selected_class.level_label
            or ""
        )

    return render_template(
        "academics/curriculum_coverage.html",
        years=years,
        selected_year=selected_year,
        classes=classes,
        selected_class=selected_class,
        subjects=subjects,
        entries=entries,
        entry_editable=entry_editable,
        can_add=can_add,
        can_edit_subject={
            subject.id: _can_edit_coverage(selected_class, subject)
            for subject in subjects
        } if selected_class else {},
        status_labels=STATUS_LABELS,
        status_badges=STATUS_BADGES,
        counts=counts,
        total=total,
        covered_percent=covered_percent,
        settings=settings,
        cycle_label=cycle_label,
        is_primary_class=is_primary_class,
        signatories=signatories,
        print_mode=print_mode,
        print_subject=print_subject,
        printed_on=date.today(),
    )


@curriculum_coverage_bp.route("/couverture-programme/ajouter", methods=["POST"])
@permission_required("classes.view", module="classes")
@permission_required("curriculum_coverage.view", module="curriculum_coverage")
def add_entry():
    class_id = request.form.get("class_id", type=int)
    academic_class = db.session.get(AcademicClass, class_id) if class_id else None
    if academic_class is None or not user_can_view_class(current_user, academic_class.id):
        abort(404)

    subject_id = request.form.get("subject_id", type=int)
    subject = db.session.get(Subject, subject_id) if subject_id else None
    if subject is None or subject.class_id != academic_class.id or not user_can_view_subject(current_user, subject):
        abort(404)
    if not _can_edit_coverage(academic_class, subject):
        abort(403)

    topic = (request.form.get("topic") or "").strip()
    status = (request.form.get("status") or "NOT_TAUGHT").strip()
    note = (request.form.get("note") or "").strip()
    if not topic or len(topic) > 160:
        flash("Saisissez une notion de 1 à 160 caractères.", "danger")
    elif status not in STATUS_LABELS:
        flash("Choisissez un état valide pour cette notion.", "danger")
    elif len(note) > 240:
        flash("La note ne peut pas dépasser 240 caractères.", "danger")
    elif _topic_exists(academic_class.id, subject.id, topic):
        flash("Cette notion existe déjà pour cette matière et cette classe.", "warning")
    else:
        entry = CurriculumCoverageEntry(
            class_id=academic_class.id,
            subject_id=subject.id,
            topic=topic,
            status=status,
            last_taught_on=date.today() if status == "COVERED" else None,
            note=note,
            created_by_id=current_user.id,
            updated_by_id=current_user.id,
        )
        db.session.add(entry)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            flash("Cette notion existe déjà pour cette matière et cette classe.", "warning")
            return _redirect_to_class(academic_class)
        record_audit_log(
            "CURRICULUM_COVERAGE_CREATE",
            f"Ajout de la notion « {topic} » en {subject.name} ({academic_class.name})",
            module="academics",
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id,
            target_type="CurriculumCoverageEntry",
            target_id=entry.id,
            commit=True,
        )
        flash("Notion ajoutée au suivi du programme.", "success")
    return _redirect_to_class(academic_class)


@curriculum_coverage_bp.route("/couverture-programme/<int:entry_id>/modifier", methods=["POST"])
@permission_required("classes.view", module="classes")
@permission_required("curriculum_coverage.view", module="curriculum_coverage")
def update_entry(entry_id: int):
    entry = _entry_or_404(entry_id)
    if not _can_edit_coverage(entry.academic_class, entry.subject):
        abort(403)

    academic_class = entry.academic_class
    subject = entry.subject
    topic = (request.form.get("topic") or "").strip()
    status = (request.form.get("status") or "").strip()
    note = (request.form.get("note") or "").strip()
    if not topic or len(topic) > 160:
        flash("Saisissez une notion de 1 à 160 caractères.", "danger")
    elif status not in STATUS_LABELS:
        flash("Choisissez un état valide pour cette notion.", "danger")
    elif len(note) > 240:
        flash("La note ne peut pas dépasser 240 caractères.", "danger")
    elif _topic_exists(entry.class_id, entry.subject_id, topic, exclude_id=entry.id):
        flash("Cette notion existe déjà pour cette matière et cette classe.", "warning")
    else:
        previous_topic = entry.topic
        previous_status = entry.status
        entry.topic = topic
        entry.status = status
        entry.note = note
        entry.updated_by_id = current_user.id
        if status == "COVERED" and previous_status != "COVERED":
            entry.last_taught_on = date.today()
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            flash("Cette notion existe déjà pour cette matière et cette classe.", "warning")
            return _redirect_to_class(academic_class)
        record_audit_log(
            "CURRICULUM_COVERAGE_UPDATE",
            f"Notion « {previous_topic} » : {STATUS_LABELS[previous_status]} → {STATUS_LABELS[status]} en {subject.name} ({academic_class.name})",
            module="academics",
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id,
            target_type="CurriculumCoverageEntry",
            target_id=entry.id,
            details={
                "topic_before": previous_topic,
                "topic_after": topic,
                "status_before": previous_status,
                "status_after": status,
            },
            commit=True,
        )
        flash("Suivi de la notion mis à jour.", "success")
    return _redirect_to_class(academic_class)


@curriculum_coverage_bp.route("/couverture-programme/<int:entry_id>/supprimer", methods=["POST"])
@permission_required("classes.view", module="classes")
@permission_required("curriculum_coverage.view", module="curriculum_coverage")
def delete_entry(entry_id: int):
    entry = _entry_or_404(entry_id)
    if not _can_edit_coverage(entry.academic_class, entry.subject):
        abort(403)
    academic_class = entry.academic_class
    record_audit_log(
        "CURRICULUM_COVERAGE_DELETE",
        f"Suppression de la notion « {entry.topic} » en {entry.subject.name} ({academic_class.name})",
        module="academics",
        establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id,
        target_type="CurriculumCoverageEntry",
        target_id=entry.id,
        commit=False,
    )
    db.session.delete(entry)
    db.session.commit()
    flash("Notion retirée du suivi.", "success")
    return _redirect_to_class(academic_class)
