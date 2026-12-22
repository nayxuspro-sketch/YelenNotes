"""Student routes for excel."""

from __future__ import annotations
from yelen_notes.blueprints.students_context import *  # noqa: F401,F403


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
