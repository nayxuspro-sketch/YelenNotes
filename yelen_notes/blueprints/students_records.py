"""Student routes for records."""

from __future__ import annotations
from yelen_notes.blueprints.students_context import *  # noqa: F401,F403
from yelen_notes.blueprints.students_context import (
    _network_student_data_enabled,
    _network_student_family_details_enabled,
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
                require_at_least_one=True,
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
