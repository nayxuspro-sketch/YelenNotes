"""Student routes for year transition."""

from __future__ import annotations
from yelen_notes.blueprints.students_context import *  # noqa: F401,F403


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
