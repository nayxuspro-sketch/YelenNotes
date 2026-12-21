"""Grade routes for api."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403


@grades_bp.route("/notes/api/cellule", methods=["POST"])
@any_permission_required("grades.create", "grades.update", module="grades")
def api_save_cell():
    """API JSON d'enregistrement unitaire rapide avec contrôle CSRF, barème et conflit multiposte."""
    payload = request.get_json(silent=True) or {}
    enrollment_id = payload.get("enrollment_id")
    period_id = payload.get("period_id")
    subject_id = payload.get("subject_id")
    raw_value = payload.get("value", "")
    expected_version = payload.get("version")
    force_overwrite = bool(payload.get("force", False))

    try:
        enrollment = db.session.get(ClassEnrollment, int(enrollment_id))
        period = db.session.get(EvaluationPeriod, int(period_id))
        subject = db.session.get(Subject, int(subject_id))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Identifiants de cellule invalides."}), 400

    if not enrollment or not period or not subject:
        return jsonify({"ok": False, "error": "Élève, période ou matière introuvable."}), 404
    if subject.class_id != enrollment.class_id:
        return jsonify({"ok": False, "error": "Cette matière ne correspond pas à la classe de l'élève."}), 403
    if is_subject_limited_teacher_for_class(current_user, enrollment.academic_class) and not user_can_view_subject(current_user, subject):
        return jsonify({"ok": False, "error": "Vous ne pouvez saisir que les notes des matières qui vous sont affectées."}), 403
    if is_financially_blocked(enrollment.id):
        return jsonify({"ok": False, "error": "Saisie bloquée : aucun paiement de scolarité n'a été enregistré pour cet élève."}), 403

    allowed, reason = user_can_edit_grades(current_user, enrollment.academic_class, period)
    if not allowed:
        return jsonify({"ok": False, "error": reason}), 403

    exp_ver_int = None
    if expected_version not in (None, ""):
        try:
            exp_ver_int = int(expected_version)
        except (TypeError, ValueError):
            exp_ver_int = None

    try:
        grade, _ = upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input=str(raw_value),
            actor=current_user,
            expected_version=exp_ver_int,
            force_overwrite=force_overwrite,
            commit=True,
        )
    except GradeConflictError as conflict:
        db.session.rollback()
        return (
            jsonify(
                {
                    "ok": False,
                    "conflict": True,
                    "error": str(conflict),
                    "current_version": conflict.current_version,
                    "current_display": conflict.current_display,
                    "updated_by": conflict.updated_by,
                }
            ),
            409,
        )
    except GradeValidationError as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 400

    # Recalcul de la ligne de l'élève pour rafraîchir instantanément son état / moyenne provisoire
    results = compute_period_class_results(enrollment.academic_class, period)
    st_row = results.all_rows_by_enrollment.get(enrollment.id)
    response = {
        "ok": True,
        "normalized_input": format_grade_raw_input(grade),
        "status": grade.status,
        "version": grade.version,
    }
    if is_subject_limited_teacher_for_class(current_user, enrollment.academic_class):
        own_subjects = [subject for subject in results.subjects if user_can_view_subject(current_user, subject)]
        entered_count = sum(
            1
            for subject in own_subjects
            if st_row and st_row.subject_cells[subject.id].status != "NON_SAISIE"
        )
        response["subject_summary"] = {"entered_count": entered_count, "subject_count": len(own_subjects)}
    else:
        response["student_summary"] = {
            "is_complete": st_row.is_complete if st_row else False,
            "missing_count": st_row.missing_count if st_row else 0,
            "display_average": st_row.display_average if st_row else "—",
            "display_total_points": (
                format_compact_decimal_fr(st_row.total_weighted_points)
                if st_row else "—"
            ),
            "rank_label": st_row.rank_label if st_row else "—",
            "unranked_reason": st_row.unranked_reason if st_row else "",
        }
    return jsonify(response)


@grades_bp.route("/notes/enregistrer-grille", methods=["POST"])
@any_permission_required("grades.create", "grades.update", module="grades")
def save_grid_form():
    """Enregistrement groupé explicite du formulaire complet de notes (§8.2 CdC)."""
    class_id = request.form.get("class_id", type=int)
    period_id = request.form.get("period_id", type=int)
    subject_filter_id = request.form.get("subject_id", type=int)

    ac = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)

    allowed, reason = user_can_edit_grades(current_user, ac, period)
    if not allowed:
        flash(reason, "danger")
        return redirect(url_for("grades.grade_entry", class_id=ac.id, period_id=period.id))

    subjects = [
        subject
        for subject in Subject.query.filter_by(class_id=ac.id, is_active=True).all()
        if not is_subject_limited_teacher_for_class(current_user, ac)
        or user_can_view_subject(current_user, subject)
    ]
    subj_map = {s.id: s for s in subjects}
    active_enrollments = [e for e in ac.enrollments if e.is_active]
    blocked_ids = financially_blocked_enrollment_ids([enrollment.id for enrollment in active_enrollments])
    enr_map = {e.id: e for e in active_enrollments if e.id not in blocked_ids}

    changed_count = 0
    errors: list[str] = []
    conflicts: list[str] = []

    for key, raw_val in request.form.items():
        if not key.startswith("cell_"):
            continue
        parts = key.split("_")
        if len(parts) != 3 or not (parts[1].isdigit() and parts[2].isdigit()):
            continue
        enr_id = int(parts[1])
        subj_id = int(parts[2])
        enr = enr_map.get(enr_id)
        subj = subj_map.get(subj_id)
        if not enr or not subj:
            continue

        ver_raw = request.form.get(f"ver_{enr_id}_{subj_id}", "")
        exp_ver = int(ver_raw) if ver_raw.isdigit() else None
        try:
            _, changed = upsert_single_grade(
                enrollment=enr,
                period=period,
                subject=subj,
                raw_input=raw_val,
                actor=current_user,
                expected_version=exp_ver,
                commit=False,
            )
            if changed:
                changed_count += 1
        except GradeConflictError as cf:
            conflicts.append(f"{enr.student.full_name} ({subj.name}) : {cf}")
        except GradeValidationError as ve:
            errors.append(f"{enr.student.full_name} — {ve}")

    if errors or conflicts:
        db.session.rollback()
        for err in errors[:10]:
            flash(err, "danger")
        for cf_msg in conflicts[:10]:
            flash(cf_msg, "warning")
    else:
        if changed_count > 0:
            record_audit_log(
                "GRADE_BATCH_SAVE",
                f"Enregistrement groupé de {changed_count} note(s) dans {ac.name} ({period.name})",
                target_type="AcademicClass",
                target_id=ac.id,
                commit=False,
            )
        db.session.commit()
        flash(f"Enregistrement terminé ({changed_count} cellule(s) modifiée(s)).", "success")

    return redirect(
        url_for(
            "grades.grade_entry",
            class_id=ac.id,
            period_id=period.id,
            subject_id=subject_filter_id or None,
        )
    )
