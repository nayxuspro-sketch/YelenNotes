"""Carnet partagé de visites pédagogiques et suivi des actions convenues."""

from __future__ import annotations

from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, PedagogicalVisit
from yelen_notes.security import (
    get_accessible_classes_query,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_view_class,
)

pedagogical_visits_bp = Blueprint("pedagogical_visits", __name__)

FOLLOW_UP_STATUSES = {
    "TO_FOLLOW": "À suivre",
    "IN_PROGRESS": "En cours",
    "COMPLETED": "Réalisé",
}


def _accessible_classes() -> list[AcademicClass]:
    return get_accessible_classes_query(current_user).all()


def _class_or_404(class_id: int) -> AcademicClass:
    academic_class = next((item for item in _accessible_classes() if item.id == class_id), None)
    if academic_class is None:
        abort(404)
    return academic_class


def _visit_or_404(visit_id: int) -> PedagogicalVisit:
    visit = db.session.get(PedagogicalVisit, visit_id)
    if visit is None or not user_can_view_class(current_user, visit.class_id):
        abort(404)
    return visit


def _redirect_to_class(class_id: int):
    return redirect(url_for("pedagogical_visits.index", class_id=class_id))


@pedagogical_visits_bp.route("/accompagnement-pedagogique")
@permission_required("pedagogical_visits.view", module="pedagogical_visits")
def index():
    classes = _accessible_classes()
    requested_class_id = request.args.get("class_id", type=int)
    if request.args.get("class_id") and requested_class_id is None:
        abort(404)
    selected_class = None
    if requested_class_id is not None:
        selected_class = next((item for item in classes if item.id == requested_class_id), None)
        if selected_class is None:
            abort(404)
    elif classes:
        selected_class = classes[0]

    visits = []
    if selected_class:
        visits = PedagogicalVisit.query.filter_by(class_id=selected_class.id).order_by(
            PedagogicalVisit.visit_date.desc(), PedagogicalVisit.id.desc()
        ).all()

    return render_template(
        "academics/pedagogical_visits.html",
        classes=classes,
        selected_class=selected_class,
        visits=visits,
        follow_up_statuses=FOLLOW_UP_STATUSES,
        today=date.today(),
        can_create=has_permission(current_user, "pedagogical_visits.create"),
        can_update=has_permission(current_user, "pedagogical_visits.update"),
    )


@pedagogical_visits_bp.route("/accompagnement-pedagogique/ajouter", methods=["POST"])
@permission_required("pedagogical_visits.create", module="pedagogical_visits")
def create_visit():
    raw_class_id = request.form.get("class_id", "")
    try:
        class_id = int(raw_class_id)
    except (TypeError, ValueError):
        abort(404)
    academic_class = _class_or_404(class_id)

    try:
        visit_date = date.fromisoformat(request.form.get("visit_date", "").strip())
    except ValueError:
        flash("Indiquez une date de visite valide.", "danger")
        return _redirect_to_class(class_id)

    purpose = request.form.get("purpose", "").strip()
    discussion = request.form.get("discussion", "").strip()
    agreed_actions = request.form.get("agreed_actions", "").strip()
    if not purpose or len(purpose) > 160:
        flash("Le sujet de la visite est obligatoire (160 caractères maximum).", "danger")
        return _redirect_to_class(class_id)
    if not discussion or len(discussion) > 8000:
        flash("Résumez les points discutés (8 000 caractères maximum).", "danger")
        return _redirect_to_class(class_id)
    if not agreed_actions or len(agreed_actions) > 8000:
        flash("Consignez les actions convenues (8 000 caractères maximum).", "danger")
        return _redirect_to_class(class_id)

    raw_follow_up_date = request.form.get("follow_up_date", "").strip()
    try:
        follow_up_date = date.fromisoformat(raw_follow_up_date) if raw_follow_up_date else None
    except ValueError:
        flash("La date de suivi n’est pas valide.", "danger")
        return _redirect_to_class(class_id)

    visit = PedagogicalVisit(
        establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id,
        class_id=academic_class.id,
        visit_date=visit_date,
        purpose=purpose,
        discussion=discussion,
        agreed_actions=agreed_actions,
        follow_up_date=follow_up_date,
        follow_up_status="TO_FOLLOW",
        created_by_id=current_user.id,
        updated_by_id=current_user.id,
    )
    db.session.add(visit)
    db.session.flush()
    record_audit_log(
        "PEDAGOGICAL_VISIT_CREATE",
        f"Visite pédagogique consignée pour la classe {academic_class.name}",
        module="pedagogical_visits",
        establishment_id=visit.establishment_id,
        target_type="pedagogical_visit",
        target_id=visit.id,
        details={"class_id": academic_class.id, "visit_date": visit_date.isoformat()},
    )
    db.session.commit()
    flash("La visite et les actions convenues sont partagées avec les personnes autorisées de la classe.", "success")
    return _redirect_to_class(academic_class.id)


@pedagogical_visits_bp.route("/accompagnement-pedagogique/<int:visit_id>/suivi", methods=["POST"])
@permission_required("pedagogical_visits.update", module="pedagogical_visits")
def update_follow_up(visit_id: int):
    visit = _visit_or_404(visit_id)
    status = request.form.get("follow_up_status", "")
    if status not in FOLLOW_UP_STATUSES:
        abort(400)
    raw_follow_up_date = request.form.get("follow_up_date", "").strip()
    try:
        follow_up_date = date.fromisoformat(raw_follow_up_date) if raw_follow_up_date else None
    except ValueError:
        flash("La date de suivi n’est pas valide.", "danger")
        return _redirect_to_class(visit.class_id)
    note = request.form.get("follow_up_note", "").strip()
    if len(note) > 1500:
        flash("Le point de suivi ne peut pas dépasser 1 500 caractères.", "danger")
        return _redirect_to_class(visit.class_id)

    old_status = visit.follow_up_status
    visit.follow_up_status = status
    visit.follow_up_date = follow_up_date
    visit.follow_up_note = note
    visit.updated_by_id = current_user.id
    record_audit_log(
        "PEDAGOGICAL_VISIT_FOLLOW_UP",
        f"Suivi mis à jour pour une visite de la classe {visit.academic_class.name}",
        module="pedagogical_visits",
        establishment_id=visit.establishment_id,
        target_type="pedagogical_visit",
        target_id=visit.id,
        details={"from_status": old_status, "to_status": status},
    )
    db.session.commit()
    flash("Le suivi partagé a été mis à jour.", "success")
    return _redirect_to_class(visit.class_id)
