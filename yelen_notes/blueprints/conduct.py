"""Gestion des notes de conduite pour le post-primaire et le secondaire."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import and_

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    ConductCategory,
    ConductPeriodPolicy,
    ConductPeriodValidator,
    EvaluationPeriod,
    STATUS_OUVERTE,
    StudentAbsenceRecord,
    StudentConductEvent,
    User,
    utcnow_naive,
)
from yelen_notes.security import (
    get_accessible_classes_query,
    get_current_establishment_id,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_view_class,
)
from yelen_notes.services.conduct_service import configure_period_policy, conduct_score, is_supported_conduct_class

conduct_bp = Blueprint("conduct", __name__, url_prefix="/conduite")


def _is_supported_class(academic_class: AcademicClass) -> bool:
    return is_supported_conduct_class(academic_class)


def _get_context():
    year = get_selected_school_year()
    all_classes = get_accessible_classes_query(current_user, year.id).all() if year else []
    classes = [item for item in all_classes if _is_supported_class(item)]
    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=year.id).order_by(EvaluationPeriod.display_order).all()
        if year else []
    )
    class_id = request.values.get("class_id", type=int)
    period_id = request.values.get("period_id", type=int)
    selected_class = next((item for item in classes if item.id == class_id), None)
    if selected_class is None and classes:
        selected_class = classes[0]
    selected_period = next((item for item in periods if item.id == period_id), None)
    if selected_period is None and periods:
        selected_period = next((item for item in periods if item.status == STATUS_OUVERTE), periods[0])
    return year, classes, periods, selected_class, selected_period


def _policy_for(period, establishment_id: int):
    if period is None:
        return None
    policy = ConductPeriodPolicy.query.filter_by(period_id=period.id, establishment_id=establishment_id).first()
    return policy


def _valid_source(category: ConductCategory, absence: StudentAbsenceRecord | None) -> bool:
    if category.source_type in {"MANUAL", "BEHAVIOR"}:
        return absence is None
    if absence is None:
        return False
    expected_type = "ABSENCE" if category.source_type == "ABSENCE" else "RETARD" if category.source_type == "RETARD" else None
    if expected_type and absence.event_type.upper() != expected_type:
        return False
    if category.justification_filter == "JUSTIFIED" and not absence.justified:
        return False
    if category.justification_filter == "UNJUSTIFIED" and absence.justified:
        return False
    return True


def _validator_can_approve(policy: ConductPeriodPolicy | None) -> bool:
    return bool(policy and any(link.user_id == current_user.id for link in policy.validators))


def _event_redirect(class_id: int | None, period_id: int | None):
    return redirect(url_for("conduct.index", class_id=class_id, period_id=period_id))


@conduct_bp.route("", methods=["GET", "POST"])
@permission_required("absences.view", module="absences")
def index():
    year, classes, periods, selected_class, selected_period = _get_context()
    establishment_id = get_current_establishment_id(current_user)
    if request.method == "POST":
        action = (request.form.get("action") or "").strip()
        class_id = request.form.get("class_id", type=int)
        period_id = request.form.get("period_id", type=int)
        target_class = next((item for item in classes if item.id == class_id), None)
        target_period = next((item for item in periods if item.id == period_id), None)
        if target_class is None or target_period is None or not user_can_view_class(current_user, target_class.id):
            abort(403)

        if action == "configure_policy":
            if not has_permission(current_user, "settings.update"):
                abort(403)
            if target_period.status != STATUS_OUVERTE:
                flash("Le barème d'une période clôturée ne peut plus être modifié.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            try:
                initial = Decimal((request.form.get("initial_score") or "").replace(",", "."))
                minimum = Decimal((request.form.get("minimum_score") or "").replace(",", "."))
                maximum = Decimal((request.form.get("maximum_score") or "").replace(",", "."))
            except InvalidOperation:
                flash("Saisissez des valeurs numériques valides pour le barème.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            if minimum < 0 or minimum > initial or initial > maximum or maximum > Decimal("1000"):
                flash("Le barème doit respecter : 0 ≤ minimum ≤ note de départ ≤ maximum ≤ 1000.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            allowed_ids = {
                user.id for user in User.query.filter_by(is_active=True).all()
                if user_can_access_establishment(user, establishment_id) and not user.is_suspended() and not user.is_locked()
            }
            raw_ids = request.form.getlist("validator_ids")
            try:
                validator_ids = [int(value) for value in raw_ids]
            except (TypeError, ValueError):
                abort(400)
            if any(user_id not in allowed_ids for user_id in validator_ids):
                abort(403)
            configure_period_policy(target_period, establishment_id, initial, minimum, maximum, validator_ids)
            db.session.commit()
            record_audit_log(
                "CONDUCT_POLICY_UPDATE",
                f"Barème et validateurs de conduite mis à jour pour {target_period.name}",
                module="absences",
                establishment_id=establishment_id,
                target_type="EvaluationPeriod",
                target_id=target_period.id,
                details={"validator_ids": sorted(set(validator_ids)), "initial_score": str(initial), "minimum_score": str(minimum), "maximum_score": str(maximum)},
                commit=True,
            )
            flash("Barème et validateurs de la période enregistrés.", "success")
            return _event_redirect(target_class.id, target_period.id)

        if action == "save_category":
            if not has_permission(current_user, "settings.update"):
                abort(403)
            category_id = request.form.get("category_id", type=int)
            category = ConductCategory.query.filter_by(id=category_id, establishment_id=establishment_id).first() if category_id else None
            if category_id and category is None:
                abort(404)
            label = " ".join((request.form.get("label") or "").split())[:100]
            kind = (request.form.get("kind") or "").upper()
            source_type = (request.form.get("source_type") or "MANUAL").upper()
            justification_filter = (request.form.get("justification_filter") or "ANY").upper()
            try:
                points = Decimal((request.form.get("points") or "").replace(",", "."))
            except InvalidOperation:
                points = Decimal("0")
            if not label or kind not in {"PENALTY", "BONUS"} or source_type not in {"MANUAL", "ABSENCE", "RETARD", "BEHAVIOR"} or justification_filter not in {"ANY", "JUSTIFIED", "UNJUSTIFIED"} or points <= 0 or points > Decimal("1000"):
                flash("Vérifiez le motif, le type d'événement et le nombre de points (> 0).", "danger")
                return _event_redirect(target_class.id, target_period.id)
            duplicate = ConductCategory.query.filter(
                ConductCategory.establishment_id == establishment_id,
                ConductCategory.label.ilike(label),
                ConductCategory.id != (category.id if category else -1),
            ).first()
            if duplicate:
                flash("Un motif portant ce nom existe déjà.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            if category is None:
                category = ConductCategory(establishment_id=establishment_id)
                db.session.add(category)
            category.label = label
            category.kind = kind
            category.points = points
            category.source_type = source_type
            category.justification_filter = justification_filter
            category.active = "1" in request.form.getlist("active")
            db.session.commit()
            record_audit_log(
                "CONDUCT_CATEGORY_UPDATE",
                f"Motif de conduite « {label} » enregistré",
                module="absences",
                establishment_id=establishment_id,
                target_type="ConductCategory",
                target_id=category.id,
                commit=True,
            )
            flash("Motif de conduite enregistré.", "success")
            return _event_redirect(target_class.id, target_period.id)

        if action == "submit_event":
            if not has_permission(current_user, "absences.create"):
                abort(403)
            if target_period.status != STATUS_OUVERTE:
                flash("Aucun nouvel événement ne peut être soumis après la clôture de la période.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            enrollment = db.session.get(ClassEnrollment, request.form.get("enrollment_id", type=int))
            category = ConductCategory.query.filter_by(
                id=request.form.get("category_id", type=int), establishment_id=establishment_id, active=True
            ).first()
            if enrollment is None or enrollment.class_id != target_class.id or category is None:
                abort(400)
            try:
                event_date = date.fromisoformat(request.form.get("event_date") or "")
            except ValueError:
                flash("La date de l'événement est obligatoire et doit être valide.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            absence_id = request.form.get("absence_record_id", type=int)
            absence = db.session.get(StudentAbsenceRecord, absence_id) if absence_id else None
            if absence and (absence.enrollment_id != enrollment.id or absence.establishment_id != establishment_id):
                abort(403)
            if absence and event_date != absence.event_date:
                flash("La date doit correspondre à celle de l'absence ou du retard associé.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            if not _valid_source(category, absence):
                flash("Ce motif ne correspond pas à la nature ou à la justification de l'événement associé.", "danger")
                return _event_redirect(target_class.id, target_period.id)
            if absence and StudentConductEvent.query.filter_by(absence_record_id=absence.id).first():
                flash("Cette absence ou ce retard est déjà associé à un événement de conduite.", "warning")
                return _event_redirect(target_class.id, target_period.id)
            event = StudentConductEvent(
                establishment_id=establishment_id,
                enrollment_id=enrollment.id,
                period_id=target_period.id,
                category_id=category.id,
                absence_record_id=absence.id if absence else None,
                event_date=event_date,
                points_snapshot=category.points,
                kind_snapshot=category.kind,
                description=(request.form.get("description") or "").strip()[:500] or None,
                status="PENDING",
                council_status="REFERRED" if request.form.get("refer_to_council") == "1" else "NONE",
                submitted_by_id=current_user.id,
            )
            db.session.add(event)
            db.session.commit()
            record_audit_log(
                "CONDUCT_EVENT_SUBMIT",
                f"Événement de conduite soumis pour {enrollment.student.full_name} ({target_class.name})",
                module="absences",
                establishment_id=establishment_id,
                target_type="StudentConductEvent",
                target_id=event.id,
                details={"category_id": category.id, "period_id": target_period.id, "points": str(category.points), "status": "PENDING"},
                commit=True,
            )
            flash("Événement envoyé pour validation; aucun point n'est retenu ou ajouté avant son approbation.", "success")
            return _event_redirect(target_class.id, target_period.id)

        if action in {"approve", "reject", "decide_council"}:
            event = db.session.get(StudentConductEvent, request.form.get("event_id", type=int))
            if event is None or event.establishment_id != establishment_id:
                abort(404)
            event_class_id = event.enrollment.class_id
            policy = ConductPeriodPolicy.query.filter_by(period_id=event.period_id, establishment_id=establishment_id).first()
            if not user_can_view_class(current_user, event_class_id) or not _validator_can_approve(policy):
                abort(403)
            note = (request.form.get("validation_note") or "").strip()[:500] or None
            if action == "decide_council":
                if event.council_status != "REFERRED":
                    abort(400)
                decision = (request.form.get("council_decision_note") or "").strip()[:500]
                if not decision:
                    flash("La décision du conseil de discipline doit être renseignée.", "danger")
                    return _event_redirect(event_class_id, event.period_id)
                event.council_status = "DECIDED"
                event.council_decision_note = decision
            else:
                if event.status != "PENDING":
                    abort(400)
                event.status = "APPROVED" if action == "approve" else "REJECTED"
                event.validated_by_id = current_user.id
                event.validated_at = utcnow_naive()
                event.validation_note = note
            db.session.commit()
            record_audit_log(
                "CONDUCT_EVENT_" + action.upper(),
                f"Traitement de l'événement de conduite #{event.id}: {action}",
                module="absences",
                establishment_id=establishment_id,
                target_type="StudentConductEvent",
                target_id=event.id,
                details={"note": note, "status": event.status, "council_status": event.council_status},
                commit=True,
            )
            flash("Décision du conseil enregistrée." if action == "decide_council" else "Événement traité.", "success")
            return _event_redirect(event_class_id, event.period_id)

        abort(400)

    policy = _policy_for(selected_period, establishment_id)
    categories = ConductCategory.query.filter_by(establishment_id=establishment_id).order_by(ConductCategory.active.desc(), ConductCategory.kind, ConductCategory.label).all()
    can_configure = has_permission(current_user, "settings.update")
    can_submit = has_permission(current_user, "absences.create")
    can_validate = _validator_can_approve(policy)
    enrollments = []
    events = []
    linked_absence_ids = set()
    absences = []
    scores = {}
    if selected_class and selected_period:
        enrollments = ClassEnrollment.query.filter_by(class_id=selected_class.id, is_active=True).join(ClassEnrollment.student).order_by(ClassEnrollment.roll_number).all()
        events = (
            StudentConductEvent.query.join(ClassEnrollment)
            .filter(StudentConductEvent.period_id == selected_period.id, ClassEnrollment.class_id == selected_class.id)
            .order_by(StudentConductEvent.event_date.desc(), StudentConductEvent.id.desc()).limit(250).all()
        )
        linked_absence_ids = {item.absence_record_id for item in StudentConductEvent.query.filter(StudentConductEvent.absence_record_id.isnot(None)).all()}
        absences = (
            StudentAbsenceRecord.query.join(ClassEnrollment)
            .filter(ClassEnrollment.class_id == selected_class.id, StudentAbsenceRecord.establishment_id == establishment_id)
            .order_by(StudentAbsenceRecord.event_date.desc()).limit(100).all()
        )
        scores = {item.id: conduct_score(item.id, selected_period.id) for item in enrollments}

    available_validators = [
        user for user in User.query.filter_by(is_active=True).order_by(User.full_name, User.username).all()
        if user_can_access_establishment(user, establishment_id) and not user.is_suspended() and not user.is_locked()
    ]
    selected_validator_ids = {link.user_id for link in policy.validators} if policy else set()
    return render_template(
        "conduct/index.html",
        year=year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        policy=policy,
        categories=categories,
        enrollments=enrollments,
        events=events,
        absences=absences,
        linked_absence_ids=linked_absence_ids,
        scores=scores,
        can_configure=can_configure,
        can_submit=can_submit,
        can_validate=can_validate,
        available_validators=available_validators,
        selected_validator_ids=selected_validator_ids,
        today=date.today(),
    )
