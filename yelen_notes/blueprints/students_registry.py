"""Student routes for registry."""

from __future__ import annotations
from yelen_notes.blueprints.students_context import *  # noqa: F401,F403
from yelen_notes.blueprints.students_context import (
    _network_student_data_enabled,
    _network_student_family_details_enabled,
    _network_student_photos_enabled,
)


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
                require_at_least_one=True,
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
