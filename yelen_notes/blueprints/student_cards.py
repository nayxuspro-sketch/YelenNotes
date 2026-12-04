"""Cartes scolaires : module réservé aux licences réseau MULTIPOSTE."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, ClassEnrollment, Establishment, EstablishmentSettings, SchoolYear, Student
from yelen_notes.security import get_accessible_classes_query, permission_required, user_can_edit_class_students
from yelen_notes.services.student_card_service import (
    PhotoValidationError,
    make_student_cards_pdf,
    photo_path,
    stamp_path,
    store_official_stamp,
    store_student_photo,
)

student_cards_bp = Blueprint("student_cards", __name__, url_prefix="/cartes-identite")


def multiposte_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        evaluation = getattr(g, "runtime_license_evaluation", None)
        if not (evaluation and evaluation.allowed and evaluation.license_type == "MULTIPOSTE"):
            return render_template("student_cards/license_required.html"), 403
        return view(*args, **kwargs)
    return wrapped


def _accessible_classes(year_id=None):
    query = get_accessible_classes_query(current_user, year_id)
    return query.order_by(AcademicClass.display_order, AcademicClass.name).all()


def _student_enrollments(student_id):
    return (ClassEnrollment.query.join(AcademicClass)
            .filter(ClassEnrollment.student_id == student_id)
            .order_by(ClassEnrollment.id.desc()).all())


@student_cards_bp.route("/", methods=["GET"])
@login_required
@multiposte_required
@permission_required("student_cards.view", module="student_cards")
def index():
    year_id = request.args.get("year_id", type=int)
    class_id = request.args.get("class_id", type=int)
    years = SchoolYear.query.order_by(SchoolYear.start_date.desc(), SchoolYear.id.desc()).all()
    all_accessible = _accessible_classes()
    allowed_year_ids = {c.school_year_id for c in all_accessible}
    years = [year for year in years if year.id in allowed_year_ids]
    if not year_id:
        selected = get_selected_school_year()
        year_id = selected.id if selected and selected.id in allowed_year_ids else (years[0].id if years else None)
    classes = _accessible_classes(year_id) if year_id else []
    selected_class = next((c for c in classes if c.id == class_id), None)
    enrollments = []
    q = (request.args.get("q") or "").strip()
    if selected_class:
        query = ClassEnrollment.query.join(Student).filter(
            ClassEnrollment.class_id == selected_class.id,
            ClassEnrollment.is_active.is_(True),
        )
        if q:
            pattern = f"%{q}%"
            query = query.filter(or_(Student.last_name.ilike(pattern), Student.first_names.ilike(pattern), Student.unique_code.ilike(pattern)))
        enrollments = query.order_by(ClassEnrollment.roll_number, Student.last_name).all()
    paths = current_app.config["RUNTIME_PATHS"]
    return render_template("student_cards/index.html", years=years, year_id=year_id, classes=classes,
                           selected_class=selected_class, enrollments=enrollments, q=q,
                           photo_path=lambda sid: photo_path(paths, sid),
                           stamp_file=(stamp_path(paths, selected_class.id)
                                       if selected_class else None))


@student_cards_bp.route("/photo/<int:student_id>", methods=["GET"])
@login_required
@multiposte_required
@permission_required("student_cards.view", module="student_cards")
def photo_view(student_id):
    student = db.get_or_404(Student, student_id)
    enrollments = _student_enrollments(student.id)
    if not any(enrollment.class_id in {c.id for c in _accessible_classes(enrollment.academic_class.school_year_id)} for enrollment in enrollments):
        abort(403)
    path = photo_path(current_app.config["RUNTIME_PATHS"], student.id)
    if not path.is_file():
        abort(404)
    response = send_file(path, mimetype="image/jpeg", conditional=True)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@student_cards_bp.route("/cachet/<int:class_id>", methods=["GET"])
@login_required
@multiposte_required
@permission_required("student_cards.view", module="student_cards")
def stamp_view(class_id):
    academic_class = next((row for row in _accessible_classes() if row.id == class_id), None)
    if academic_class is None:
        abort(403)
    path = stamp_path(current_app.config["RUNTIME_PATHS"], academic_class.id)
    if not path.is_file():
        abort(404)
    response = send_file(path, mimetype="image/png", conditional=True)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@student_cards_bp.route("/cachet/<int:class_id>", methods=["POST"])
@login_required
@multiposte_required
@permission_required("student_cards.update", module="student_cards")
def upload_stamp(class_id):
    academic_class = next((row for row in _accessible_classes() if row.id == class_id), None)
    if academic_class is None or not user_can_edit_class_students(current_user, academic_class):
        abort(403)
    uploaded = request.files.get("stamp")
    if not uploaded or not uploaded.filename:
        flash("Choisissez l’image scannée du cachet.", "warning")
    else:
        try:
            store_official_stamp(current_app.config["RUNTIME_PATHS"], academic_class.id, uploaded)
            flash("Cachet officiel enregistré.", "success")
        except PhotoValidationError as exc:
            flash(str(exc), "danger")
    return redirect(url_for("student_cards.index", year_id=academic_class.school_year_id,
                            class_id=academic_class.id))


@student_cards_bp.route("/photo/<int:student_id>", methods=["POST"])
@login_required
@multiposte_required
@permission_required("student_cards.update", module="student_cards")
def upload_photo(student_id):
    student = db.get_or_404(Student, student_id)
    enrollment = next((row for row in _student_enrollments(student.id) if user_can_edit_class_students(current_user, row.academic_class)), None)
    if not enrollment:
        abort(403)
    uploaded = request.files.get("photo")
    if not uploaded or not uploaded.filename:
        flash("Choisissez une image JPG, JPEG ou PNG.", "warning")
    else:
        try:
            store_student_photo(current_app.config["RUNTIME_PATHS"], student.id, uploaded)
            flash("Photo enregistrée et optimisée.", "success")
        except PhotoValidationError as exc:
            flash(str(exc), "danger")
    return redirect(request.referrer or url_for("student_cards.index", year_id=enrollment.academic_class.school_year_id, class_id=enrollment.class_id))


@student_cards_bp.route("/photo/<int:student_id>/supprimer", methods=["POST"])
@login_required
@multiposte_required
@permission_required("student_cards.update", module="student_cards")
def delete_photo(student_id):
    student = db.get_or_404(Student, student_id)
    path = photo_path(current_app.config["RUNTIME_PATHS"], student.id)
    # Vérifier l'accès via une inscription autorisée avant de toucher au fichier.
    enrollment = next((row for row in _student_enrollments(student.id) if user_can_edit_class_students(current_user, row.academic_class)), None)
    if not enrollment:
        abort(403)
    path.unlink(missing_ok=True)
    flash("Photo supprimée.", "success")
    return redirect(request.referrer or url_for("student_cards.index", year_id=enrollment.academic_class.school_year_id, class_id=enrollment.class_id))


@student_cards_bp.route("/generer", methods=["POST"])
@login_required
@multiposte_required
@permission_required("student_cards.print", module="student_cards")
def generate():
    year_id = request.form.get("year_id", type=int)
    class_id = request.form.get("class_id", type=int)
    classes = _accessible_classes(year_id) if year_id else []
    selected_class = next((c for c in classes if c.id == class_id), None)
    if not selected_class:
        abort(403)
    ids = {int(value) for value in request.form.getlist("enrollment_ids") if value.isdigit()}
    if not ids:
        flash("Sélectionnez au moins un élève.", "warning")
        return redirect(url_for("student_cards.index", year_id=year_id, class_id=class_id))
    enrollments = ClassEnrollment.query.filter(
        ClassEnrollment.id.in_(ids), ClassEnrollment.class_id == selected_class.id,
        ClassEnrollment.is_active.is_(True),
    ).join(Student).order_by(ClassEnrollment.roll_number, Student.last_name).all()
    if not enrollments:
        abort(400)
    establishment_id = selected_class.establishment_id or selected_class.school_year.establishment_id
    establishment = db.session.get(Establishment, establishment_id) if establishment_id else None
    establishment_settings = EstablishmentSettings.get_singleton()
    pdf = make_student_cards_pdf(enrollments, current_app.config["RUNTIME_PATHS"],
                                 establishment, establishment_settings)
    return send_file(__import__("io").BytesIO(pdf), mimetype="application/pdf", as_attachment=False,
                     download_name=f"cartes-{selected_class.school_year.label}-{selected_class.name}.pdf")
