"""Modules opérationnels complémentaires régis par RBAC : Portail Parent, Suivi Absences et Comptabilité."""

from __future__ import annotations

import base64
import csv
import io
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
import qrcode
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    AccountingEntry,
    ClassEnrollment,
    EstablishmentSettings,
    EvaluationPeriod,
    FeeCategoryTotal,
    FeeSchedule,
    FinanceCategory,
    StudentPayment,
    FamilySmsGatewayConfig,
    FamilySmsOutbox,
    FamilySmsPreference,
    ParentStudentLink,
    SchoolYear,
    Student,
    StudentAbsenceRecord,
    StudentPaymentReceipt,
    Subject,
    User,
    utcnow_naive,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_current_establishment_id,
    get_parent_linked_student_ids,
    get_user_accessible_establishment_ids,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_view_class,
    user_can_view_enrollment,
    user_can_view_subject,
)
from yelen_notes.services.finance_service import (
    ALL_ACADEMIC_LEVELS,
    FinanceValidationError,
    allocated_amount_for_fee_total,
    applicable_fee_schedules,
    ensure_default_finance_categories,
    is_financially_blocked,
    record_student_payment,
    remaining_for_schedule,
    total_paid_for_schedule,
    normalize_fee_level,
    schooling_balance_for_enrollment,
)
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_period_class_results,
)
from yelen_notes.services.pdf_service import (
    generate_annual_bulletins_pdf,
    generate_debtor_register_pdf,
    generate_payment_reminders_pdf,
    generate_non_debtor_certificate_pdf,
    generate_school_enrollment_certificate_pdf,
    generate_periodic_bulletins_pdf,
    generate_school_life_register_pdf,
)
from yelen_notes.services.license_feature_service import feature_for_endpoint, is_feature_enabled
from yelen_notes.services.family_sms_service import (
    FamilySmsError,
    SMS_ABSENCE,
    SMS_CANCELLED,
    SMS_PENDING_REVIEW,
    SMS_SENDING,
    SMS_SUBMITTED,
    SMS_FAILED,
    SMS_UNKNOWN,
    SMS_RESULTS,
    SMS_SOURCE_PARENT,
    SMS_SOURCE_SCHOOL,
    cancel_pending_for_link,
    enqueue_for_student,
    normalize_phone_number,
)
from yelen_notes.services.smsgate_local_service import (
    SmsGateEndpoint,
    SmsGateError,
    SmsGateOutcomeUnknown,
    SmsGateRejected,
    check_smsgate_health,
    decrypt_smsgate_password,
    encrypt_smsgate_password,
    normalize_smsgate_base_url,
    send_smsgate_sms,
)

operations_bp = Blueprint("operations", __name__)


def _normalized_class_cycle(academic_class: AcademicClass | None) -> str:
    if academic_class is None:
        return ""
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    return " ".join(
        unicodedata.normalize("NFKD", cycle_name)
        .encode("ascii", "ignore")
        .decode("ascii")
        .casefold()
        .replace("-", " ")
        .replace("_", " ")
        .split()
    )


def _is_secondary_class(academic_class: AcademicClass | None) -> bool:
    cycle = _normalized_class_cycle(academic_class)
    return "secondaire" in cycle or "secondary" in cycle


def _is_primary_class(academic_class: AcademicClass | None) -> bool:
    cycle_words = set(_normalized_class_cycle(academic_class).split())
    return bool(cycle_words & {"primaire", "primary"}) and "post" not in cycle_words


def _require_network_finance_license() -> None:
    feature_code = feature_for_endpoint(request.endpoint)
    if not is_feature_enabled("accounting") or (
        feature_code and not is_feature_enabled(feature_code)
    ):
        abort(403)


def _load_smsgate_endpoint(establishment_id: int) -> SmsGateEndpoint:
    config = FamilySmsGatewayConfig.query.filter_by(establishment_id=establishment_id).first()
    if config is None:
        raise SmsGateError("Aucun serveur local SMSGate n'est configuré pour cet établissement.")
    password = decrypt_smsgate_password(config.password_ciphertext, current_app.config["SECRET_KEY"])
    return SmsGateEndpoint(config.base_url, config.username, password)


@operations_bp.route("/espace-parent")
@any_permission_required("students.view", "bulletins.view", module="students")
def parent_portal():
    """Portail dédié Parent / Tuteur : affiche exclusivement les enfants rattachés au compte (§3.8, §7.C)."""
    linked_ids = get_parent_linked_student_ids(current_user)
    parent_links = {
        link.student_id: link
        for link in ParentStudentLink.query.filter_by(user_id=current_user.id).all()
    }
    enrollments = (
        ClassEnrollment.query.filter(ClassEnrollment.student_id.in_(linked_ids))
        .order_by(ClassEnrollment.id.desc())
        .all()
        if linked_ids
        else []
    )
    cards = []
    for enr in enrollments:
        if not user_can_view_enrollment(current_user, enr):
            continue
        ac = enr.academic_class
        periods = (
            EvaluationPeriod.query.filter_by(school_year_id=ac.school_year_id)
            .order_by(EvaluationPeriod.display_order)
            .all()
        )
        ann = compute_annual_class_results(ac, periods)
        ann_row = ann.all_rows_by_enrollment.get(enr.id)
        absences = (
            StudentAbsenceRecord.query.filter_by(enrollment_id=enr.id)
            .order_by(StudentAbsenceRecord.event_date.desc())
            .limit(10)
            .all()
        )
        period_summaries = []
        for p in periods:
            p_res = compute_period_class_results(ac, p)
            s_res = p_res.all_rows_by_enrollment.get(enr.id)
            period_summaries.append(
                {
                    "period": p,
                    "student_result": s_res,
                    "general_scale": p_res.general_scale,
                }
            )
        cards.append(
            {
                "student": enr.student,
                "academic_class": ac,
                "enrollment": enr,
                "sms_parent_link": parent_links.get(enr.student_id),
                "periods": periods,
                "period_summaries": period_summaries,
                "annual_row": ann_row,
                "financially_blocked": is_financially_blocked(enr.id),
                "absences": absences,
            }
        )

    return render_template(
        "operations/parent_portal.html",
        children_cards=cards,
        can_print_bulletin=has_permission(current_user, "bulletins.print"),
        can_view_absences=has_permission(current_user, "absences.view"),
    )


@operations_bp.route("/espace-parent/communication/<int:student_id>", methods=["POST"])
@any_permission_required("students.view", "bulletins.view", module="students")
def parent_sms_preferences(student_id: int):
    """Le parent règle lui-même les catégories de SMS autorisées pour son enfant."""
    if not is_feature_enabled("parent_portal.overview"):
        abort(403)
    link = ParentStudentLink.query.filter_by(user_id=current_user.id, student_id=student_id).first_or_404()
    allow_results = request.form.get("allow_results") == "1"
    allow_absences = request.form.get("allow_absences") == "1"
    raw_phone = (request.form.get("phone_number") or "").strip()
    try:
        phone = normalize_phone_number(raw_phone) if raw_phone else None
        if (allow_results or allow_absences) and not phone:
            raise FamilySmsError("Renseignez un numéro international avant de consentir aux SMS.")
    except FamilySmsError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("operations.parent_portal"))

    preference = FamilySmsPreference.query.filter_by(parent_student_link_id=link.id).first()
    if preference is None:
        preference = FamilySmsPreference(parent_student_link_id=link.id)
        db.session.add(preference)
    phone_changed = preference.phone_number != phone
    old_results = preference.allow_results
    old_absences = preference.allow_absences
    preference.phone_number = phone
    preference.allow_results = allow_results
    preference.allow_absences = allow_absences
    preference.consent_source = SMS_SOURCE_PARENT
    preference.consent_updated_at = utcnow_naive()
    if phone_changed:
        cancel_pending_for_link(link.id)
    else:
        if old_results and not allow_results:
            cancel_pending_for_link(link.id, category=SMS_RESULTS)
        if old_absences and not allow_absences:
            cancel_pending_for_link(link.id, category=SMS_ABSENCE)
    record_audit_log(
        "FAMILY_SMS_PREFERENCE_PARENT",
        f"Préférences SMS mises à jour par le parent pour l'élève #{student_id}",
        module="communication_familles",
        target_type="ParentStudentLink",
        target_id=link.id,
        details={"results_opt_in": allow_results, "absence_opt_in": allow_absences},
        commit=True,
    )
    flash("Vos choix de messages ont été enregistrés. Aucun SMS n'est envoyé tant qu'un téléphone compatible n'est pas configuré.", "success")
    return redirect(url_for("operations.parent_portal"))


@operations_bp.route("/espace-parent/bulletin/<int:enrollment_id>")
@permission_required("bulletins.print", module="bulletins")
def parent_child_bulletin_pdf(enrollment_id: int):
    if not is_feature_enabled("bulletins_results.bulletins"):
        abort(403)
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    if not user_can_view_enrollment(current_user, enrollment):
        record_audit_log(
            "ACCESS_DENIED",
            f"Accès refusé au bulletin de l'élève #{enrollment_id} pour '{current_user.username}'",
            module="bulletins",
            status="DENIED",
            commit=True,
        )
        abort(403)

    if is_financially_blocked(enrollment.id):
        abort(403)
    ac = enrollment.academic_class
    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    period_id = request.args.get("period_id", type=int)

    if period_id:
        period = db.get_or_404(EvaluationPeriod, period_id)
        if period.school_year_id != ac.school_year_id:
            abort(400)
        p_res = compute_period_class_results(ac, period)
        pdf_bytes = generate_periodic_bulletins_pdf(
            settings, paths, p_res, enrollment_ids=[enrollment.id]
        )
        fname = f"bulletin_{enrollment.student.last_name}_{period.short_code}.pdf"
    else:
        ann_res = compute_annual_class_results(ac)
        pdf_bytes = generate_annual_bulletins_pdf(
            settings, paths, ann_res, enrollment_ids=[enrollment.id]
        )
        fname = f"bulletin_annuel_{enrollment.student.last_name}_{ac.school_year.label}.pdf"

    record_audit_log(
        "BULLETIN_PARENT_DOWNLOAD",
        f"Téléchargement autorisé du bulletin de {enrollment.student.full_name}",
        module="bulletins",
        target_type="ClassEnrollment",
        target_id=enrollment.id,
        commit=True,
    )
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True, download_name=fname)


@operations_bp.route("/communication-familles", methods=["GET", "POST"])
@any_permission_required("users.update", "users.manage", module="users")
def family_sms_center():
    """Saisit les choix familiaux recueillis sur papier et prévisualise la file SMS locale."""
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "save_preference":
            link_id = request.form.get("parent_student_link_id", type=int)
            link = db.get_or_404(ParentStudentLink, link_id)
            if not user_can_access_establishment(current_user, link.student.establishment_id) or not user_can_access_establishment(
                current_user, link.user.establishment_id
            ):
                abort(403)
            allow_results = request.form.get("allow_results") == "1"
            allow_absences = request.form.get("allow_absences") == "1"
            raw_phone = (request.form.get("phone_number") or "").strip()
            try:
                phone = normalize_phone_number(raw_phone) if raw_phone else None
                if (allow_results or allow_absences) and not phone:
                    raise FamilySmsError("Renseignez un numéro international avant d'enregistrer le consentement.")
            except FamilySmsError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("operations.family_sms_center"))

            preference = FamilySmsPreference.query.filter_by(parent_student_link_id=link.id).first()
            if preference is None:
                preference = FamilySmsPreference(parent_student_link_id=link.id)
                db.session.add(preference)
            old_number = preference.phone_number
            old_results = preference.allow_results
            old_absences = preference.allow_absences
            preference.phone_number = phone
            preference.allow_results = allow_results
            preference.allow_absences = allow_absences
            preference.consent_source = SMS_SOURCE_SCHOOL
            preference.consent_updated_at = utcnow_naive()
            if old_number != phone:
                cancel_pending_for_link(link.id)
            else:
                if old_results and not allow_results:
                    cancel_pending_for_link(link.id, category=SMS_RESULTS)
                if old_absences and not allow_absences:
                    cancel_pending_for_link(link.id, category=SMS_ABSENCE)
            record_audit_log(
                "FAMILY_SMS_PREFERENCE_SCHOOL",
                f"Préférences SMS consignées par l'école pour le rattachement parent #{link.id}",
                module="communication_familles",
                target_type="ParentStudentLink",
                target_id=link.id,
                details={"results_opt_in": allow_results, "absence_opt_in": allow_absences},
                commit=True,
            )
            flash("Choix de la famille enregistrés. Conservez le consentement recueilli par l'école.", "success")
            return redirect(url_for("operations.family_sms_center"))

        if action == "save_gateway":
            establishment_id = get_current_establishment_id(current_user)
            if not user_can_access_establishment(current_user, establishment_id):
                abort(403)
            existing = FamilySmsGatewayConfig.query.filter_by(establishment_id=establishment_id).first()
            if request.form.get("clear_gateway") == "1":
                if existing:
                    db.session.delete(existing)
                record_audit_log(
                    "FAMILY_SMS_GATEWAY_REMOVED",
                    "Configuration du serveur local SMSGate supprimée",
                    module="communication_familles",
                    establishment_id=establishment_id,
                    commit=True,
                )
                flash("Configuration SMSGate supprimée.", "info")
                return redirect(url_for("operations.family_sms_center"))
            try:
                base_url = normalize_smsgate_base_url(request.form.get("base_url", ""))
                username = (request.form.get("gateway_username") or "").strip()
                password = request.form.get("gateway_password") or ""
                if not username or len(username) > 128:
                    raise SmsGateError("Le nom d'utilisateur SMSGate est obligatoire (128 caractères maximum).")
                if not existing and not password:
                    raise SmsGateError("Saisissez le mot de passe SMSGate affiché dans Local Server.")
                if len(password) > 256:
                    raise SmsGateError("Le mot de passe SMSGate dépasse 256 caractères.")
            except SmsGateError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("operations.family_sms_center"))

            gateway = existing or FamilySmsGatewayConfig(establishment_id=establishment_id)
            gateway.base_url = base_url
            gateway.username = username
            if password:
                gateway.password_ciphertext = encrypt_smsgate_password(
                    password, current_app.config["SECRET_KEY"]
                )
            db.session.add(gateway)
            record_audit_log(
                "FAMILY_SMS_GATEWAY_SAVED",
                "Configuration du serveur SMSGate mise à jour",
                module="communication_familles",
                establishment_id=establishment_id,
                details={"host": base_url},
                commit=True,
            )
            flash("Configuration SMSGate enregistrée; les identifiants sont chiffrés localement.", "success")
            return redirect(url_for("operations.family_sms_center"))

        if action == "test_gateway":
            establishment_id = get_current_establishment_id(current_user)
            if not user_can_access_establishment(current_user, establishment_id):
                abort(403)
            try:
                check_smsgate_health(_load_smsgate_endpoint(establishment_id))
            except SmsGateError as exc:
                flash(f"SMSGate injoignable : {exc}", "danger")
            else:
                record_audit_log(
                    "FAMILY_SMS_GATEWAY_TESTED",
                    "Test de disponibilité du serveur SMSGate réussi",
                    module="communication_familles",
                    establishment_id=establishment_id,
                    commit=True,
                )
                flash("SMSGate répond sur le réseau local. Aucun SMS de test n'a été envoyé.", "success")
            return redirect(url_for("operations.family_sms_center"))

        if action == "send_message":
            outbox_id = request.form.get("outbox_id", type=int)
            item = db.get_or_404(FamilySmsOutbox, outbox_id)
            if not user_can_access_establishment(current_user, item.establishment_id):
                abort(403)
            if item.status != SMS_PENDING_REVIEW:
                flash("Ce message n'est plus en attente de validation; aucun renvoi automatique n'est autorisé.", "warning")
                return redirect(url_for("operations.family_sms_center"))
            link = db.session.get(ParentStudentLink, item.parent_student_link_id)
            preference = (
                FamilySmsPreference.query.filter_by(parent_student_link_id=item.parent_student_link_id).first()
                if link
                else None
            )
            consent_is_current = bool(
                preference
                and preference.phone_number == item.destination_phone
                and (
                    preference.allow_absences if item.category == SMS_ABSENCE else preference.allow_results
                )
            )
            if not consent_is_current:
                item.status = SMS_CANCELLED
                item.cancelled_at = utcnow_naive()
                item.destination_phone = ""
                item.message_text = ""
                db.session.commit()
                flash("Consentement ou numéro modifié : le message a été annulé.", "warning")
                return redirect(url_for("operations.family_sms_center"))
            try:
                endpoint = _load_smsgate_endpoint(item.establishment_id)
                normalize_smsgate_base_url(endpoint.base_url)
            except SmsGateError as exc:
                flash(f"Configuration SMSGate invalide : {exc}", "danger")
                return redirect(url_for("operations.family_sms_center"))

            item.status = SMS_SENDING
            item.last_error = None
            db.session.commit()
            try:
                result = send_smsgate_sms(
                    endpoint,
                    phone_number=item.destination_phone,
                    message=item.message_text,
                )
            except SmsGateRejected as exc:
                item.status = SMS_FAILED
                item.last_error = str(exc)[:400]
                item.destination_phone = ""
                item.message_text = ""
                record_audit_log(
                    "FAMILY_SMS_REJECTED",
                    f"SMSGate a refusé le message préparé #{item.id}",
                    module="communication_familles",
                    establishment_id=item.establishment_id,
                    target_type="FamilySmsOutbox",
                    target_id=item.id,
                    details={"status": "FAILED"},
                    commit=True,
                )
                flash("SMSGate a refusé ce message. Consultez le motif; aucun nouvel essai automatique ne sera lancé.", "danger")
            except SmsGateOutcomeUnknown as exc:
                item.status = SMS_UNKNOWN
                item.last_error = str(exc)[:400]
                record_audit_log(
                    "FAMILY_SMS_OUTCOME_UNKNOWN",
                    f"Résultat incertain pour le message préparé #{item.id}; vérifier le téléphone avant toute action",
                    module="communication_familles",
                    establishment_id=item.establishment_id,
                    target_type="FamilySmsOutbox",
                    target_id=item.id,
                    details={"status": "UNKNOWN"},
                    commit=True,
                )
                flash("Résultat d'envoi incertain. Vérifiez SMSGate sur le téléphone; ne renvoyez pas ce message pour éviter un doublon.", "warning")
            except SmsGateError as exc:
                item.status = SMS_FAILED
                item.last_error = str(exc)[:400]
                item.destination_phone = ""
                item.message_text = ""
                record_audit_log(
                    "FAMILY_SMS_FAILED",
                    f"Échec de la transmission locale du message préparé #{item.id}",
                    module="communication_familles",
                    establishment_id=item.establishment_id,
                    target_type="FamilySmsOutbox",
                    target_id=item.id,
                    details={"status": "FAILED"},
                    commit=True,
                )
                flash(f"Échec de la transmission SMSGate : {exc}", "danger")
            else:
                item.status = SMS_SUBMITTED
                item.gateway_message_id = result.message_id
                item.submitted_at = utcnow_naive()
                item.destination_phone = ""
                item.message_text = ""
                item.last_error = None
                record_audit_log(
                    "FAMILY_SMS_SUBMITTED",
                    f"SMSGate a accepté le message préparé #{item.id}",
                    module="communication_familles",
                    establishment_id=item.establishment_id,
                    target_type="FamilySmsOutbox",
                    target_id=item.id,
                    details={"gateway_message_id": result.message_id},
                    commit=True,
                )
                flash("SMSGate a accepté le SMS. Vérifiez son état de livraison dans l'application du téléphone.", "success")
            return redirect(url_for("operations.family_sms_center"))

        if action == "cancel_message":
            outbox_id = request.form.get("outbox_id", type=int)
            item = db.get_or_404(FamilySmsOutbox, outbox_id)
            if not user_can_access_establishment(current_user, item.establishment_id):
                abort(403)
            if item.status == SMS_PENDING_REVIEW:
                item.status = SMS_CANCELLED
                item.cancelled_at = utcnow_naive()
                item.destination_phone = ""
                item.message_text = ""
                record_audit_log(
                    "FAMILY_SMS_CANCEL",
                    f"Message familial préparé annulé (référence #{item.id})",
                    module="communication_familles",
                    target_type="FamilySmsOutbox",
                    target_id=item.id,
                    commit=True,
                )
                flash("Message annulé; aucun SMS n'a été envoyé.", "info")
            return redirect(url_for("operations.family_sms_center"))

        abort(400)

    allowed = get_user_accessible_establishment_ids(current_user)
    links_query = ParentStudentLink.query.join(ParentStudentLink.user).filter(User.is_active.is_(True))
    if allowed is not None:
        links_query = links_query.filter(User.establishment_id.in_(allowed))
    links = [
        link
        for link in links_query.order_by(User.full_name, ParentStudentLink.student_id).limit(1000).all()
        if user_can_access_establishment(current_user, link.student.establishment_id)
    ]

    outbox_query = FamilySmsOutbox.query
    if allowed is not None:
        outbox_query = outbox_query.filter(FamilySmsOutbox.establishment_id.in_(allowed))
    outbox = outbox_query.order_by(FamilySmsOutbox.created_at.desc(), FamilySmsOutbox.id.desc()).limit(250).all()
    establishment_id = get_current_establishment_id(current_user)
    gateway_config = FamilySmsGatewayConfig.query.filter_by(establishment_id=establishment_id).first()
    return render_template(
        "operations/family_sms_center.html",
        parent_links=links,
        outbox=outbox,
        gateway_config=gateway_config,
        gateway_configured=bool(gateway_config),
    )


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
        academic_class.titulaire_name if primary_class else None,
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


@operations_bp.route("/comptabilite", methods=["GET", "POST"])
@permission_required("accounting.view", module="accounting")
def accounting_manage():
    """Module Comptabilité isolé par établissement et réservé à la licence réseau."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    can_create = has_permission(current_user, "accounting.create")
    can_validate = has_permission(current_user, "accounting.validate")
    can_delete = has_permission(current_user, "accounting.delete")
    can_export = has_permission(current_user, "accounting.export")

    if request.method == "POST":
        action = request.form.get("action") or "create"
        if action == "create":
            if not can_create:
                abort(403)
            entry_type = (request.form.get("entry_type") or "RECETTE").strip().upper()[:30]
            if entry_type == "PAIEMENT":
                flash("Les paiements d'élèves doivent passer par « Enregistrer un paiement élève » afin d'être associés à une rubrique et de générer un reçu.", "warning")
                return redirect(url_for("operations.student_payment_record"))
            if entry_type not in {"RECETTE", "DEPENSE"}:
                flash("Type d'écriture invalide.", "danger")
                return redirect(url_for("operations.accounting_manage"))
            ref = (request.form.get("reference") or "").strip()[:60]
            label = (request.form.get("label") or "").strip()[:200]
            try:
                amount = Decimal((request.form.get("amount") or "0").replace(",", "."))
                entry_date = datetime.strptime(request.form.get("entry_date") or "", "%Y-%m-%d").date()
            except (InvalidOperation, ValueError):
                flash("Montant ou date comptable invalide.", "danger")
                return redirect(url_for("operations.accounting_manage"))
            if not ref or not label or amount <= 0:
                flash("Référence, libellé et montant positif sont obligatoires.", "danger")
                return redirect(url_for("operations.accounting_manage"))

            entry = AccountingEntry(
                establishment_id=est_id,
                entry_date=entry_date,
                entry_type=entry_type,
                reference=ref,
                label=label,
                amount=amount,
                is_validated=False,
                recorded_by_id=current_user.id,
            )
            db.session.add(entry)
            db.session.flush()
            record_audit_log(
                "ACCOUNTING_CREATE",
                f"Écriture comptable {entry_type} '{ref}' ({amount} FCFA)",
                module="accounting",
                establishment_id=est_id,
                target_type="AccountingEntry",
                target_id=entry.id,
                commit=True,
            )
            flash(f"Écriture « {ref} » enregistrée.", "success")
            return redirect(url_for("operations.accounting_manage"))

        if action == "validate":
            if not can_validate:
                abort(403)
            entry_id = request.form.get("entry_id", type=int)
            entry = db.get_or_404(AccountingEntry, entry_id)
            if entry.establishment_id != est_id:
                abort(403)
            entry.is_validated = True
            record_audit_log(
                "ACCOUNTING_VALIDATE",
                f"Validation de l'écriture comptable '{entry.reference}'",
                module="accounting",
                establishment_id=est_id,
                target_type="AccountingEntry",
                target_id=entry.id,
                commit=True,
            )
            flash(f"Écriture « {entry.reference} » validée.", "success")
            return redirect(url_for("operations.accounting_manage"))

        if action == "delete":
            if not can_delete:
                abort(403)
            entry_id = request.form.get("entry_id", type=int)
            entry = db.get_or_404(AccountingEntry, entry_id)
            if entry.establishment_id != est_id:
                abort(403)
            ref_name = entry.reference
            db.session.delete(entry)
            record_audit_log(
                "ACCOUNTING_DELETE",
                f"Suppression de l'écriture comptable '{ref_name}'",
                module="accounting",
                establishment_id=est_id,
                commit=True,
            )
            flash(f"Écriture « {ref_name} » supprimée.", "info")
            return redirect(url_for("operations.accounting_manage"))

    entries = (
        AccountingEntry.query.filter_by(establishment_id=est_id)
        .order_by(AccountingEntry.entry_date.desc(), AccountingEntry.id.desc())
        .limit(200)
        .all()
    )
    receipt_search = (request.args.get("receipt_search") or "").strip()[:100]
    receipts_query = StudentPaymentReceipt.query.filter_by(establishment_id=est_id)
    if receipt_search:
        search_pattern = f"%{receipt_search}%"
        receipts_query = (
            receipts_query.join(ClassEnrollment, StudentPaymentReceipt.enrollment_id == ClassEnrollment.id)
            .join(Student, ClassEnrollment.student_id == Student.id)
            .filter(or_(
                StudentPaymentReceipt.receipt_number.ilike(search_pattern),
                Student.last_name.ilike(search_pattern),
                Student.first_names.ilike(search_pattern),
                Student.unique_code.ilike(search_pattern),
            ))
        )
    receipt_count = receipts_query.count()
    receipt_page_size = 50
    receipt_page_count = max(1, (receipt_count + receipt_page_size - 1) // receipt_page_size)
    receipt_page = max(1, request.args.get("receipt_page", type=int) or 1)
    receipt_page = min(receipt_page, receipt_page_count)
    student_receipts = (
        receipts_query.order_by(StudentPaymentReceipt.payment_date.desc(), StudentPaymentReceipt.id.desc())
        .offset((receipt_page - 1) * receipt_page_size)
        .limit(receipt_page_size)
        .all()
    )
    receipt_summaries = [
        (receipt, sum((Decimal(str(line.amount)) for line in receipt.payments), Decimal("0.00")))
        for receipt in student_receipts
    ]
    total_student_payments = Decimal(str(
        db.session.query(db.func.coalesce(db.func.sum(StudentPayment.amount), 0))
        .filter_by(establishment_id=est_id).scalar() or 0
    ))
    total_recettes = Decimal(str(
        db.session.query(db.func.coalesce(db.func.sum(AccountingEntry.amount), 0))
        .filter(AccountingEntry.establishment_id == est_id, AccountingEntry.entry_type != "DEPENSE")
        .scalar() or 0
    )) + total_student_payments
    total_depenses = Decimal(str(
        db.session.query(db.func.coalesce(db.func.sum(AccountingEntry.amount), 0))
        .filter_by(establishment_id=est_id, entry_type="DEPENSE").scalar() or 0
    ))

    accounting_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(
        SchoolYear.start_date.desc(), SchoolYear.id.desc()
    ).all()
    requested_summary_year_id = request.args.get("summary_year_id", type=int)
    summary_year = next(
        (year for year in accounting_years if year.id == requested_summary_year_id),
        None,
    )
    if summary_year is None:
        active_year = get_selected_school_year()
        summary_year = next(
            (year for year in accounting_years if active_year and year.id == active_year.id),
            accounting_years[0] if accounting_years else None,
        )

    fee_collection_cards = []
    if summary_year is not None:
        fee_schedules = (
            FeeSchedule.query.join(FinanceCategory, FinanceCategory.id == FeeSchedule.category_id)
            .filter(
                FeeSchedule.establishment_id == est_id,
                FeeSchedule.school_year_id == summary_year.id,
                FinanceCategory.establishment_id == est_id,
            )
            .order_by(FinanceCategory.name, FeeSchedule.name, FeeSchedule.academic_level, FeeSchedule.id)
            .all()
        )
        enrollments_for_summary = (
            ClassEnrollment.query.join(AcademicClass, AcademicClass.id == ClassEnrollment.class_id)
            .filter(
                ClassEnrollment.school_year_id == summary_year.id,
                AcademicClass.school_year_id == summary_year.id,
                db.func.coalesce(AcademicClass.establishment_id, summary_year.establishment_id) == est_id,
            )
            .all()
        )
        enrollment_ids = [enrollment.id for enrollment in enrollments_for_summary]
        schedule_ids = [schedule.id for schedule in fee_schedules]
        payments_by_enrollment_schedule = {}
        if enrollment_ids and schedule_ids:
            payment_rows = (
                db.session.query(
                    StudentPayment.enrollment_id,
                    StudentPayment.fee_schedule_id,
                    db.func.sum(StudentPayment.amount),
                )
                .filter(
                    StudentPayment.establishment_id == est_id,
                    StudentPayment.enrollment_id.in_(enrollment_ids),
                    StudentPayment.fee_schedule_id.in_(schedule_ids),
                )
                .group_by(StudentPayment.enrollment_id, StudentPayment.fee_schedule_id)
                .all()
            )
            payments_by_enrollment_schedule = {
                (enrollment_id, schedule_id): Decimal(str(amount or 0))
                for enrollment_id, schedule_id, amount in payment_rows
            }

        for schedule in fee_schedules:
            level_scope = (schedule.academic_level or "").strip()
            applicable_enrollments = [
                enrollment for enrollment in enrollments_for_summary
                if level_scope in {"", "*"}
                or (enrollment.academic_class.level_label or "").strip() == level_scope
            ]
            amount_per_student = Decimal(str(schedule.amount_due))
            due_amount = amount_per_student * len(applicable_enrollments)
            covered_amount = sum(
                (
                    payments_by_enrollment_schedule.get((enrollment.id, schedule.id), Decimal("0.00"))
                    for enrollment in applicable_enrollments
                ),
                Decimal("0.00"),
            )
            remaining_amount = max(Decimal("0.00"), due_amount - covered_amount)
            recovery_rate = (
                (covered_amount * Decimal("100") / due_amount).quantize(Decimal("0.1"))
                if due_amount > 0
                else None
            )
            fee_collection_cards.append({
                "schedule": schedule,
                "student_count": len(applicable_enrollments),
                "due": due_amount,
                "covered": covered_amount,
                "remaining": remaining_amount,
                "rate": recovery_rate,
            })

    fee_collection_totals = {
        "due": sum((item["due"] for item in fee_collection_cards), Decimal("0.00")),
        "covered": sum((item["covered"] for item in fee_collection_cards), Decimal("0.00")),
        "remaining": sum((item["remaining"] for item in fee_collection_cards), Decimal("0.00")),
    }
    fee_collection_totals["rate"] = (
        (fee_collection_totals["covered"] * Decimal("100") / fee_collection_totals["due"]).quantize(Decimal("0.1"))
        if fee_collection_totals["due"] > 0
        else None
    )
    active_accounting_tab = "recovery" if request.args.get("tab") == "recovery" else "journal"

    return render_template(
        "operations/accounting.html",
        entries=entries,
        accounting_years=accounting_years,
        summary_year=summary_year,
        fee_collection_cards=fee_collection_cards,
        fee_collection_totals=fee_collection_totals,
        collection_report_date=date.today(),
        active_accounting_tab=active_accounting_tab,
        student_receipts=student_receipts,
        receipt_summaries=receipt_summaries,
        receipt_search=receipt_search,
        receipt_count=receipt_count,
        receipt_page=receipt_page,
        receipt_page_count=receipt_page_count,
        total_recettes=total_recettes,
        total_depenses=total_depenses,
        solde=(total_recettes - total_depenses),
        today_iso=date.today().isoformat(),
        can_create=can_create,
        can_validate=can_validate,
        can_delete=can_delete,
        can_export=can_export,
    )


@operations_bp.route("/comptabilite/etat-paiements")
@permission_required("accounting.view", module="accounting")
def student_payment_report():
    """État imprimable des paiements filtré par année scolaire et période calendaire."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not school_years:
        flash("Aucune année scolaire n'est configurée pour cet établissement.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    requested_year_id = request.args.get("school_year_id", type=int)
    selected_year = next((year for year in school_years if year.id == requested_year_id), None)
    if selected_year is None:
        selected_year = get_selected_school_year()
        if selected_year not in school_years:
            selected_year = school_years[0]

    raw_start = request.args.get("date_start")
    raw_end = request.args.get("date_end")
    start_date = selected_year.start_date if not raw_start else None
    end_date = selected_year.end_date if not raw_end else None
    period_valid = True
    try:
        if raw_start:
            start_date = datetime.strptime(raw_start, "%Y-%m-%d").date()
        if raw_end:
            end_date = datetime.strptime(raw_end, "%Y-%m-%d").date()
    except ValueError:
        period_valid = False
        flash("Saisissez des dates valides pour la période.", "danger")
    if start_date is None or end_date is None:
        period_valid = False
    elif start_date > end_date:
        period_valid = False
        flash("La date de début doit précéder ou être égale à la date de fin.", "danger")

    grouped_receipts = {}
    if period_valid:
        payment_rows = (
            StudentPayment.query.join(FeeSchedule, FeeSchedule.id == StudentPayment.fee_schedule_id)
            .filter(
                StudentPayment.establishment_id == est_id,
                FeeSchedule.establishment_id == est_id,
                FeeSchedule.school_year_id == selected_year.id,
                StudentPayment.payment_date >= start_date,
                StudentPayment.payment_date <= end_date,
            )
            .order_by(StudentPayment.payment_date, StudentPayment.receipt_id, StudentPayment.id)
            .all()
        )
        for payment in payment_rows:
            key = payment.receipt_id or payment.id
            if key not in grouped_receipts:
                grouped_receipts[key] = {
                    "receipt": payment.receipt,
                    "receipt_number": payment.receipt.receipt_number if payment.receipt else payment.receipt_number,
                    "payment_date": payment.payment_date,
                    "payment_method": payment.receipt.payment_method if payment.receipt else payment.payment_method,
                    "student": payment.enrollment.student,
                    "academic_class": payment.enrollment.academic_class,
                    "recorded_by": payment.receipt.recorded_by if payment.receipt else payment.recorded_by,
                    "lines": [],
                    "amount": Decimal("0.00"),
                }
            grouped_receipts[key]["lines"].append(payment)
            grouped_receipts[key]["amount"] += Decimal(str(payment.amount))

    payment_receipts = list(grouped_receipts.values())
    total_received = sum((receipt["amount"] for receipt in payment_receipts), Decimal("0.00"))
    total_lines = sum((len(receipt["lines"]) for receipt in payment_receipts), 0)
    return render_template(
        "operations/student_payment_report.html",
        school_years=school_years,
        selected_year=selected_year,
        date_start=start_date.isoformat() if start_date else (raw_start or ""),
        date_end=end_date.isoformat() if end_date else (raw_end or ""),
        period_start=start_date,
        period_end=end_date,
        period_valid=period_valid,
        payment_receipts=payment_receipts,
        total_received=total_received,
        receipt_count=len(payment_receipts),
        total_lines=total_lines,
    )


@operations_bp.route("/comptabilite/redevables")
@permission_required("accounting.view", module="accounting")
def debtor_register():
    """Fiche imprimable des soldes restant dus, regroupée par classe et catégorie de frais."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not school_years:
        flash("Aucune année scolaire n'est configurée pour cet établissement.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    requested_year_id = request.args.get("school_year_id", type=int)
    selected_year = next((year for year in school_years if year.id == requested_year_id), None)
    if selected_year is None:
        selected_year = get_selected_school_year()
        if selected_year not in school_years:
            selected_year = school_years[0]

    classes = (
        AcademicClass.query.filter_by(school_year_id=selected_year.id)
        .filter(db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id)
        .order_by(AcademicClass.display_order, AcademicClass.name)
        .all()
    )
    enrollments = (
        ClassEnrollment.query.join(AcademicClass, AcademicClass.id == ClassEnrollment.class_id)
        .filter(AcademicClass.school_year_id == selected_year.id)
        .filter(db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id)
        .order_by(AcademicClass.display_order, AcademicClass.name, ClassEnrollment.roll_number, ClassEnrollment.id)
        .all()
    )
    schedules = (
        FeeSchedule.query.join(FinanceCategory, FinanceCategory.id == FeeSchedule.category_id)
        .filter(
            FeeSchedule.establishment_id == est_id,
            FeeSchedule.school_year_id == selected_year.id,
        )
        .order_by(FinanceCategory.name, FeeSchedule.name, FeeSchedule.id)
        .all()
    )
    schedule_ids = [schedule.id for schedule in schedules]
    paid_by_enrollment_schedule = {}
    if schedule_ids:
        paid_rows = (
            db.session.query(
                StudentPayment.enrollment_id,
                StudentPayment.fee_schedule_id,
                db.func.sum(StudentPayment.amount),
            )
            .filter(
                StudentPayment.establishment_id == est_id,
                StudentPayment.fee_schedule_id.in_(schedule_ids),
            )
            .group_by(StudentPayment.enrollment_id, StudentPayment.fee_schedule_id)
            .all()
        )
        paid_by_enrollment_schedule = {
            (enrollment_id, schedule_id): Decimal(str(amount or 0))
            for enrollment_id, schedule_id, amount in paid_rows
        }

    class_sections = []
    outstanding_total = Decimal("0.00")
    due_total = Decimal("0.00")
    paid_total = Decimal("0.00")
    debtor_student_ids = set()
    for academic_class in classes:
        class_enrollments = [item for item in enrollments if item.class_id == academic_class.id]
        level = (academic_class.level_label or "").strip()
        applicable_schedules_for_class = [
            item for item in schedules if item.academic_level in (None, "", level)
        ]
        category_groups = {}
        for enrollment in class_enrollments:
            grouped_for_enrollment = {}
            for schedule in applicable_schedules_for_class:
                due = Decimal(str(schedule.amount_due))
                paid = paid_by_enrollment_schedule.get((enrollment.id, schedule.id), Decimal("0.00"))
                remaining = max(Decimal("0.00"), due - paid)
                category = schedule.category
                group = grouped_for_enrollment.setdefault(
                    category.id,
                    {"category": category, "due": Decimal("0.00"), "paid": Decimal("0.00"), "remaining": Decimal("0.00"), "fee_names": []},
                )
                if schedule.name not in group["fee_names"]:
                    group["fee_names"].append(schedule.name)
                group["due"] += due
                group["paid"] += paid
                group["remaining"] += remaining
            for category_id, balance in grouped_for_enrollment.items():
                if balance["remaining"] <= 0:
                    continue
                category_group = category_groups.setdefault(
                    category_id,
                    {"category": balance["category"], "rows": [], "due": Decimal("0.00"), "paid": Decimal("0.00"), "remaining": Decimal("0.00")},
                )
                category_group["rows"].append({"enrollment": enrollment, **balance})
                for key in ("due", "paid", "remaining"):
                    category_group[key] += balance[key]
                due_total += balance["due"]
                paid_total += balance["paid"]
                outstanding_total += balance["remaining"]
                debtor_student_ids.add(enrollment.student_id)
        ordered_categories = sorted(category_groups.values(), key=lambda item: item["category"].name.casefold())
        for category_group in ordered_categories:
            category_group["rows"].sort(
                key=lambda row: (row["enrollment"].student.last_name.casefold(), row["enrollment"].student.first_names.casefold())
            )
        if ordered_categories:
            class_sections.append({"academic_class": academic_class, "categories": ordered_categories})

    if request.args.get("format") == "pdf":
        pdf_bytes = generate_debtor_register_pdf(
            EstablishmentSettings.get_singleton(),
            current_app.config["RUNTIME_PATHS"],
            selected_year.label,
            class_sections,
            len(debtor_student_ids),
            outstanding_total,
        )
        record_audit_log(
            "DEBTOR_REGISTER_PDF_EXPORT",
            f"Export PDF de la fiche des redevables ({selected_year.label}, {len(debtor_student_ids)} élève(s))",
            module="accounting",
            establishment_id=est_id,
            commit=True,
        )
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="fiche_des_redevables.pdf",
        )

    return render_template(
        "operations/debtor_register.html",
        school_years=school_years,
        selected_year=selected_year,
        class_sections=class_sections,
        debtor_count=len(debtor_student_ids),
        due_total=due_total,
        paid_total=paid_total,
        outstanding_total=outstanding_total,
    )


@operations_bp.route("/comptabilite/relances")
@permission_required("accounting.view", module="accounting")
def payment_reminders():
    """Prépare l'aperçu et le PDF de relances des élèves avec un solde positif dans une catégorie."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not school_years:
        flash("Aucune année scolaire n'est configurée pour cet établissement.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    requested_year_id = request.args.get("school_year_id", type=int)
    selected_year = next((year for year in school_years if year.id == requested_year_id), None)
    if selected_year is None:
        selected_year = get_selected_school_year()
        if selected_year not in school_years:
            selected_year = school_years[0]

    categories = (
        FinanceCategory.query.join(FeeSchedule, FeeSchedule.category_id == FinanceCategory.id)
        .filter(
            FinanceCategory.establishment_id == est_id,
            FeeSchedule.establishment_id == est_id,
            FeeSchedule.school_year_id == selected_year.id,
        )
        .distinct()
        .order_by(FinanceCategory.name)
        .all()
    )
    requested_category_id = request.args.get("category_id", type=int)
    selected_category = next((item for item in categories if item.id == requested_category_id), None)

    classes = (
        AcademicClass.query.filter_by(school_year_id=selected_year.id)
        .filter(db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id)
        .order_by(AcademicClass.display_order, AcademicClass.name)
        .all()
    )
    requested_class_id = request.args.get("class_id", type=int)
    selected_class = next((item for item in classes if item.id == requested_class_id), None)

    issue_raw = request.args.get("issue_date", "")
    due_raw = request.args.get("due_date", "")
    issue_date = date.today()
    due_date = None
    valid_dates = True
    try:
        if issue_raw:
            issue_date = datetime.strptime(issue_raw, "%Y-%m-%d").date()
        if due_raw:
            due_date = datetime.strptime(due_raw, "%Y-%m-%d").date()
    except ValueError:
        valid_dates = False
        flash("La date de relance ou la date limite n'est pas valide.", "danger")
    if due_date and due_date < issue_date:
        valid_dates = False
        flash("La date limite de paiement ne peut pas précéder la date de relance.", "danger")

    reminders = []
    if selected_category is not None:
        enrollment_query = (
            ClassEnrollment.query.join(AcademicClass, AcademicClass.id == ClassEnrollment.class_id)
            .filter(
                AcademicClass.school_year_id == selected_year.id,
                db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id,
                ClassEnrollment.is_active.is_(True),
            )
        )
        if selected_class is not None:
            enrollment_query = enrollment_query.filter(ClassEnrollment.class_id == selected_class.id)
        enrollments = enrollment_query.order_by(
            AcademicClass.display_order,
            AcademicClass.name,
            ClassEnrollment.roll_number,
            ClassEnrollment.id,
        ).all()

        schedules = (
            FeeSchedule.query.filter_by(
                establishment_id=est_id,
                school_year_id=selected_year.id,
                category_id=selected_category.id,
            )
            .order_by(FeeSchedule.name, FeeSchedule.id)
            .all()
        )
        schedule_ids = [schedule.id for schedule in schedules]
        enrollment_ids = [item.id for item in enrollments]
        paid_map = {}
        if schedule_ids and enrollment_ids:
            paid_rows = (
                db.session.query(
                    StudentPayment.enrollment_id,
                    StudentPayment.fee_schedule_id,
                    db.func.sum(StudentPayment.amount),
                )
                .filter(
                    StudentPayment.establishment_id == est_id,
                    StudentPayment.enrollment_id.in_(enrollment_ids),
                    StudentPayment.fee_schedule_id.in_(schedule_ids),
                )
                .group_by(StudentPayment.enrollment_id, StudentPayment.fee_schedule_id)
                .all()
            )
            paid_map = {
                (enrollment_id, schedule_id): Decimal(str(amount or 0))
                for enrollment_id, schedule_id, amount in paid_rows
            }

        for enrollment in enrollments:
            level = (enrollment.academic_class.level_label or "").strip()
            applicable = [schedule for schedule in schedules if schedule.academic_level in (None, "", level)]
            due_amount = Decimal("0.00")
            paid_amount = Decimal("0.00")
            remaining_amount = Decimal("0.00")
            for schedule in applicable:
                due = Decimal(str(schedule.amount_due))
                paid = paid_map.get((enrollment.id, schedule.id), Decimal("0.00"))
                due_amount += due
                paid_amount += paid
                remaining_amount += max(Decimal("0.00"), due - paid)
            if remaining_amount > 0:
                reminders.append({
                    "student_name": enrollment.student.full_name,
                    "student_code": enrollment.student.unique_code,
                    "class_name": enrollment.academic_class.name,
                    "roll_number": enrollment.roll_number,
                    "due": due_amount,
                    "paid": paid_amount,
                    "remaining": remaining_amount,
                })

    if request.args.get("format") == "pdf":
        if selected_category is None:
            flash("Sélectionnez une catégorie de paiement pour produire les relances.", "warning")
        elif not valid_dates:
            pass
        elif not reminders:
            flash("Aucun élève redevable dans cette catégorie avec les filtres sélectionnés.", "info")
        else:
            signatory_name = (request.args.get("signatory_name") or current_user.full_name or "L'Intendant").strip()
            pdf_bytes = generate_payment_reminders_pdf(
                EstablishmentSettings.get_singleton(),
                current_app.config["RUNTIME_PATHS"],
                selected_year.label,
                selected_category.name,
                reminders,
                issue_date,
                due_date,
                signatory_name,
            )
            record_audit_log(
                "PAYMENT_REMINDERS_PDF_EXPORT",
                f"Génération PDF de {len(reminders)} relance(s) — {selected_category.name} ({selected_year.label})",
                module="accounting",
                establishment_id=est_id,
                commit=True,
            )
            return send_file(
                io.BytesIO(pdf_bytes),
                mimetype="application/pdf",
                as_attachment=True,
                download_name="relances_paiement.pdf",
            )

    return render_template(
        "operations/payment_reminders.html",
        school_years=school_years,
        selected_year=selected_year,
        categories=categories,
        selected_category=selected_category,
        classes=classes,
        selected_class=selected_class,
        reminders=reminders,
        issue_date=issue_raw or date.today().isoformat(),
        due_date=due_raw,
        signatory_name=(request.args.get("signatory_name") or current_user.full_name or "L'Intendant").strip(),
        valid_dates=valid_dates,
    )


@operations_bp.route("/comptabilite/attestations-non-redevance")
@permission_required("accounting.view", module="accounting")
def non_debtor_certificates():
    """Liste les inscriptions actives dont les frais de scolarité applicables sont soldés."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not school_years:
        flash("Aucune année scolaire n'est configurée pour cet établissement.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    requested_year_id = request.args.get("school_year_id", type=int)
    selected_year = next((year for year in school_years if year.id == requested_year_id), None)
    if selected_year is None:
        selected_year = get_selected_school_year()
        if selected_year not in school_years:
            selected_year = school_years[0]

    classes = (
        AcademicClass.query.filter_by(school_year_id=selected_year.id)
        .filter(db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id)
        .order_by(AcademicClass.display_order, AcademicClass.name)
        .all()
    )
    requested_class_id = request.args.get("class_id", type=int)
    selected_class = next((item for item in classes if item.id == requested_class_id), None)

    issue_date_raw = request.args.get("issue_date", "")
    try:
        issue_date = datetime.strptime(issue_date_raw, "%Y-%m-%d").date() if issue_date_raw else date.today()
        valid_issue_date = True
    except ValueError:
        issue_date = date.today()
        valid_issue_date = False
        flash("La date d'émission de l'attestation est invalide.", "danger")

    signatory_name = (request.args.get("signatory_name") or current_user.full_name or "").strip()
    signatory_title = (request.args.get("signatory_title") or "Responsable financier").strip()
    eligible_enrollments = []
    if selected_class is not None and valid_issue_date:
        enrollments = (
            ClassEnrollment.query.filter_by(class_id=selected_class.id, is_active=True)
            .order_by(ClassEnrollment.roll_number, ClassEnrollment.id)
            .all()
        )
        for enrollment in enrollments:
            balance = schooling_balance_for_enrollment(enrollment)
            # Refuse les attestations en absence de rubrique configurée : zéro configuré n'est pas une preuve de paiement.
            if balance and balance["due"] > 0 and balance["remaining"] <= 0:
                eligible_enrollments.append({"enrollment": enrollment, "balance": balance})

    return render_template(
        "operations/non_debtor_certificates.html",
        school_years=school_years,
        selected_year=selected_year,
        classes=classes,
        selected_class=selected_class,
        eligible_enrollments=eligible_enrollments,
        issue_date=issue_date_raw or date.today().isoformat(),
        signatory_name=signatory_name,
        signatory_title=signatory_title,
        valid_issue_date=valid_issue_date,
    )


@operations_bp.route("/comptabilite/attestation-non-redevance/<int:enrollment_id>/pdf")
@permission_required("accounting.view", module="accounting")
def non_debtor_certificate_pdf(enrollment_id: int):
    """Génère une attestation seulement après revérification immédiate du solde de scolarité."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    academic_class = enrollment.academic_class
    school_year = academic_class.school_year
    if (
        not enrollment.is_active
        or (academic_class.establishment_id or school_year.establishment_id or 1) != est_id
        or request.args.get("school_year_id", type=int) != school_year.id
        or request.args.get("class_id", type=int) != academic_class.id
    ):
        abort(404)

    balance = schooling_balance_for_enrollment(enrollment)
    if balance is None or balance["due"] <= 0 or balance["remaining"] > 0:
        record_audit_log(
            "NON_DEBT_CERTIFICATE_REFUSED",
            f"Attestation de non-redevance refusée pour {enrollment.student.full_name} : solde de scolarité non soldé ou non configuré",
            module="accounting",
            establishment_id=est_id,
            target_type="ClassEnrollment",
            target_id=enrollment.id,
            status="REFUSED",
            commit=True,
        )
        abort(403, description="Attestation impossible : le solde de scolarité n'est pas entièrement réglé.")

    issue_date_raw = request.args.get("issue_date", "")
    try:
        issue_date = datetime.strptime(issue_date_raw, "%Y-%m-%d").date() if issue_date_raw else date.today()
    except ValueError:
        abort(400, description="La date d'émission de l'attestation est invalide.")
    signatory_name = (request.args.get("signatory_name") or current_user.full_name or "").strip()
    signatory_title = (request.args.get("signatory_title") or "Responsable financier").strip()
    if not signatory_name or not signatory_title:
        abort(400, description="Renseignez le nom et la fonction du signataire.")

    pdf_bytes = generate_non_debtor_certificate_pdf(
        EstablishmentSettings.get_singleton(),
        current_app.config["RUNTIME_PATHS"],
        school_year_label=school_year.label,
        student_name=enrollment.student.full_name,
        student_code=enrollment.student.unique_code,
        class_name=academic_class.name,
        issue_date=issue_date,
        signatory_name=signatory_name,
        signatory_title=signatory_title,
    )
    record_audit_log(
        "NON_DEBT_CERTIFICATE_PDF_EXPORT",
        f"Génération de l'attestation de non-redevance pour {enrollment.student.full_name} ({school_year.label})",
        module="accounting",
        establishment_id=est_id,
        target_type="ClassEnrollment",
        target_id=enrollment.id,
        commit=True,
    )
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"attestation_non_redevabilite_{enrollment.student.unique_code}.pdf",
    )


@operations_bp.route("/comptabilite/certificats-scolarite")
@permission_required("accounting.view", module="accounting")
def school_enrollment_certificates():
    """Recherche les inscriptions par année scolaire et matricule pour éditer le certificat."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)

    school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not school_years:
        flash("Aucune année scolaire n'est configurée pour cet établissement.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    requested_year_id = request.args.get("school_year_id", type=int)
    selected_year = next((year for year in school_years if year.id == requested_year_id), None)
    if selected_year is None:
        selected_year = get_selected_school_year()
        if selected_year not in school_years:
            selected_year = school_years[0]

    matricule = (request.args.get("matricule") or "").strip()
    issue_date_raw = request.args.get("issue_date", "")
    try:
        issue_date = datetime.strptime(issue_date_raw, "%Y-%m-%d").date() if issue_date_raw else date.today()
        valid_issue_date = True
    except ValueError:
        issue_date = date.today()
        valid_issue_date = False
        flash("La date d'émission du certificat est invalide.", "danger")

    signatory_name = (
        request.args.get("signatory_name")
        or selected_year.default_director_name
        or current_user.full_name
        or ""
    ).strip()
    signatory_title = (request.args.get("signatory_title") or "Directeur des études").strip()
    matching_enrollments = []
    if matricule:
        matching_enrollments = (
            ClassEnrollment.query.join(Student, Student.id == ClassEnrollment.student_id)
            .join(AcademicClass, AcademicClass.id == ClassEnrollment.class_id)
            .filter(
                Student.unique_code.ilike(matricule),
                ClassEnrollment.is_active.is_(True),
                AcademicClass.school_year_id == selected_year.id,
                db.func.coalesce(AcademicClass.establishment_id, selected_year.establishment_id) == est_id,
                or_(Student.establishment_id == est_id, Student.establishment_id.is_(None)),
            )
            .order_by(AcademicClass.display_order, AcademicClass.name, ClassEnrollment.id)
            .all()
        ) if valid_issue_date else []

    if matricule and valid_issue_date and not matching_enrollments:
        flash("Aucune inscription active ne correspond à ce matricule pour l'année scolaire sélectionnée.", "warning")

    return render_template(
        "operations/school_enrollment_certificates.html",
        school_years=school_years,
        selected_year=selected_year,
        matricule=matricule,
        issue_date=issue_date_raw or date.today().isoformat(),
        signatory_name=signatory_name,
        signatory_title=signatory_title,
        matching_enrollments=matching_enrollments,
        valid_issue_date=valid_issue_date,
    )


@operations_bp.route("/comptabilite/certificat-scolarite/<int:enrollment_id>/pdf")
@permission_required("accounting.view", module="accounting")
def school_enrollment_certificate_pdf(enrollment_id: int):
    """Émet un certificat pour l'inscription active exacte de l'année et du matricule demandés."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    academic_class = enrollment.academic_class
    school_year = academic_class.school_year
    requested_matricule = (request.args.get("matricule") or "").strip()
    if (
        not enrollment.is_active
        or (academic_class.establishment_id or school_year.establishment_id or 1) != est_id
        or request.args.get("school_year_id", type=int) != school_year.id
        or requested_matricule.casefold() != enrollment.student.unique_code.casefold()
    ):
        abort(404)

    issue_date_raw = request.args.get("issue_date", "")
    try:
        issue_date = datetime.strptime(issue_date_raw, "%Y-%m-%d").date() if issue_date_raw else date.today()
    except ValueError:
        abort(400, description="La date d'émission du certificat est invalide.")
    signatory_name = (
        request.args.get("signatory_name")
        or school_year.default_director_name
        or current_user.full_name
        or ""
    ).strip()
    signatory_title = (request.args.get("signatory_title") or "Directeur des études").strip()
    if not signatory_name or not signatory_title:
        abort(400, description="Renseignez le nom et la fonction du signataire.")

    pdf_bytes = generate_school_enrollment_certificate_pdf(
        EstablishmentSettings.get_singleton(),
        current_app.config["RUNTIME_PATHS"],
        school_year_label=school_year.label,
        student_name=enrollment.student.full_name,
        student_code=enrollment.student.unique_code,
        student_sex=enrollment.student.sex,
        birth_date=enrollment.student.birth_date,
        class_name=academic_class.name,
        issue_date=issue_date,
        signatory_name=signatory_name,
        signatory_title=signatory_title,
        printed_by=current_user.full_name,
        birth_place=enrollment.student.birth_place,
        father_name=enrollment.student.father_name,
        mother_name=enrollment.student.mother_name,
    )
    record_audit_log(
        "SCHOOL_CERTIFICATE_PDF_EXPORT",
        f"Génération du certificat de scolarité de {enrollment.student.full_name}, matricule {enrollment.student.unique_code} ({school_year.label})",
        module="accounting",
        establishment_id=est_id,
        target_type="ClassEnrollment",
        target_id=enrollment.id,
        commit=True,
    )
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"certificat_scolarite_{enrollment.student.unique_code}.pdf",
    )


@operations_bp.route("/comptabilite/exporter")
@permission_required("accounting.export", module="accounting")
def accounting_export_csv():
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)
    entries = (
        AccountingEntry.query.filter_by(establishment_id=est_id)
        .order_by(AccountingEntry.entry_date.desc(), AccountingEntry.id.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Date", "Type", "Reference", "Libelle", "Montant_FCFA", "Statut"])
    for e in entries:
        writer.writerow(
            [
                e.entry_date.isoformat(),
                e.entry_type,
                e.reference,
                e.label,
                str(e.amount),
                "VALIDE" if e.is_validated else "BROUILLON",
            ]
        )
    student_payments = StudentPayment.query.filter_by(establishment_id=est_id).all()
    for payment in student_payments:
        writer.writerow(
            [
                payment.payment_date.isoformat(),
                "PAIEMENT_ÉLÈVE",
                payment.receipt.receipt_number if payment.receipt else payment.receipt_number,
                f"{payment.enrollment.student.full_name} — {payment.fee_category_name_snapshot} / {payment.fee_name_snapshot}",
                str(payment.amount),
                "VALIDE",
            ]
        )
    record_audit_log(
        "ACCOUNTING_EXPORT",
        f"Export CSV des écritures comptables ({len(entries)} lignes)",
        module="accounting",
        establishment_id=est_id,
        commit=True,
    )
    return send_file(
        io.BytesIO(buf.getvalue().encode("utf-8-sig")),
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name="etat_comptable_yelen_notes.csv",
    )


@operations_bp.route("/comptabilite/rubriques", methods=["GET", "POST"])
@permission_required("accounting.view", module="accounting")
def finance_schedules_manage():
    """Configure les catégories et les montants dus par niveau pour l'année active."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)
    selected_year = get_selected_school_year()
    if selected_year is None or (selected_year.establishment_id or 1) != est_id:
        selected_year = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).first()
    if selected_year is None:
        flash("Créez d'abord une année scolaire pour configurer les rubriques.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    categories = ensure_default_finance_categories(est_id)
    can_create = has_permission(current_user, "accounting.create")
    can_update = has_permission(current_user, "accounting.update")
    levels = [value for (value,) in db.session.query(AcademicClass.level_label).filter(
        AcademicClass.school_year_id == selected_year.id,
        AcademicClass.establishment_id == est_id,
        AcademicClass.is_active.is_(True),
        AcademicClass.level_label.isnot(None),
    ).distinct().order_by(AcademicClass.level_label).all()]

    if request.method == "POST":
        action = request.form.get("action", "")
        if action in {"add_category", "add_schedule"} and not can_create:
            abort(403)
        if action in {"update_category", "toggle_category", "update_schedule", "toggle_schedule"} and not can_update:
            abort(403)
        if action == "set_category_total" and not (can_create or can_update):
            abort(403)
        try:
            if action == "set_category_total":
                category = FinanceCategory.query.filter_by(
                    id=request.form.get("category_id", type=int), establishment_id=est_id
                ).first()
                if category is None:
                    raise FinanceValidationError("Catégorie introuvable.")
                level = normalize_fee_level(request.form.get("academic_level"))
                if level != ALL_ACADEMIC_LEVELS and level not in levels:
                    raise FinanceValidationError("Choisissez un niveau scolaire valide.")
                try:
                    total_amount = Decimal((request.form.get("total_amount") or "0").replace(",", ".")).quantize(Decimal("0.01"))
                except (InvalidOperation, ValueError):
                    raise FinanceValidationError("Montant total invalide.") from None
                if total_amount <= 0:
                    raise FinanceValidationError("Le montant total doit être supérieur à zéro.")
                total = FeeCategoryTotal.query.filter_by(
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                    category_id=category.id,
                    academic_level=level,
                ).first()
                if total is None and not can_create:
                    abort(403)
                if total is not None and not can_update:
                    abort(403)
                allocated = allocated_amount_for_fee_total(
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                    category_id=category.id,
                    academic_level=level,
                )
                if total_amount < allocated:
                    raise FinanceValidationError(
                        f"Le total ne peut pas être inférieur aux tranches déjà configurées ({allocated:.2f} FCFA)."
                    )
                if total is None:
                    total = FeeCategoryTotal(
                        establishment_id=est_id,
                        school_year_id=selected_year.id,
                        category_id=category.id,
                        academic_level=level,
                        total_amount=total_amount,
                    )
                    db.session.add(total)
                else:
                    total.total_amount = total_amount
                db.session.commit()
                flash("Montant total de la catégorie enregistré pour ce niveau.", "success")
            elif action == "add_category":
                name = " ".join((request.form.get("name") or "").split())[:100]
                if not name:
                    raise FinanceValidationError("Le nom de la catégorie est obligatoire.")
                if FinanceCategory.query.filter_by(establishment_id=est_id, name=name).first():
                    raise FinanceValidationError("Cette catégorie existe déjà.")
                is_schooling = request.form.get("is_schooling") == "1"
                if is_schooling:
                    FinanceCategory.query.filter_by(establishment_id=est_id, is_schooling=True).update({"is_schooling": False})
                db.session.add(FinanceCategory(establishment_id=est_id, name=name, is_schooling=is_schooling))
                db.session.commit()
                flash("Catégorie de frais ajoutée.", "success")
            elif action in {"update_category", "toggle_category"}:
                category = FinanceCategory.query.filter_by(id=request.form.get("category_id", type=int), establishment_id=est_id).first()
                if category is None:
                    raise FinanceValidationError("Catégorie introuvable.")
                if action == "toggle_category":
                    category.is_active = not category.is_active
                    db.session.commit()
                    flash("Catégorie mise à jour.", "success")
                else:
                    name = " ".join((request.form.get("name") or "").split())[:100]
                    if not name:
                        raise FinanceValidationError("Le nom de la catégorie est obligatoire.")
                    duplicate = FinanceCategory.query.filter(
                        FinanceCategory.establishment_id == est_id,
                        db.func.lower(FinanceCategory.name) == name.lower(),
                        FinanceCategory.id != category.id,
                    ).first()
                    if duplicate:
                        raise FinanceValidationError("Cette catégorie existe déjà.")
                    category.name = name
                    category.is_schooling = request.form.get("is_schooling") == "1"
                    if category.is_schooling:
                        FinanceCategory.query.filter(
                            FinanceCategory.establishment_id == est_id,
                            FinanceCategory.id != category.id,
                        ).update({"is_schooling": False})
                    db.session.commit()
                    flash("Catégorie modifiée.", "success")
            elif action == "add_schedule":
                total = FeeCategoryTotal.query.filter_by(
                    id=request.form.get("fee_total_id", type=int),
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                ).first()
                if total is None or not total.category.is_active:
                    raise FinanceValidationError("Choisissez un montant total actif pour la catégorie et le niveau.")
                name = " ".join((request.form.get("schedule_name") or "").split())[:120]
                try:
                    amount = Decimal((request.form.get("amount_due") or "0").replace(",", ".")).quantize(Decimal("0.01"))
                    due_date = datetime.strptime(request.form.get("due_date"), "%Y-%m-%d").date() if request.form.get("due_date") else None
                except (InvalidOperation, ValueError):
                    raise FinanceValidationError("Montant ou date d'échéance invalide.") from None
                if not name or amount <= 0:
                    raise FinanceValidationError("Le nom et un montant positif sont obligatoires.")
                allocated = allocated_amount_for_fee_total(
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                    category_id=total.category_id,
                    academic_level=total.academic_level,
                )
                if allocated + amount > Decimal(str(total.total_amount)):
                    remaining = Decimal(str(total.total_amount)) - allocated
                    raise FinanceValidationError(
                        f"Cette tranche dépasse le total de la catégorie. Montant encore disponible : {remaining:.2f} FCFA."
                    )
                db.session.add(FeeSchedule(
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                    category_id=total.category_id,
                    name=name,
                    academic_level=None if total.academic_level == ALL_ACADEMIC_LEVELS else total.academic_level,
                    amount_due=amount,
                    due_date=due_date,
                ))
                db.session.commit()
                flash("Tranche de frais ajoutée pour l'année scolaire.", "success")
            elif action in {"update_schedule", "toggle_schedule"}:
                schedule = FeeSchedule.query.filter_by(
                    id=request.form.get("schedule_id", type=int),
                    establishment_id=est_id,
                    school_year_id=selected_year.id,
                ).first()
                if schedule is None:
                    raise FinanceValidationError("Rubrique introuvable.")
                if action == "toggle_schedule":
                    schedule.is_active = not schedule.is_active
                    db.session.commit()
                    flash("Rubrique activée/désactivée.", "success")
                else:
                    name = " ".join((request.form.get("schedule_name") or "").split())[:120]
                    level_key = normalize_fee_level(request.form.get("academic_level"))
                    if level_key != ALL_ACADEMIC_LEVELS and level_key not in levels:
                        raise FinanceValidationError("Choisissez un niveau scolaire valide.")
                    level = None if level_key == ALL_ACADEMIC_LEVELS else level_key
                    try:
                        amount = Decimal((request.form.get("amount_due") or "0").replace(",", ".")).quantize(Decimal("0.01"))
                        due_date = datetime.strptime(request.form.get("due_date"), "%Y-%m-%d").date() if request.form.get("due_date") else None
                    except (InvalidOperation, ValueError):
                        raise FinanceValidationError("Montant ou date d'échéance invalide.") from None
                    if not name or amount <= 0:
                        raise FinanceValidationError("Le nom et un montant positif sont obligatoires.")
                    has_recorded_payments = StudentPayment.query.filter_by(fee_schedule_id=schedule.id).first() is not None
                    if has_recorded_payments and level_key != normalize_fee_level(schedule.academic_level):
                        raise FinanceValidationError("Le niveau d'une tranche déjà payée ne peut pas être modifié afin de préserver l'affectation des élèves.")
                    paid_per_enrollment = (
                        db.session.query(db.func.sum(StudentPayment.amount).label("paid_amount"))
                        .filter_by(fee_schedule_id=schedule.id)
                        .group_by(StudentPayment.enrollment_id)
                        .subquery()
                    )
                    max_paid_for_one_student = Decimal(str(
                        db.session.query(db.func.coalesce(db.func.max(paid_per_enrollment.c.paid_amount), 0)).scalar() or 0
                    ))
                    if amount < max_paid_for_one_student:
                        raise FinanceValidationError(
                            f"Le montant de la tranche ne peut pas être inférieur au versement déjà encaissé pour un élève ({max_paid_for_one_student:.2f} FCFA)."
                        )
                    total = FeeCategoryTotal.query.filter_by(
                        establishment_id=est_id,
                        school_year_id=selected_year.id,
                        category_id=schedule.category_id,
                        academic_level=level_key,
                    ).first()
                    if total is None:
                        raise FinanceValidationError("Définissez d'abord le montant total de cette catégorie pour le niveau choisi.")
                    allocated = allocated_amount_for_fee_total(
                        establishment_id=est_id,
                        school_year_id=selected_year.id,
                        category_id=schedule.category_id,
                        academic_level=level_key,
                        exclude_schedule_id=schedule.id,
                    )
                    if allocated + amount > Decimal(str(total.total_amount)):
                        raise FinanceValidationError(
                            f"La modification dépasserait le total de la catégorie ({Decimal(str(total.total_amount)):.2f} FCFA)."
                        )
                    schedule.name, schedule.academic_level, schedule.amount_due, schedule.due_date = name, level, amount, due_date
                    db.session.commit()
                    flash("Rubrique modifiée.", "success")
            else:
                raise FinanceValidationError("Action financière inconnue.")
        except (FinanceValidationError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, FinanceValidationError) else "Cette valeur existe déjà.", "danger")
        return redirect(url_for("operations.finance_schedules_manage"))

    categories = FinanceCategory.query.filter_by(establishment_id=est_id).order_by(FinanceCategory.name).all()
    schedules = FeeSchedule.query.filter_by(establishment_id=est_id, school_year_id=selected_year.id).order_by(
        FeeSchedule.academic_level.isnot(None), FeeSchedule.academic_level, FeeSchedule.category_id, FeeSchedule.name
    ).all()
    schedule_groups = []
    for schedule in schedules:
        level_label = schedule.academic_level or "Tous les niveaux"
        if not schedule_groups or schedule_groups[-1][0] != level_label:
            schedule_groups.append((level_label, []))
        schedule_groups[-1][1].append(schedule)
    paid_by_schedule: dict[int, Decimal] = {}
    if schedules:
        paid_rows = (
            db.session.query(
                StudentPayment.fee_schedule_id,
                StudentPayment.enrollment_id,
                db.func.sum(StudentPayment.amount),
            )
            .filter(StudentPayment.fee_schedule_id.in_([schedule.id for schedule in schedules]))
            .group_by(StudentPayment.fee_schedule_id, StudentPayment.enrollment_id)
            .all()
        )
        for schedule_id, _enrollment_id, paid_amount in paid_rows:
            paid_by_schedule[schedule_id] = max(
                paid_by_schedule.get(schedule_id, Decimal("0.00")), Decimal(str(paid_amount or 0))
            )
    fee_category_totals = FeeCategoryTotal.query.filter_by(
        establishment_id=est_id, school_year_id=selected_year.id
    ).order_by(FeeCategoryTotal.category_id, FeeCategoryTotal.academic_level).all()
    total_rows = [
        (
            total,
            allocated_amount_for_fee_total(
                establishment_id=est_id,
                school_year_id=selected_year.id,
                category_id=total.category_id,
                academic_level=total.academic_level,
            ),
        )
        for total in fee_category_totals
    ]
    return render_template(
        "operations/finance_schedules.html",
        selected_year=selected_year,
        categories=categories,
        schedules=schedules,
        schedule_groups=schedule_groups,
        levels=levels,
        paid_by_schedule=paid_by_schedule,
        fee_category_totals=fee_category_totals,
        total_rows=total_rows,
        can_create=can_create,
        can_update=can_update,
    )


@operations_bp.route("/comptabilite/paiement", methods=["GET", "POST"])
@permission_required("accounting.view", module="accounting")
def student_payment_record():
    """Enregistre un versement par élève, recalcule le solde et mène au reçu imprimable."""
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, est_id):
        abort(403)
    if not has_permission(current_user, "accounting.create"):
        abort(403)
    available_school_years = SchoolYear.query.filter_by(establishment_id=est_id).order_by(SchoolYear.id.desc()).all()
    if not available_school_years:
        flash("Aucune année scolaire n'est configurée.", "warning")
        return redirect(url_for("operations.accounting_manage"))
    default_year = get_selected_school_year()
    if default_year is None or default_year.id not in {year.id for year in available_school_years}:
        default_year = available_school_years[0]
    requested_year_id = request.args.get("school_year_id", type=int) or request.form.get("school_year_id", type=int)
    selected_year = next((year for year in available_school_years if year.id == requested_year_id), default_year)
    historical_credit_mode = bool(
        selected_year.is_closed or (selected_year.end_date and selected_year.end_date < date.today())
    )

    enrollments_query = ClassEnrollment.query.join(AcademicClass).filter(
        AcademicClass.school_year_id == selected_year.id,
        AcademicClass.establishment_id == est_id,
    )
    if not historical_credit_mode:
        enrollments_query = enrollments_query.filter(ClassEnrollment.is_active.is_(True))
    enrollments = enrollments_query.order_by(AcademicClass.name, ClassEnrollment.roll_number).all()
    enrollment_id = request.args.get("enrollment_id", type=int) or request.form.get("enrollment_id", type=int)
    selected_enrollment = next((item for item in enrollments if item.id == enrollment_id), None)
    schedules = applicable_fee_schedules(
        selected_enrollment, include_inactive=historical_credit_mode
    ) if selected_enrollment else []
    if historical_credit_mode and selected_enrollment:
        schedules = [
            schedule for schedule in schedules
            if remaining_for_schedule(selected_enrollment.id, schedule) > 0
        ]
    schedule_id = request.args.get("schedule_id", type=int) or request.form.get("fee_schedule_id", type=int)
    selected_schedule = next((item for item in schedules if item.id == schedule_id), None)

    if request.method == "POST":
        if selected_enrollment is None:
            abort(400)
        try:
            payment_date = datetime.strptime(request.form.get("payment_date") or "", "%Y-%m-%d").date()
            due_date = datetime.strptime(request.form.get("due_date") or "", "%Y-%m-%d").date() if request.form.get("due_date") else None
            payment_method = request.form.get("payment_method", "Espèces")
            requested_ids = request.form.getlist("fee_schedule_ids", type=int)
            legacy_single_line = not requested_ids
            if legacy_single_line and request.form.get("fee_schedule_id", type=int):
                requested_ids = [request.form.get("fee_schedule_id", type=int)]
            if not requested_ids or len(requested_ids) != len(set(requested_ids)):
                raise FinanceValidationError("Sélectionnez au moins une rubrique et évitez les doublons.")
            schedule_by_id = {schedule.id: schedule for schedule in schedules}
            if any(item_id not in schedule_by_id for item_id in requested_ids):
                raise FinanceValidationError("Une rubrique choisie n'est pas applicable à cet élève.")

            receipt = None
            created_payments = []
            for item_id in requested_ids:
                amount_field = "amount" if legacy_single_line else f"payment_amount_{item_id}"
                raw_amount = (request.form.get(amount_field) or "").strip()
                if not raw_amount:
                    continue
                amount = Decimal(raw_amount.replace(",", "."))
                if amount <= 0:
                    continue
                payment = record_student_payment(
                    enrollment=selected_enrollment,
                    schedule=schedule_by_id[item_id],
                    amount=amount,
                    payment_date=payment_date,
                    due_date=due_date,
                    notes=request.form.get("notes"),
                    payment_method=payment_method,
                    receipt=receipt,
                    recorded_by_id=current_user.id,
                )
                receipt = payment.receipt
                created_payments.append(payment)
            if not created_payments:
                raise FinanceValidationError("Saisissez un montant positif pour au moins une ligne du reçu.")

            receipt_amount = sum((Decimal(str(payment.amount)) for payment in created_payments), Decimal("0.00"))
            record_audit_log(
                "STUDENT_PAYMENT_RECEIPT_CREATE",
                f"Reçu {receipt.receipt_number} de {receipt_amount:.2f} FCFA pour {selected_enrollment.student.full_name} ({len(created_payments)} ligne(s))",
                module="accounting",
                establishment_id=est_id,
                target_type="StudentPaymentReceipt",
                target_id=receipt.id,
                commit=True,
            )
            return redirect(url_for("operations.student_payment_receipt", payment_id=created_payments[0].id))
        except (FinanceValidationError, InvalidOperation, ValueError) as exc:
            db.session.rollback()
            flash(str(exc) or "Données de paiement invalides.", "danger")
            return redirect(url_for(
                "operations.student_payment_record",
                school_year_id=selected_year.id,
                enrollment_id=enrollment_id,
                schedule_id=schedule_id,
            ))

    balances = [
        {
            "schedule": item,
            "paid": total_paid_for_schedule(selected_enrollment.id, item.id),
            "remaining": remaining_for_schedule(selected_enrollment.id, item),
        }
        for item in schedules
    ] if selected_enrollment else []
    paid = total_paid_for_schedule(selected_enrollment.id, selected_schedule.id) if selected_enrollment and selected_schedule else Decimal("0.00")
    remaining = remaining_for_schedule(selected_enrollment.id, selected_schedule) if selected_enrollment and selected_schedule else None
    return render_template(
        "operations/student_payment.html",
        selected_year=selected_year,
        available_school_years=available_school_years,
        historical_credit_mode=historical_credit_mode,
        enrollments=enrollments,
        selected_enrollment=selected_enrollment,
        schedules=schedules,
        selected_schedule=selected_schedule,
        balances=balances,
        paid=paid,
        remaining=remaining,
        today_iso=date.today().isoformat(),
    )


@operations_bp.route("/comptabilite/recu/<int:payment_id>")
@permission_required("accounting.view", module="accounting")
def student_payment_receipt(payment_id: int):
    _require_network_finance_license()
    est_id = get_current_establishment_id(current_user)
    payment = db.get_or_404(StudentPayment, payment_id)
    if payment.establishment_id != est_id or not user_can_access_establishment(current_user, est_id):
        abort(403)
    enrollment = payment.enrollment
    receipt = payment.receipt
    receipt_lines = list(receipt.payments) if receipt else [payment]
    receipt_lines.sort(key=lambda line: (line.fee_category_name_snapshot.lower(), line.fee_name_snapshot.lower(), line.id))
    line_rows = []
    seen_schedule_ids = set()
    receipt_total_due = Decimal("0.00")
    receipt_total_paid = Decimal("0.00")
    receipt_total_remaining = Decimal("0.00")
    paid_by_schedule_at_receipt = {}
    if receipt and receipt_lines:
        paid_rows = (
            db.session.query(StudentPayment.fee_schedule_id, db.func.sum(StudentPayment.amount))
            .join(StudentPaymentReceipt, StudentPaymentReceipt.id == StudentPayment.receipt_id)
            .filter(
                StudentPayment.enrollment_id == enrollment.id,
                StudentPayment.fee_schedule_id.in_({line.fee_schedule_id for line in receipt_lines}),
                StudentPaymentReceipt.id <= receipt.id,
            )
            .group_by(StudentPayment.fee_schedule_id)
            .all()
        )
        paid_by_schedule_at_receipt = {
            schedule_id: Decimal(str(paid_amount or 0)) for schedule_id, paid_amount in paid_rows
        }
    for line in receipt_lines:
        line_due = Decimal(str(line.amount_due_snapshot))
        line_paid = (
            paid_by_schedule_at_receipt.get(line.fee_schedule_id, Decimal("0.00"))
            if receipt
            else total_paid_for_schedule(enrollment.id, line.fee_schedule_id)
        )
        line_remaining = max(Decimal("0.00"), line_due - line_paid)
        line_rows.append({
            "payment": line,
            "due": line_due,
            "paid": line_paid,
            "remaining": line_remaining,
            "status": "Soldé" if line_remaining <= 0 else "En cours" if line_paid > 0 else "Non payé",
        })
        if line.fee_schedule_id not in seen_schedule_ids:
            receipt_total_due += line_due
            receipt_total_paid += line_paid
            receipt_total_remaining += line_remaining
            seen_schedule_ids.add(line.fee_schedule_id)
    receipt_amount = sum((Decimal(str(line.amount)) for line in receipt_lines), Decimal("0.00"))
    assigned_statuses = [link.status.label for link in enrollment.student_status_links]
    qr = qrcode.make(enrollment.student.unique_code)
    qr_buffer = io.BytesIO()
    qr.save(qr_buffer, format="PNG")
    qr_data_uri = "data:image/png;base64," + base64.b64encode(qr_buffer.getvalue()).decode("ascii")
    return render_template(
        "operations/student_payment_receipt.html",
        payment=payment,
        receipt=receipt,
        line_rows=line_rows,
        receipt_total_due=receipt_total_due,
        receipt_total_paid=receipt_total_paid,
        receipt_total_remaining=receipt_total_remaining,
        receipt_amount=receipt_amount,
        receipt_number=receipt.receipt_number if receipt and receipt.receipt_number else payment.receipt_number,
        receipt_date=receipt.payment_date if receipt else payment.payment_date,
        receipt_method=receipt.payment_method if receipt else payment.payment_method,
        assigned_statuses=", ".join(assigned_statuses) if assigned_statuses else "Non Affecté",
        cashier_name=(receipt.recorded_by.full_name if receipt and receipt.recorded_by else payment.recorded_by.full_name if payment.recorded_by else "Agent comptable"),
        qr_data_uri=qr_data_uri,
        auto_print=request.args.get("print") == "1",
        settings=EstablishmentSettings.get_singleton(),
    )
