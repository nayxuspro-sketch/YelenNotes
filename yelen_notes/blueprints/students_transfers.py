"""Export et import inter-établissements des passeports scolaires hors ligne."""

from __future__ import annotations

import base64
import binascii
import json
from io import BytesIO

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.students_context import *  # noqa: F401,F403
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    CycleDirector,
    EducationalCycle,
    Establishment,
    SchoolYear,
    Student,
    StudentTransferRecord,
)
from yelen_notes.services.student_transfer_service import (
    MAX_TRANSFER_PACKAGE_BYTES,
    StudentTransferError,
    create_transfer_package,
    import_transfer_payload,
    inspect_transfer_package,
    transfer_key_fingerprint,
)


def _current_establishment():
    establishment_id = get_current_establishment_id(current_user) or 1
    establishment = db.session.get(Establishment, establishment_id)
    if establishment is None:
        abort(403)
    return establishment


def _cycle_director_scope(user, establishment_id: int) -> dict:
    """Return cycle IDs assigned to this account for the active establishment, if any."""
    cycles = (
        EducationalCycle.query.join(CycleDirector, CycleDirector.cycle_id == EducationalCycle.id)
        .filter(
            EducationalCycle.establishment_id == establishment_id,
            CycleDirector.user_id == user.id,
        )
        .order_by(EducationalCycle.name)
        .all()
    )
    active_cycles = [cycle for cycle in cycles if cycle.is_active]
    return {
        "is_cycle_responsible": bool(cycles),
        "cycle_ids": {cycle.id for cycle in active_cycles},
        "cycle_names": {cycle.name.strip().casefold() for cycle in active_cycles},
        "labels": [cycle.name for cycle in active_cycles],
    }


def _class_in_cycle_scope(academic_class: AcademicClass, cycle_scope: dict | None) -> bool:
    if not cycle_scope or not cycle_scope["is_cycle_responsible"]:
        return True
    if academic_class.cycle_id is not None:
        return academic_class.cycle_id in cycle_scope["cycle_ids"]
    cycle_name = (academic_class.cycle_name or "").strip().casefold()
    return bool(cycle_name and cycle_name in cycle_scope["cycle_names"])


def _available_transfer_enrollments(establishment_id: int, cycle_scope: dict | None = None):
    rows = (
        ClassEnrollment.query.join(Student)
        .join(AcademicClass)
        .join(SchoolYear)
        .filter(
            ClassEnrollment.is_active.is_(True),
            func.coalesce(Student.establishment_id, AcademicClass.establishment_id, SchoolYear.establishment_id, 1)
            == establishment_id,
        )
        .order_by(AcademicClass.name, ClassEnrollment.roll_number)
        .all()
    )
    return [
        item
        for item in rows
        if user_can_view_enrollment(current_user, item)
        and _class_in_cycle_scope(item.academic_class, cycle_scope)
    ]


def _available_destination_classes(establishment_id: int, cycle_scope: dict | None = None):
    rows = (
        AcademicClass.query.join(SchoolYear)
        .filter(
            AcademicClass.is_active.is_(True),
            SchoolYear.status == "OUVERTE",
            func.coalesce(AcademicClass.establishment_id, SchoolYear.establishment_id, 1) == establishment_id,
        )
        .order_by(SchoolYear.label.desc(), AcademicClass.name)
        .all()
    )
    return [
        item
        for item in rows
        if user_can_view_class(current_user, item.id)
        and user_can_create_enrollment(current_user, item)
        and _class_in_cycle_scope(item, cycle_scope)
    ]


@students_bp.route("/eleves/transfert-hors-ligne/exporter", methods=["GET", "POST"])
@permission_required("students.transfer.export", module="students")
def transfer_export():
    establishment = _current_establishment()
    cycle_scope = _cycle_director_scope(current_user, establishment.id)
    enrollments = _available_transfer_enrollments(establishment.id, cycle_scope)
    paths = current_app.config["RUNTIME_PATHS"]
    try:
        fingerprint = transfer_key_fingerprint(paths, establishment.id)
    except StudentTransferError as exc:
        fingerprint = None
        key_error = str(exc)
    else:
        key_error = None

    if request.method == "POST":
        enrollment_id = request.form.get("enrollment_id", type=int)
        enrollment = next((item for item in enrollments if item.id == enrollment_id), None)
        if enrollment is None:
            abort(403)
        if request.form.get("family_authorization") != "1":
            flash("Confirmez avoir obtenu l'autorisation familiale ou administrative avant l'export.", "warning")
            return redirect(url_for("students.transfer_export"))
        passphrase = request.form.get("passphrase") or ""
        confirmation = request.form.get("passphrase_confirmation") or ""
        if passphrase != confirmation:
            flash("Les deux phrases secrètes ne correspondent pas.", "danger")
            return redirect(url_for("students.transfer_export"))
        try:
            raw, transfer_id, package_fingerprint = create_transfer_package(
                enrollment=enrollment,
                establishment=establishment,
                paths=paths,
                passphrase=passphrase,
            )
            record_audit_log(
                "STUDENT_TRANSFER_EXPORT",
                f"Passeport scolaire préparé pour transfert hors ligne (réf. {transfer_id}) depuis {establishment.code}.",
                module="students",
                establishment_id=establishment.id,
                target_type="StudentTransfer",
                target_id=transfer_id,
                details={"transfer_id": transfer_id, "source_fingerprint": package_fingerprint},
                commit=True,
            )
        except StudentTransferError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("students.transfer_export"))
        response = send_file(
            BytesIO(raw),
            mimetype="application/vnd.ovicloud.student-transfer+json",
            as_attachment=True,
            download_name=f"passeport-scolaire-{transfer_id}.ovt",
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return render_template(
        "students/transfer_export.html",
        establishment=establishment,
        enrollments=enrollments,
        source_fingerprint=fingerprint,
        key_error=key_error,
        max_passphrase_length=256,
        is_cycle_responsible=cycle_scope["is_cycle_responsible"],
        responsible_cycles=cycle_scope["labels"],
    )


@students_bp.route("/eleves/transfert-hors-ligne/importer", methods=["GET", "POST"])
@permission_required("students.transfer.import", module="students")
def transfer_import():
    establishment = _current_establishment()
    cycle_scope = _cycle_director_scope(current_user, establishment.id)
    destination_classes = _available_destination_classes(establishment.id, cycle_scope)
    student_statuses = ensure_default_student_statuses(establishment.id)
    paths = current_app.config["RUNTIME_PATHS"]
    preview = None

    if request.method == "POST":
        action = request.form.get("action", "inspect")
        expected_fingerprint = request.form.get("expected_fingerprint") or ""
        passphrase = request.form.get("passphrase") or ""
        raw: bytes
        if action == "inspect":
            uploaded = request.files.get("transfer_file")
            if uploaded is None or not uploaded.filename:
                flash("Choisissez le fichier .ovt reçu de l'établissement d'origine.", "warning")
                return redirect(url_for("students.transfer_import"))
            raw = uploaded.stream.read(MAX_TRANSFER_PACKAGE_BYTES + 1)
        elif action == "confirm":
            encoded = request.form.get("package_b64") or ""
            if len(encoded) > ((MAX_TRANSFER_PACKAGE_BYTES + 2) // 3) * 4 + 8:
                flash("Le paquet de transfert dépasse la taille maximale.", "danger")
                return redirect(url_for("students.transfer_import"))
            try:
                raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            except (ValueError, binascii.Error):
                flash("Le paquet de transfert soumis n'est pas valide.", "danger")
                return redirect(url_for("students.transfer_import"))
        else:
            abort(400)

        try:
            payload, package_info = inspect_transfer_package(
                raw,
                passphrase=passphrase,
                expected_fingerprint=expected_fingerprint,
            )
        except StudentTransferError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("students.transfer_import"))

        if action == "inspect":
            preview = {
                "payload": payload,
                "package_b64": base64.urlsafe_b64encode(raw).decode("ascii"),
                "package_info": package_info,
            }
            return render_template(
                "students/transfer_import.html",
                establishment=establishment,
                destination_classes=destination_classes,
                student_statuses=student_statuses,
                preview=preview,
                expected_fingerprint=expected_fingerprint.strip(),
                is_cycle_responsible=cycle_scope["is_cycle_responsible"],
                responsible_cycles=cycle_scope["labels"],
            )

        target_class_id = request.form.get("target_class_id", type=int)
        target_class = next((item for item in destination_classes if item.id == target_class_id), None)
        if target_class is None or not user_can_create_enrollment(current_user, target_class):
            abort(403)
        if request.form.get("confirm_review") != "1":
            flash("Confirmez la vérification du dossier avant l'importation.", "warning")
            return redirect(url_for("students.transfer_import"))
        try:
            student, enrollment, transfer_record = import_transfer_payload(
                payload=payload,
                package_info=package_info,
                target_class=target_class,
                actor=current_user,
                destination_establishment_id=establishment.id,
                status_ids=request.form.getlist("student_status_ids"),
            )
            record_audit_log(
                "STUDENT_TRANSFER_IMPORT",
                f"Passeport scolaire accepté (réf. {payload['transfer_id']}) depuis {package_info['source_code']}.",
                module="students",
                establishment_id=establishment.id,
                target_type="StudentTransfer",
                target_id=payload["transfer_id"],
                details={
                    "transfer_id": payload["transfer_id"],
                    "source_code": package_info["source_code"],
                    "source_fingerprint": package_info["fingerprint"],
                    "target_class_id": target_class.id,
                    "cycle": target_class.cycle_name or "Cycle non précisé",
                },
                commit=True,
            )
            flash(
                f"Passeport importé. {student.full_name} reçoit le matricule local {student.unique_code}; "
                "l'historique transmis reste séparé des calculs de l'établissement d'accueil.",
                "success",
            )
            return redirect(url_for("students.student_transfer_record_detail", record_id=transfer_record.id))
        except StudentTransferError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("L'importation entre en conflit avec une inscription ou un transfert déjà enregistré; vérifiez le dossier avant de réessayer.", "danger")

        return redirect(url_for("students.transfer_import"))

    return render_template(
        "students/transfer_import.html",
        establishment=establishment,
        destination_classes=destination_classes,
        student_statuses=student_statuses,
        preview=preview,
        expected_fingerprint="",
        is_cycle_responsible=cycle_scope["is_cycle_responsible"],
        responsible_cycles=cycle_scope["labels"],
    )


@students_bp.route("/eleves/transferts/<int:record_id>")
@permission_required("students.transfer.import", module="students")
def student_transfer_record_detail(record_id: int):
    establishment = _current_establishment()
    record = db.get_or_404(StudentTransferRecord, record_id)
    cycle_scope = _cycle_director_scope(current_user, establishment.id)
    if (
        (record.student.establishment_id or 1) != establishment.id
        or not user_can_view_enrollment(current_user, record.enrollment)
        or not _class_in_cycle_scope(record.enrollment.academic_class, cycle_scope)
    ):
        abort(403)
    try:
        history = json.loads(record.history_json)
    except (TypeError, ValueError):
        abort(500)
    return render_template(
        "students/transfer_record.html",
        record=record,
        history=history,
        enrollment=record.enrollment,
    )
