"""Gestion des élèves, historique pluriannuel, import/export Excel et passage d'année (§7 CdC)."""

from __future__ import annotations

from datetime import datetime
import io

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    AcademicClass,
    ClassEnrollment,
    Establishment,
    EstablishmentSettings,
    Grade,
    GradeHistory,
    PaperAssessmentSheet,
    SchoolYear,
    Student,
    StudentAbsenceRecord,
    StudentStatus,
    Subject,
)
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_current_establishment_id,
    has_permission,
    is_strictly_scoped_parent,
    is_strictly_scoped_teacher,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_create_enrollment,
    user_can_edit_class_students,
    user_can_view_class,
    user_can_view_enrollment,
)
from yelen_notes.services.excel_service import export_students_to_excel
from yelen_notes.services.finance_service import financially_blocked_enrollment_ids
from yelen_notes.services.license_feature_service import is_feature_enabled
from yelen_notes.services.educational_cycles import available_cycles
from yelen_notes.services.student_card_service import PhotoValidationError, photo_path, store_student_photo
from yelen_notes.services.student_status_service import (
    StudentStatusError,
    ensure_default_student_statuses,
    normalize_student_status_label,
    replace_enrollment_student_statuses,
    validate_student_status_ids,
)
from yelen_notes.services.student_service import (
    StudentValidationError,
    enroll_registered_student,
    register_student_record,
    update_student_record,
    promote_or_repeat_students,
    renumber_class_alphabetically,
    toggle_enrollment_active_state,
    update_student_and_enrollment,
)

students_bp = Blueprint("students", __name__)


def _network_student_data_enabled() -> bool:
    return is_feature_enabled("network_student_data.emergency_contacts")


def _network_student_family_details_enabled() -> bool:
    return is_feature_enabled("network_student_data.family_details")


def _network_student_photos_enabled() -> bool:
    return is_feature_enabled("network_student_data.photos")


@students_bp.route("/eleves", methods=["GET", "POST"])
@any_permission_required("students.view", "students.create", module="students")
def student_registry():
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))
    if request.method == "GET" and request.args.get("class_id"):
        # Compatibilité des anciens liens profonds vers le registre de classe.
        return students_list()
    if request.method == "POST" and not has_permission(current_user, "students.create"):
        abort(403)

    establishment_id = get_current_establishment_id(current_user)
    selected_year = get_selected_school_year()
    can_create_record = has_permission(current_user, "students.create")
    can_update_record = has_permission(current_user, "students.update")
    network_personal_data_enabled = _network_student_data_enabled()
    network_student_family_details_enabled = _network_student_family_details_enabled()
    network_student_photos_enabled = _network_student_photos_enabled()

    query = Student.query.filter(
        or_(Student.establishment_id == establishment_id, Student.establishment_id.is_(None))
        if establishment_id == 1
        else Student.establishment_id == establishment_id
    )
    accessible_classes = get_accessible_classes_query(current_user).with_entities(AcademicClass.id).subquery()
    if current_user.is_authenticated and current_user.is_active and has_permission(current_user, "students.view"):
        # Les profils enseignants restent limités aux élèves de leurs classes.
        if is_strictly_scoped_teacher(current_user):
            query = query.filter(
                Student.id.in_(
                    db.session.query(ClassEnrollment.student_id).filter(ClassEnrollment.class_id.in_(accessible_classes))
                )
            )
    else:
        query = query.filter(db.false())

    if request.method == "POST":
        last_name = request.form.get("last_name") or ""
        first_names = request.form.get("first_names") or ""
        sex = request.form.get("sex") or ""
        birth_str = (request.form.get("birth_date") or "").strip()
        try:
            birth_date = datetime.strptime(birth_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Veuillez saisir une date de naissance valide.", "danger")
            return redirect(url_for("students.student_registry"))

        network_details = {}
        if network_student_family_details_enabled:
            network_details.update({
                "birth_place": request.form.get("birth_place"),
                "father_name": request.form.get("father_name"),
                "mother_name": request.form.get("mother_name"),
            })
        if network_personal_data_enabled:
            emergency_contact_name = (request.form.get("emergency_contact_name") or "").strip()
            emergency_contact_phone = (request.form.get("emergency_contact_phone") or "").strip()
            if not emergency_contact_name or not emergency_contact_phone:
                flash("La personne à contacter et son numéro de téléphone sont obligatoires.", "danger")
                return redirect(url_for("students.student_registry"))
            network_details.update({
                "emergency_contact_name": emergency_contact_name,
                "emergency_contact_phone": emergency_contact_phone,
            })

        try:
            student = register_student_record(
                establishment_id=establishment_id,
                last_name=last_name,
                first_names=first_names,
                sex=sex,
                birth_date=birth_date,
                **network_details,
                commit=False,
            )
            db.session.flush()
            uploaded_photo = request.files.get("photo")
            if uploaded_photo and uploaded_photo.filename and _network_student_photos_enabled() and has_permission(current_user, "student_cards.update"):
                try:
                    store_student_photo(current_app.config["RUNTIME_PATHS"], student.id, uploaded_photo)
                except PhotoValidationError as exc:
                    flash(str(exc), "warning")
            record_audit_log(
                "STUDENT_CREATE",
                f"Création du dossier élève {student.full_name} (matricule {student.unique_code}), sans inscription de classe",
                target_type="Student",
                target_id=student.id,
                commit=True,
            )
            flash(f"Dossier de {student.full_name} enregistré. Matricule : {student.unique_code}.", "success")
            return redirect(url_for("students.students_list", matricule=student.unique_code))
        except (StudentValidationError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, StudentValidationError) else "Le dossier n'a pas pu être enregistré. Vérifiez les données saisies.", "danger")
            return redirect(url_for("students.student_registry"))

    search_q = (request.args.get("q") or "").strip()
    if search_q:
        like_pat = f"%{search_q}%"
        query = query.filter(or_(Student.last_name.ilike(like_pat), Student.first_names.ilike(like_pat), Student.unique_code.ilike(like_pat)))
    students = query.order_by(Student.last_name, Student.first_names, Student.id.desc()).all()
    return render_template(
        "students/registry.html",
        students=students,
        selected_year=selected_year,
        search_q=search_q,
        can_create_record=can_create_record,
        can_update_record=can_update_record,
        network_personal_data_enabled=network_personal_data_enabled,
        network_student_family_details_enabled=network_student_family_details_enabled,
        network_student_photos_enabled=network_student_photos_enabled,
    )


@students_bp.route("/eleves/dossier/<int:student_id>", methods=["GET", "POST"])
@any_permission_required("students.view", "students.update", module="students")
def student_record_detail(student_id: int):
    if is_strictly_scoped_parent(current_user):
        abort(403)
    student = db.get_or_404(Student, student_id)
    if not user_can_access_establishment(current_user, student.establishment_id):
        abort(403)

    visible_enrollments = [enr for enr in student.enrollments if user_can_view_enrollment(current_user, enr)]
    if is_strictly_scoped_teacher(current_user) and not visible_enrollments:
        abort(403)
    editable_enrollments = [enr for enr in visible_enrollments if user_can_edit_class_students(current_user, enr.academic_class)]
    can_update = has_permission(current_user, "students.update") and (
        not is_strictly_scoped_teacher(current_user) or bool(editable_enrollments)
    )
    network_personal_data_enabled = _network_student_data_enabled()
    network_student_family_details_enabled = _network_student_family_details_enabled()

    if request.method == "POST":
        if not can_update:
            abort(403)
        try:
            birth_date = datetime.strptime((request.form.get("birth_date") or "").strip(), "%Y-%m-%d").date()
        except ValueError:
            flash("Veuillez saisir une date de naissance valide.", "danger")
            return redirect(url_for("students.student_record_detail", student_id=student.id))
        network_fields = {}
        if network_student_family_details_enabled:
            network_fields.update({
                "birth_place": request.form.get("birth_place"),
                "father_name": request.form.get("father_name"),
                "mother_name": request.form.get("mother_name"),
            })
        if network_personal_data_enabled:
            network_fields.update({
                "emergency_contact_name": request.form.get("emergency_contact_name"),
                "emergency_contact_phone": request.form.get("emergency_contact_phone"),
            })
        try:
            changes = update_student_record(
                student=student,
                last_name=request.form.get("last_name") or "",
                first_names=request.form.get("first_names") or "",
                sex=request.form.get("sex") or "",
                birth_date=birth_date,
                **network_fields,
                commit=False,
            )
            record_audit_log(
                "STUDENT_UPDATE",
                f"Modification du dossier élève {student.full_name} ({student.unique_code}) : {', '.join(changes) if changes else 'aucun changement'}",
                target_type="Student",
                target_id=student.id,
                commit=True,
            )
            flash("Le dossier élève a été mis à jour.", "success")
        except StudentValidationError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("students.student_record_detail", student_id=student.id))

    return render_template(
        "students/record_detail.html",
        student=student,
        visible_enrollments=visible_enrollments,
        can_update=can_update,
        network_personal_data_enabled=network_personal_data_enabled,
        network_student_family_details_enabled=network_student_family_details_enabled,
    )


@students_bp.route("/inscriptions", methods=["GET", "POST"])
@any_permission_required("students.view", "enrollments.view", module="students")
def students_list():
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))

    selected_year = get_selected_school_year()
    accessible_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    class_id = request.args.get("class_id", type=int) or request.form.get("class_id", type=int)
    selected_class = None
    if accessible_classes:
        if class_id:
            selected_class = next((c for c in accessible_classes if c.id == class_id), None)
        if selected_class is None:
            selected_class = accessible_classes[0]

    can_edit = user_can_create_enrollment(current_user, selected_class)
    can_edit_students = user_can_edit_class_students(current_user, selected_class)
    enrollable_classes = [cls for cls in accessible_classes if user_can_create_enrollment(current_user, cls)]
    student_statuses = []
    if selected_class is not None:
        establishment_id = selected_class.establishment_id or selected_class.school_year.establishment_id or 1
        student_statuses = ensure_default_student_statuses(establishment_id)

    lookup_code = (request.args.get("matricule") or "").strip()
    lookup_student = None
    existing_year_enrollment = None
    has_existing_year_enrollment = False
    if lookup_code:
        lookup_student = Student.query.filter_by(unique_code=lookup_code).first()
        if lookup_student is not None:
            expected_establishment = (
                selected_class.establishment_id or selected_class.school_year.establishment_id or 1
                if selected_class is not None
                else get_current_establishment_id(current_user)
            )
            if (lookup_student.establishment_id or 1) != expected_establishment:
                lookup_student = None
            elif selected_year is not None:
                existing_year_enrollment = ClassEnrollment.query.filter_by(
                    student_id=lookup_student.id,
                    school_year_id=selected_year.id,
                ).first()
                has_existing_year_enrollment = existing_year_enrollment is not None
                if existing_year_enrollment and not user_can_view_enrollment(current_user, existing_year_enrollment):
                    existing_year_enrollment = None

    if request.method == "POST":
        if not can_edit or selected_class is None:
            record_audit_log(
                "ACCESS_DENIED",
                f"Inscription d'élève refusée sur {request.path} pour {current_user.username} ({current_user.role})",
                commit=True,
            )
            abort(403)

        matricule = (request.form.get("unique_code") or "").strip()
        student = Student.query.filter_by(unique_code=matricule).first() if matricule else None
        if student is None or (student.establishment_id or 1) != (selected_class.establishment_id or selected_class.school_year.establishment_id or 1):
            flash("Aucun dossier élève de cet établissement ne correspond à ce matricule. Enregistrez d'abord l'élève.", "danger")
            return redirect(url_for("students.students_list", class_id=selected_class.id, matricule=matricule))

        roll_number = request.form.get("roll_number", type=int)
        try:
            status_rows = validate_student_status_ids(
                request.form.getlist("student_status_ids"),
                selected_class.establishment_id or selected_class.school_year.establishment_id or 1,
            )
            enrollment = enroll_registered_student(
                student=student,
                academic_class=selected_class,
                roll_number=roll_number,
                schooling_status=request.form.get("schooling_status"),
                repeated_class_detail=request.form.get("repeated_class_detail"),
                observations=request.form.get("observations"),
                commit=False,
            )
            db.session.flush()
            replace_enrollment_student_statuses(enrollment.id, status_rows)
            record_audit_log(
                "ENROLLMENT_CREATE",
                f"Inscription de {student.full_name} ({student.unique_code}) dans {selected_class.name} ({selected_year.label})",
                target_type="ClassEnrollment",
                target_id=enrollment.id,
                commit=True,
            )
            flash(f"{student.full_name} inscrit(e) en {selected_class.name}, n° {enrollment.roll_number}.", "success")
        except (StudentValidationError, StudentStatusError, IntegrityError) as exc:
            db.session.rollback()
            message = str(exc) if isinstance(exc, (StudentValidationError, StudentStatusError)) else "Cette inscription existe déjà ou le numéro d'ordre est utilisé."
            flash(message, "danger")

        return redirect(url_for("students.students_list", class_id=selected_class.id, matricule=matricule))

    # Recherche, filtres actif/inactif et tri (numéro ou alphabétique)
    search_q = (request.args.get("q") or "").strip()
    status_filter = request.args.get("status", "active")
    sort_by = request.args.get("sort", "roll")

    enrollments: list[ClassEnrollment] = []
    if selected_class is not None:
        query = ClassEnrollment.query.join(Student).filter(
            ClassEnrollment.class_id == selected_class.id
        )
        if status_filter == "active":
            query = query.filter(ClassEnrollment.is_active.is_(True))
        elif status_filter == "inactive":
            query = query.filter(ClassEnrollment.is_active.is_(False))

        if search_q:
            like_pat = f"%{search_q}%"
            conds = [
                Student.last_name.ilike(like_pat),
                Student.first_names.ilike(like_pat),
                Student.unique_code.ilike(like_pat),
            ]
            if search_q.isdigit():
                conds.append(ClassEnrollment.roll_number == int(search_q))
            query = query.filter(or_(*conds))

        if sort_by == "alpha":
            query = query.order_by(Student.last_name, Student.first_names, ClassEnrollment.roll_number)
        else:
            query = query.order_by(ClassEnrollment.roll_number, Student.last_name)

        enrollments = query.all()

    return render_template(
        "students/list.html",
        selected_year=selected_year,
        accessible_classes=accessible_classes,
        selected_class=selected_class,
        enrollable_classes=enrollable_classes,
        enrollments=enrollments,
        lookup_code=lookup_code,
        lookup_student=lookup_student,
        existing_year_enrollment=existing_year_enrollment,
        has_existing_year_enrollment=has_existing_year_enrollment,
        search_q=search_q,
        status_filter=status_filter,
        sort_by=sort_by,
        can_edit=can_edit,
        can_edit_students=can_edit_students,
        student_statuses=student_statuses,
    )


@students_bp.route("/eleves/statuts", methods=["GET", "POST"])
@any_permission_required("students.view", "enrollments.view", module="students")
def student_statuses_manage():
    if is_strictly_scoped_parent(current_user):
        abort(403)
    selected_year = get_selected_school_year()
    accessible_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    class_id = request.args.get("class_id", type=int) or request.form.get("class_id", type=int)
    selected_class = next((cls for cls in accessible_classes if cls.id == class_id), None)
    if selected_class is None and accessible_classes:
        selected_class = accessible_classes[0]
    if selected_class is None:
        flash("Aucune classe accessible pour gérer les statuts d'élèves.", "warning")
        return redirect(url_for("students.students_list"))
    if not user_can_edit_class_students(current_user, selected_class):
        abort(403)

    establishment_id = selected_class.establishment_id or selected_class.school_year.establishment_id or 1
    student_statuses = ensure_default_student_statuses(establishment_id)
    if request.method == "POST":
        action = request.form.get("action", "add")
        status_id = request.form.get("status_id", type=int)
        try:
            if action == "add":
                label = normalize_student_status_label(request.form.get("label"))
                if StudentStatus.query.filter(
                    StudentStatus.establishment_id == establishment_id,
                    db.func.lower(StudentStatus.label) == label.lower(),
                ).first():
                    raise StudentStatusError("Ce statut existe déjà dans le catalogue.")
                next_order = max((status.display_order for status in student_statuses), default=0) + 1
                db.session.add(
                    StudentStatus(
                        establishment_id=establishment_id,
                        label=label,
                        display_order=next_order,
                        is_schooling_mandatory=request.form.get("is_schooling_mandatory") == "1",
                    )
                )
                db.session.commit()
                flash(f"Statut « {label} » ajouté.", "success")
            elif action in {"rename", "toggle"}:
                status = StudentStatus.query.filter_by(id=status_id, establishment_id=establishment_id).first()
                if status is None:
                    raise StudentStatusError("Statut introuvable dans cet établissement.")
                if action == "rename":
                    label = normalize_student_status_label(request.form.get("label"))
                    duplicate = StudentStatus.query.filter(
                        StudentStatus.establishment_id == establishment_id,
                        db.func.lower(StudentStatus.label) == label.lower(),
                        StudentStatus.id != status.id,
                    ).first()
                    if duplicate:
                        raise StudentStatusError("Ce statut existe déjà dans le catalogue.")
                    status.label = label
                    status.is_schooling_mandatory = request.form.get("is_schooling_mandatory") == "1"
                    db.session.commit()
                    flash("Statut et règle de scolarité obligatoire mis à jour.", "success")
                else:
                    status.is_active = not status.is_active
                    db.session.commit()
                    flash("Statut activé." if status.is_active else "Statut désactivé.", "success")
            else:
                raise StudentStatusError("Action de gestion inconnue.")
        except (StudentStatusError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, StudentStatusError) else "Ce statut existe déjà.", "danger")
        return redirect(url_for("students.student_statuses_manage", class_id=selected_class.id))

    student_statuses = StudentStatus.query.filter_by(establishment_id=establishment_id).order_by(
        StudentStatus.display_order, StudentStatus.id
    ).all()
    return render_template(
        "students/statuses.html",
        student_statuses=student_statuses,
        selected_class=selected_class,
        accessible_classes=accessible_classes,
    )


@students_bp.route("/eleves/liste-alphabetique")
@permission_required("students.view", module="students")
def alphabetical_class_list():
    """Liste alphabétique imprimable et statistiques d'effectifs par genre et âge."""
    class_id = request.args.get("class_id", type=int)
    selected_year = get_selected_school_year()
    accessible_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year else []
    )
    selected_class = next((cls for cls in accessible_classes if cls.id == class_id), None)
    if selected_class is None:
        if class_id:
            abort(403)
        selected_class = accessible_classes[0] if accessible_classes else None

    enrollments = []
    gender_stats = {"F": 0, "M": 0}
    age_stats = {}
    if selected_class:
        enrollments = (
            ClassEnrollment.query.join(Student)
            .filter(ClassEnrollment.class_id == selected_class.id, ClassEnrollment.is_active.is_(True))
            .order_by(Student.last_name, Student.first_names, ClassEnrollment.roll_number)
            .all()
        )
        for enrollment in enrollments:
            student = enrollment.student
            gender = student.sex if student.sex in ("F", "M") else "—"
            if gender in gender_stats:
                gender_stats[gender] += 1
            age = student.age_at(selected_class.school_year.age_reference_date)
            if age not in age_stats:
                age_stats[age] = {"F": 0, "M": 0, "total": 0}
            if gender in ("F", "M"):
                age_stats[age][gender] += 1
            age_stats[age]["total"] += 1

    establishment = None
    establishment_settings = EstablishmentSettings.get_singleton()
    if selected_class:
        establishment_id = selected_class.establishment_id or selected_class.school_year.establishment_id
        establishment = db.session.get(Establishment, establishment_id) if establishment_id else None

    return render_template(
        "students/alphabetical_class_list.html",
        accessible_classes=accessible_classes,
        selected_class=selected_class,
        enrollments=enrollments,
        gender_stats=gender_stats,
        age_stats=sorted(age_stats.items()),
        establishment=establishment,
        establishment_settings=establishment_settings,
    )


@students_bp.route("/eleves/<int:enrollment_id>", methods=["GET", "POST"])
@permission_required("students.view", module="students")
def student_detail(enrollment_id: int):
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    ac = enrollment.academic_class
    if not user_can_view_enrollment(current_user, enrollment):
        record_audit_log(
            "ACCESS_DENIED",
            f"Accès refusé à la fiche élève {enrollment_id} ({ac.name}) pour {current_user.username}",
            module="students",
            status="DENIED",
            commit=True,
        )
        abort(403)

    can_edit = user_can_edit_class_students(current_user, ac)
    network_personal_data_enabled = _network_student_data_enabled()
    network_student_family_details_enabled = _network_student_family_details_enabled()
    can_toggle_status = (
        has_permission(current_user, "students.delete")
        and user_can_access_establishment(current_user, ac.establishment_id)
        and not ac.school_year.is_closed
    )
    student = enrollment.student
    student_statuses = ensure_default_student_statuses(
        ac.establishment_id or ac.school_year.establishment_id or 1
    )

    # Navigation rapide précédent / suivant dans la classe (uniquement si accès à la liste de classe)
    ordered_class_ids = (
        [
            row_id
            for (row_id,) in db.session.query(ClassEnrollment.id)
            .join(Student)
            .filter(ClassEnrollment.class_id == ac.id, ClassEnrollment.is_active.is_(True))
            .order_by(ClassEnrollment.roll_number, Student.last_name, ClassEnrollment.id)
            .all()
        ]
        if user_can_view_class(current_user, ac.id)
        else []
    )
    prev_enrollment_id = None
    next_enrollment_id = None
    if enrollment.id in ordered_class_ids:
        idx = ordered_class_ids.index(enrollment.id)
        if idx > 0:
            prev_enrollment_id = ordered_class_ids[idx - 1]
        if idx + 1 < len(ordered_class_ids):
            next_enrollment_id = ordered_class_ids[idx + 1]

    if request.method == "POST":
        if not can_edit:
            record_audit_log(
                "ACCESS_DENIED",
                f"Modification refusée sur la fiche élève {enrollment_id} ({ac.name}) pour {current_user.username}",
                commit=True,
            )
            abort(403)

        current_status_ids = {status.id for status in enrollment.student_statuses}
        try:
            selected_statuses = validate_student_status_ids(
                request.form.getlist("student_status_ids"),
                ac.establishment_id or ac.school_year.establishment_id or 1,
                previously_assigned_ids=current_status_ids,
            )
            changes = update_student_and_enrollment(
                enrollment=enrollment,
                last_name=student.last_name,
                first_names=student.first_names,
                sex=student.sex,
                birth_date=student.birth_date,
                roll_number=request.form.get("roll_number", type=int),
                unique_code=student.unique_code,
                schooling_status=request.form.get("schooling_status"),
                repeated_class_detail=request.form.get("repeated_class_detail"),
                observations=request.form.get("observations"),
                commit=False,
            )
        except (StudentValidationError, StudentStatusError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

        replace_enrollment_student_statuses(enrollment.id, selected_statuses)
        record_audit_log(
            "STUDENT_UPDATE",
            f"Modification de l'identité/fiche de l'élève {student.full_name} ({ac.name})",
            target_type="ClassEnrollment",
            target_id=enrollment.id,
            details={"changes": changes} if changes else None,
            commit=True,
        )
        flash("Identité et informations de l'élève mises à jour.", "success")
        if request.form.get("action") == "save_and_next" and next_enrollment_id:
            return redirect(url_for("students.student_detail", enrollment_id=next_enrollment_id))
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    history_enrollments = (
        ClassEnrollment.query.join(AcademicClass)
        .join(SchoolYear)
        .filter(ClassEnrollment.student_id == student.id)
        .order_by(SchoolYear.label.desc())
        .all()
    )
    return render_template(
        "students/detail.html",
        enrollment=enrollment,
        student=student,
        academic_class=ac,
        history_enrollments=history_enrollments,
        can_edit=can_edit,
        can_toggle_status=can_toggle_status,
        prev_enrollment_id=prev_enrollment_id,
        next_enrollment_id=next_enrollment_id,
        student_statuses=student_statuses,
        network_personal_data_enabled=network_personal_data_enabled,
        network_student_family_details_enabled=network_student_family_details_enabled,
        student_photo_file=photo_path(current_app.config["RUNTIME_PATHS"], student.id),
    )


@students_bp.route("/eleves/inscriptions/<int:enrollment_id>/corriger-classe", methods=["GET", "POST"])
@permission_required("enrollments.update", module="enrollments")
def correct_enrollment_class(enrollment_id: int):
    """Déplace une inscription erronée dans une autre classe de la même année sans recréer son historique."""
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    source_class = enrollment.academic_class
    if not user_can_edit_class_students(current_user, source_class):
        abort(403)
    if source_class.school_year.is_closed:
        flash("Impossible de corriger une inscription appartenant à une année scolaire clôturée.", "danger")
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    # Les évaluations papier signées gardent une référence à leur classe d'origine et nécessitent un traitement dédié.
    has_paper_assessment_sheet = PaperAssessmentSheet.query.filter_by(enrollment_id=enrollment.id).first() is not None
    if has_paper_assessment_sheet:
        flash(
            "Cette inscription possède une grille d’évaluation papier. Traitez d’abord cette évaluation avant de corriger la classe.",
            "warning",
        )
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    relevant_subject_ids = {
        subject_id
        for (subject_id,) in db.session.query(Grade.subject_id).filter_by(enrollment_id=enrollment.id).all()
    }
    relevant_subject_ids.update(
        subject_id
        for (subject_id,) in db.session.query(StudentAbsenceRecord.subject_id)
        .filter(
            StudentAbsenceRecord.enrollment_id == enrollment.id,
            StudentAbsenceRecord.subject_id.is_not(None),
        )
        .all()
    )
    source_subjects = (
        Subject.query.filter(
            Subject.id.in_(relevant_subject_ids),
            Subject.class_id == source_class.id,
        ).order_by(Subject.display_order, Subject.name).all()
        if relevant_subject_ids
        else []
    )
    if len(source_subjects) != len(relevant_subject_ids):
        flash("Les matières liées aux notes ou absences de cette inscription sont incohérentes. Demandez une vérification avant le transfert.", "danger")
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    target_classes = [
        cls
        for cls in AcademicClass.query.filter_by(
            school_year_id=source_class.school_year_id,
            is_active=True,
        ).order_by(AcademicClass.display_order, AcademicClass.name)
        .all()
        if cls.id != source_class.id and user_can_edit_class_students(current_user, cls)
    ]
    target_class = None
    target_subjects = []
    default_subject_mapping: dict[int, int] = {}
    if request.method == "POST":
        target_class_id = request.form.get("target_class_id", type=int)
        target_class = next((cls for cls in target_classes if cls.id == target_class_id), None)
        if target_class is None:
            flash("Choisissez une classe d’accueil autorisée dans la même année scolaire.", "danger")
            return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id))
        target_subjects = Subject.query.filter_by(class_id=target_class.id).order_by(Subject.display_order, Subject.name).all()
        target_subject_by_id = {subject.id: subject for subject in target_subjects}

        subject_mapping: dict[int, Subject] = {}
        for source_subject in source_subjects:
            mapped_id = request.form.get(f"subject_map_{source_subject.id}", type=int)
            mapped_subject = target_subject_by_id.get(mapped_id)
            if mapped_subject is None:
                flash(f"Associez la matière « {source_subject.name} » à une matière de la classe d’accueil.", "danger")
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))
            subject_mapping[source_subject.id] = mapped_subject
        if len({subject.id for subject in subject_mapping.values()}) != len(subject_mapping):
            flash("Chaque matière source doit être associée à une matière différente de la classe d’accueil.", "danger")
            return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))

        source_subjects_by_id = {subject.id: subject for subject in source_subjects}
        grade_rows = Grade.query.filter_by(enrollment_id=enrollment.id).all()
        for grade in grade_rows:
            mapped_subject = subject_mapping.get(grade.subject_id)
            if mapped_subject is None:
                flash("Une matière utilisée par une note n’est pas associée à la classe d’accueil.", "danger")
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))
            if grade.numeric_value is not None and not (mapped_subject.min_score <= grade.numeric_value <= mapped_subject.max_score):
                flash(
                    f"La note {grade.numeric_value} de « {source_subjects_by_id[grade.subject_id].name} » "
                    f"n’est pas compatible avec le barème de « {mapped_subject.name} ».",
                    "danger",
                )
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))
            collision = Grade.query.filter(
                Grade.enrollment_id == enrollment.id,
                Grade.period_id == grade.period_id,
                Grade.subject_id == mapped_subject.id,
                Grade.id != grade.id,
            ).first()
            if collision is not None:
                flash("Le transfert créerait deux notes pour la même matière et la même période. Vérifiez les notes avant de continuer.", "danger")
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))

        raw_roll_number = (request.form.get("roll_number") or "").strip()
        if raw_roll_number:
            try:
                new_roll_number = int(raw_roll_number)
            except ValueError:
                flash("Le numéro d’ordre doit être un entier positif.", "danger")
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))
            if new_roll_number <= 0:
                flash("Le numéro d’ordre doit être un entier positif.", "danger")
                return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))
        else:
            new_roll_number = max(
                (row.roll_number for row in ClassEnrollment.query.filter_by(class_id=target_class.id).all()),
                default=0,
            ) + 1

        roll_in_use = ClassEnrollment.query.filter(
            ClassEnrollment.class_id == target_class.id,
            ClassEnrollment.roll_number == new_roll_number,
            ClassEnrollment.id != enrollment.id,
        ).first()
        if roll_in_use is not None:
            flash(f"Le numéro d’ordre {new_roll_number} est déjà utilisé dans {target_class.name}.", "danger")
            return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id, target_class_id=target_class.id))

        old_class_name = source_class.name
        old_roll_number = enrollment.roll_number
        try:
            # Réaffecter les notes et leurs traces vers les matières explicitement choisies;
            # l'identifiant d'inscription ne change pas, donc les observations et paiements restent attachés.
            for grade in grade_rows:
                grade.subject_id = subject_mapping[grade.subject_id].id
            for source_subject_id, mapped_subject in subject_mapping.items():
                GradeHistory.query.filter_by(
                    enrollment_id=enrollment.id,
                    subject_id=source_subject_id,
                ).update({"subject_id": mapped_subject.id}, synchronize_session=False)
                StudentAbsenceRecord.query.filter_by(
                    enrollment_id=enrollment.id,
                    subject_id=source_subject_id,
                ).update({"subject_id": mapped_subject.id}, synchronize_session=False)
            enrollment.class_id = target_class.id
            enrollment.roll_number = new_roll_number
            db.session.flush()
            record_audit_log(
                "ENROLLMENT_CLASS_CORRECTION",
                f"Correction de classe de {enrollment.student.full_name} : {old_class_name} -> {target_class.name} ({source_class.school_year.label})",
                target_type="ClassEnrollment",
                target_id=enrollment.id,
                details={
                    "source_class_id": source_class.id,
                    "target_class_id": target_class.id,
                    "old_roll_number": old_roll_number,
                    "new_roll_number": new_roll_number,
                    "subject_mapping": {
                        source_subjects_by_id[src_id].name: mapped.name
                        for src_id, mapped in subject_mapping.items()
                    },
                    "enrollment_id_preserved": True,
                },
                commit=True,
            )
        except IntegrityError:
            db.session.rollback()
            flash("La correction n’a pas pu être enregistrée. Vérifiez le numéro d’ordre et les matières choisies.", "danger")
            return redirect(url_for("students.correct_enrollment_class", enrollment_id=enrollment.id))

        flash(
            f"Inscription corrigée : {enrollment.student.full_name} est maintenant dans {target_class.name}. "
            "Les notes, observations et historique de l’inscription ont été conservés.",
            "success",
        )
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    selected_target_id = request.args.get("target_class_id", type=int)
    target_class = next((cls for cls in target_classes if cls.id == selected_target_id), None)
    if target_class is None and target_classes:
        target_class = target_classes[0]
    if target_class is not None:
        target_subjects = Subject.query.filter_by(class_id=target_class.id).order_by(Subject.display_order, Subject.name).all()
        targets_by_name = {subject.name.strip().casefold(): subject.id for subject in target_subjects}
        default_subject_mapping = {
            source_subject.id: targets_by_name[source_subject.name.strip().casefold()]
            for source_subject in source_subjects
            if source_subject.name.strip().casefold() in targets_by_name
        }

    return render_template(
        "students/class_transfer.html",
        enrollment=enrollment,
        source_class=source_class,
        target_classes=target_classes,
        target_class=target_class,
        source_subjects=source_subjects,
        target_subjects=target_subjects,
        default_subject_mapping=default_subject_mapping,
    )


@students_bp.route("/eleves/modifier-liste/<int:class_id>", methods=["GET", "POST"])
@login_required
def students_bulk_edit(class_id: int):
    """Édition groupée des informations annuelles des élèves d'une classe."""
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_edit_class_students(current_user, ac):
        record_audit_log(
            "ACCESS_DENIED",
            f"Édition groupée des élèves refusée sur {ac.name} pour {current_user.username} ({current_user.role})",
            commit=True,
        )
        abort(403)

    include_inactive = request.args.get("inactive", "0") == "1" or request.form.get("inactive") == "1"
    query = ClassEnrollment.query.join(Student).filter(ClassEnrollment.class_id == ac.id)
    if not include_inactive:
        query = query.filter(ClassEnrollment.is_active.is_(True))
    enrollments = query.order_by(ClassEnrollment.roll_number, Student.last_name, Student.first_names).all()

    if request.method == "POST":
        updated_count = 0
        detailed_changes: dict[str, dict] = {}
        try:
            for enr in enrollments:
                prefix = f"enr_{enr.id}_"
                if f"{prefix}roll_number" not in request.form:
                    continue

                changes = update_student_and_enrollment(
                    enrollment=enr,
                    last_name=enr.student.last_name,
                    first_names=enr.student.first_names,
                    sex=enr.student.sex,
                    birth_date=enr.student.birth_date,
                    roll_number=request.form.get(f"{prefix}roll_number", type=int),
                    unique_code=enr.student.unique_code,
                    schooling_status=request.form.get(f"{prefix}schooling_status"),
                    repeated_class_detail=request.form.get(f"{prefix}repeated_class_detail"),
                    observations=request.form.get(f"{prefix}observations"),
                    commit=False,
                )
                if changes:
                    updated_count += 1
                    detailed_changes[str(enr.id)] = {
                        "student": enr.student.full_name,
                        "changes": changes,
                    }

            if updated_count > 0:
                record_audit_log(
                    "STUDENT_BULK_UPDATE",
                    f"Mise à jour groupée des informations annuelles de {updated_count} élève(s) dans {ac.name} ({ac.school_year.label})",
                    target_type="AcademicClass",
                    target_id=ac.id,
                    details=detailed_changes,
                    commit=True,
                )
                flash(
                    f"Les informations annuelles de {updated_count} élève(s) ont été mises à jour avec succès.",
                    "success",
                )
            else:
                db.session.commit()
                flash("Aucune modification détectée dans la liste.", "info")
            return redirect(url_for("students.students_list", class_id=ac.id))
        except StudentValidationError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template(
        "students/bulk_edit.html",
        academic_class=ac,
        enrollments=enrollments,
        include_inactive=include_inactive,
    )


@students_bp.route("/eleves/<int:enrollment_id>/statut", methods=["POST"])
@permission_required("students.delete", module="students")
def toggle_student_status(enrollment_id: int):
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    if not user_can_edit_class_students(current_user, enrollment.academic_class):
        record_audit_log(
            "ACCESS_DENIED",
            f"Changement de statut refusé pour l'élève {enrollment_id} dans {enrollment.academic_class.name} par {current_user.username}",
            commit=True,
        )
        abort(403)
    if enrollment.academic_class.school_year.is_closed:
        flash("Impossible de modifier le statut d'un élève sur une année clôturée.", "danger")
        return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))

    new_active = request.form.get("is_active") == "1"
    reason = request.form.get("reason")
    toggle_enrollment_active_state(enrollment, is_active=new_active, reason=reason, commit=False)
    record_audit_log(
        "STUDENT_STATUS_TOGGLE",
        f"{'Réactivation' if new_active else 'Désactivation'} de l'élève {enrollment.student.full_name} (historique conservé)",
        target_type="ClassEnrollment",
        target_id=enrollment.id,
        commit=True,
    )
    flash(
        f"L'élève {enrollment.student.full_name} est désormais {'actif' if new_active else 'inactif (notes et historique conservés)'}.",
        "info",
    )
    return redirect(url_for("students.student_detail", enrollment_id=enrollment.id))


@students_bp.route("/eleves/renumeroter/<int:class_id>", methods=["POST"])
@login_required
def renumber_class(class_id: int):
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_edit_class_students(current_user, ac):
        record_audit_log(
            "ACCESS_DENIED",
            f"Renumérotation refusée sur {ac.name} pour {current_user.username} ({current_user.role})",
            commit=True,
        )
        abort(403)

    count = renumber_class_alphabetically(ac, commit=False)
    record_audit_log(
        "CLASS_RENUMBER",
        f"Renumérotation alphabétique contrôlée de {ac.name} ({count} élèves)",
        target_type="AcademicClass",
        target_id=ac.id,
        commit=True,
    )
    flash(f"Renumérotation alphabétique effectuée pour {count} élèves.", "success")
    return redirect(url_for("students.students_list", class_id=ac.id))


@students_bp.route("/eleves/modele-excel")
@login_required
def download_excel_template():
    flash("L’enregistrement des dossiers se fait désormais avant toute inscription. Utilisez le formulaire Enregistrement élève.", "info")
    return redirect(url_for("students.student_registry"))


@students_bp.route("/eleves/importer-excel/<int:class_id>", methods=["POST"])
@any_permission_required("students.create", "enrollments.create", module="enrollments")
def import_excel(class_id: int):
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_create_enrollment(current_user, ac):
        abort(403)
    flash(
        "L’import direct de nouveaux élèves en classe est désactivé. Enregistrez chaque dossier, puis inscrivez-le par matricule.",
        "warning",
    )
    return redirect(url_for("students.students_list", class_id=ac.id))


@students_bp.route("/eleves/exporter-excel/<int:class_id>")
@permission_required("students.export", module="students")
def export_excel(class_id: int):
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        abort(403)

    include_inactive = request.args.get("inactive", "1") == "1"
    blocked_ids = financially_blocked_enrollment_ids([enr.id for enr in ac.enrollments])
    data = export_students_to_excel(
        ac,
        include_inactive=include_inactive,
        exclude_enrollment_ids=blocked_ids,
    )
    safe_cls = ac.name.replace(" ", "_")
    return send_file(
        io.BytesIO(data),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"eleves_{safe_cls}_{ac.school_year.label}.xlsx",
    )


@students_bp.route("/eleves/passage-annee", methods=["GET", "POST"])
@permission_required("enrollments.validate", module="enrollments")
def year_transition():
    all_classes = [
        c
        for c in AcademicClass.query.join(SchoolYear)
        .order_by(SchoolYear.label.desc(), AcademicClass.display_order, AcademicClass.name)
        .all()
        if user_can_view_class(current_user, c.id)
    ]
    source_class_id = request.args.get("source_class_id", type=int) or request.form.get("source_class_id", type=int)
    target_class_id = request.args.get("target_class_id", type=int) or request.form.get("target_class_id", type=int)

    source_class = db.session.get(AcademicClass, source_class_id) if source_class_id else None
    target_class = db.session.get(AcademicClass, target_class_id) if target_class_id else None

    # La liste filtrée côté interface n'est pas un contrôle d'autorisation pour des IDs forgés.
    if source_class is not None and not user_can_view_class(current_user, source_class.id):
        abort(403)
    if target_class is not None and not user_can_view_class(current_user, target_class.id):
        abort(403)

    cycle_options = available_cycles(EstablishmentSettings.get_singleton())
    for class_item in all_classes:
        cycle_name = (class_item.cycle_name or "").strip()
        if cycle_name and cycle_name.casefold() not in {item.casefold() for item in cycle_options}:
            cycle_options.append(cycle_name)
    target_cycle_name = (
        request.args.get("target_cycle_name")
        or request.form.get("target_cycle_name")
        or (target_class.cycle_name if target_class else "")
        or ""
    ).strip()

    if request.method == "POST" and source_class and target_class:
        submitted_target_cycles = request.form.getlist("target_cycle_name")
        selected_target_cycle = submitted_target_cycles[0] if len(submitted_target_cycles) == 1 else target_class.cycle_name
        if (
            len(submitted_target_cycles) > 1
            or (selected_target_cycle and selected_target_cycle not in cycle_options)
            or (target_class.cycle_name and selected_target_cycle != target_class.cycle_name)
        ):
            flash("Sélectionnez exactement le cycle de la classe d'accueil.", "danger")
            return redirect(url_for("students.year_transition", source_class_id=source_class.id))
        if target_class.school_year.is_closed:
            flash("La classe cible appartient à une année clôturée.", "danger")
            return redirect(url_for("students.year_transition", source_class_id=source_class.id))

        decisions: dict[int, str] = {}
        for enr in source_class.enrollments:
            val = request.form.get(f"decision_{enr.id}", "IGNORES")
            decisions[enr.id] = val

        try:
            counts = promote_or_repeat_students(
                source_class=source_class,
                target_class=target_class,
                decisions_by_enrollment_id=decisions,
                renumber_target=request.form.get("renumber_target") == "1",
                commit=False,
            )
            record_audit_log(
                "YEAR_TRANSITION",
                f"Passage {source_class.name} ({source_class.school_year.label}) -> "
                f"{target_class.name} ({target_class.school_year.label}) : {counts['enrolled']} inscrits",
                details=counts,
                commit=True,
            )
            flash(
                f"Opération terminée : {counts['enrolled']} élève(s) inscrit(s) dans {target_class.name}, "
                f"{counts['skipped_existing']} déjà inscrit(s) ignoré(s), {counts['marked_left']} sortie(s) enregistrée(s).",
                "success",
            )
            return redirect(url_for("students.students_list", class_id=target_class.id))
        except StudentValidationError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    source_enrollments = (
        ClassEnrollment.query.join(Student)
        .filter(ClassEnrollment.class_id == source_class.id, ClassEnrollment.is_active.is_(True))
        .order_by(ClassEnrollment.roll_number)
        .all()
        if source_class
        else []
    )
    open_target_classes = [c for c in all_classes if not c.school_year.is_closed]
    return render_template(
        "students/transition.html",
        all_classes=all_classes,
        open_target_classes=open_target_classes,
        source_class=source_class,
        target_class=target_class,
        source_enrollments=source_enrollments,
        cycle_options=cycle_options,
        target_cycle_name=target_cycle_name,
    )
