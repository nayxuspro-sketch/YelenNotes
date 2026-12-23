"""Routed operations for absences."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import (
    _is_primary_class,
    _is_secondary_class,
)
from yelen_notes.services.class_titular_service import class_titular_display


@operations_bp.route("/suivi-absences/registre/pdf")
@permission_required("absences.view", module="absences")
def absences_register_pdf():
    """Imprime le registre de vie scolaire d'une classe sur la période demandée."""
    class_id = request.args.get("class_id", type=int)
    signatory_title = (request.args.get("signatory_title") or "").strip()[:100]
    signatory_last_name = (request.args.get("signatory_last_name") or "").strip()[:100]
    signatory_first_names = (request.args.get("signatory_first_names") or "").strip()[:120]
    if not signatory_title or not signatory_last_name or not signatory_first_names:
        abort(400, description="Le titre, le nom et les prénoms du signataire sont obligatoires.")
    raw_start = request.args.get("date_start", "")
    raw_end = request.args.get("date_end", "")
    try:
        date_start = datetime.strptime(raw_start, "%Y-%m-%d").date()
        date_end = datetime.strptime(raw_end, "%Y-%m-%d").date()
    except ValueError:
        abort(400, description="Les dates de début et de fin doivent être valides.")
    if date_start > date_end:
        abort(400, description="La date de début doit être antérieure ou égale à la date de fin.")
    if not class_id:
        abort(400, description="Une classe doit être sélectionnée.")

    academic_class = db.get_or_404(AcademicClass, class_id)
    accessible_class_ids = {
        cls.id for cls in get_accessible_classes_query(current_user).all()
    }
    if class_id not in accessible_class_ids or not user_can_view_class(current_user, class_id):
        abort(403)

    records = (
        StudentAbsenceRecord.query.join(
            ClassEnrollment, StudentAbsenceRecord.enrollment_id == ClassEnrollment.id
        )
        .filter(
            ClassEnrollment.class_id == class_id,
            StudentAbsenceRecord.event_date >= date_start,
            StudentAbsenceRecord.event_date <= date_end,
        )
        .order_by(
            StudentAbsenceRecord.event_date,
            ClassEnrollment.roll_number,
            StudentAbsenceRecord.id,
        )
        .all()
    )
    primary_class = _is_primary_class(academic_class)
    pdf_bytes = generate_school_life_register_pdf(
        EstablishmentSettings.get_singleton(),
        current_app.config["RUNTIME_PATHS"],
        academic_class.school_year.label,
        academic_class.name,
        primary_class,
        class_titular_display(academic_class) if primary_class else None,
        date_start,
        date_end,
        records,
        signatory_title,
        signatory_last_name,
        signatory_first_names,
    )
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"registre-vie-scolaire-{academic_class.name}-{date_start.isoformat()}-{date_end.isoformat()}.pdf",
    )


@operations_bp.route("/suivi-absences", methods=["GET", "POST"])
@permission_required("absences.view", module="absences")
def absences_manage():
    selected_year = get_selected_school_year()
    classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    class_id = request.args.get("class_id", type=int) or request.form.get("class_id", type=int)
    selected_class = next((c for c in classes if c.id == class_id), None) if class_id else (classes[0] if classes else None)
    secondary_class = _is_secondary_class(selected_class)
    subjects = (
        [
            subject
            for subject in selected_class.subjects
            if subject.is_active and user_can_view_subject(current_user, subject)
        ]
        if selected_class and secondary_class
        else []
    )

    can_create = has_permission(current_user, "absences.create")
    can_update = has_permission(current_user, "absences.update")
    can_delete = has_permission(current_user, "absences.delete")

    if request.method == "POST":
        action = request.form.get("action") or "create"
        if action == "create":
            if not can_create or selected_class is None:
                abort(403)
            enr_id = request.form.get("enrollment_id", type=int)
            enr = db.session.get(ClassEnrollment, enr_id) if enr_id else None
            if enr is None or enr.class_id != selected_class.id or not user_can_view_class(current_user, selected_class.id):
                abort(403)
            try:
                ev_date = datetime.strptime(request.form.get("event_date") or "", "%Y-%m-%d").date()
            except ValueError:
                ev_date = date.today()
            ev_type = (request.form.get("event_type") or "ABSENCE").strip().upper()[:30]
            subject = None
            if _is_secondary_class(selected_class):
                subject_id = request.form.get("subject_id", type=int)
                subject = db.session.get(Subject, subject_id) if subject_id else None
                if subject_id and (
                    subject is None
                    or subject.class_id != selected_class.id
                    or not subject.is_active
                    or not user_can_view_subject(current_user, subject)
                ):
                    abort(403)
                if ev_type == "ABSENCE" and subject is None:
                    flash("Veuillez sélectionner la matière concernée par l'absence.", "danger")
                    return redirect(url_for("operations.absences_manage", class_id=selected_class.id))

            start_raw = (request.form.get("start_time") or "").strip()
            end_raw = (request.form.get("end_time") or "").strip()
            try:
                start_time = time.fromisoformat(start_raw) if start_raw else None
                end_time = time.fromisoformat(end_raw) if end_raw else None
            except ValueError:
                flash("Veuillez saisir des heures valides.", "danger")
                return redirect(url_for("operations.absences_manage", class_id=selected_class.id))
            if (start_time is None) != (end_time is None):
                flash("Veuillez renseigner les deux heures, début et fin.", "danger")
                return redirect(url_for("operations.absences_manage", class_id=selected_class.id))
            if start_time is not None and start_time >= end_time:
                flash("L'heure de fin doit être postérieure à l'heure de début.", "danger")
                return redirect(url_for("operations.absences_manage", class_id=selected_class.id))

            justified = request.form.get("justified") == "1"
            notes = (request.form.get("notes") or "").strip()[:255] or None

            rec = StudentAbsenceRecord(
                establishment_id=selected_class.establishment_id or 1,
                enrollment_id=enr.id,
                event_date=ev_date,
                event_type=ev_type,
                subject_id=subject.id if subject else None,
                start_time=start_time,
                end_time=end_time,
                justified=justified,
                notes=notes,
                recorded_by_id=current_user.id,
            )
            db.session.add(rec)
            db.session.flush()
            prepared_sms_count = (
                enqueue_for_student(
                    student_id=enr.student_id,
                    establishment_id=rec.establishment_id,
                    category=SMS_ABSENCE,
                    source_key=f"absence:{rec.id}",
                    event_date=ev_date,
                    created_by_id=current_user.id,
                )
                if ev_type == "ABSENCE"
                else 0
            )
            record_audit_log(
                "ABSENCE_CREATE",
                f"Enregistrement {ev_type} pour {enr.student.full_name} ({selected_class.name})",
                module="absences",
                establishment_id=rec.establishment_id,
                target_type="StudentAbsenceRecord",
                target_id=rec.id,
                details={
                    "family_sms_prepared": prepared_sms_count,
                    "subject_id": subject.id if subject else None,
                    "start_time": start_time.isoformat() if start_time else None,
                    "end_time": end_time.isoformat() if end_time else None,
                },
                commit=True,
            )
            flash("Événement d'assiduité enregistré.", "success")
            return redirect(url_for("operations.absences_manage", class_id=selected_class.id))

        if action == "toggle_justified":
            if not can_update:
                abort(403)
            rec_id = request.form.get("record_id", type=int)
            rec = db.get_or_404(StudentAbsenceRecord, rec_id)
            if not user_can_view_class(current_user, rec.enrollment.class_id):
                abort(403)
            rec.justified = not rec.justified
            record_audit_log(
                "ABSENCE_UPDATE",
                f"Justification de l'absence #{rec_id} passée à {rec.justified}",
                module="absences",
                establishment_id=rec.establishment_id,
                commit=True,
            )
            flash("Statut de justification mis à jour.", "success")
            return redirect(url_for("operations.absences_manage", class_id=selected_class.id if selected_class else None))

        if action == "delete":
            if not can_delete:
                abort(403)
            rec_id = request.form.get("record_id", type=int)
            rec = db.get_or_404(StudentAbsenceRecord, rec_id)
            if not user_can_view_class(current_user, rec.enrollment.class_id):
                abort(403)
            db.session.delete(rec)
            record_audit_log(
                "ABSENCE_DELETE",
                f"Suppression de l'enregistrement d'absence #{rec_id}",
                module="absences",
                establishment_id=rec.establishment_id,
                commit=True,
            )
            flash("Enregistrement supprimé.", "info")
            return redirect(url_for("operations.absences_manage", class_id=selected_class.id if selected_class else None))

    records = []
    if selected_class:
        enr_ids = [e.id for e in selected_class.enrollments]
        if enr_ids:
            records = (
                StudentAbsenceRecord.query.filter(StudentAbsenceRecord.enrollment_id.in_(enr_ids))
                .order_by(StudentAbsenceRecord.event_date.desc(), StudentAbsenceRecord.id.desc())
                .limit(200)
                .all()
            )

    enrollments = (
        [e for e in selected_class.enrollments if e.is_active]
        if selected_class
        else []
    )

    return render_template(
        "operations/absences.html",
        selected_year=selected_year,
        classes=classes,
        selected_class=selected_class,
        secondary_class=secondary_class,
        subjects=subjects,
        enrollments=enrollments,
        records=records,
        today_iso=date.today().isoformat(),
        default_date_start=date.today().replace(day=1).isoformat(),
        default_date_end=date.today().isoformat(),
        can_create=can_create,
        can_update=can_update,
        can_delete=can_delete,
    )
