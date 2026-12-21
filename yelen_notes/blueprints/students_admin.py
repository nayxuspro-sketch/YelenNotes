"""Student routes for admin."""

from __future__ import annotations
from yelen_notes.blueprints.students_context import *  # noqa: F401,F403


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
