"""Routed operations for parent."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import (
    _load_smsgate_endpoint,
    check_smsgate_health_for_route as check_smsgate_health,
    send_smsgate_sms_for_route as send_smsgate_sms,
)
from yelen_notes.services.family_followup_service import build_family_followup, build_neutral_followup_sms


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
            settings,
            paths,
            p_res,
            enrollment_ids=[enrollment.id],
            printed_by=(current_user.full_name or current_user.username),
        )
        fname = f"bulletin_{enrollment.student.last_name}_{period.short_code}.pdf"
    else:
        ann_res = compute_annual_class_results(ac)
        pdf_bytes = generate_annual_bulletins_pdf(
            settings,
            paths,
            ann_res,
            enrollment_ids=[enrollment.id],
            printed_by=(current_user.full_name or current_user.username),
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


@operations_bp.route("/espace-parent/suivi/<int:enrollment_id>")
@permission_required("bulletins.print", module="bulletins")
def parent_child_followup(enrollment_id: int):
    """Fiche familiale imprimable, limitée à l'enfant rattaché au compte parent."""
    if not is_feature_enabled("parent_portal.bulletins"):
        abort(403)
    enrollment = db.get_or_404(ClassEnrollment, enrollment_id)
    if not user_can_view_enrollment(current_user, enrollment):
        record_audit_log(
            "ACCESS_DENIED",
            f"Accès refusé à la fiche familiale de l'élève #{enrollment_id} pour '{current_user.username}'",
            module="bulletins",
            status="DENIED",
            commit=True,
        )
        abort(403)
    if is_financially_blocked(enrollment.id):
        abort(403)

    academic_class = enrollment.academic_class
    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=academic_class.school_year_id)
        .order_by(EvaluationPeriod.display_order)
        .all()
    )
    period_id = request.args.get("period_id", type=int)
    if period_id is None and periods:
        period_id = periods[-1].id
    period_index = next((index for index, item in enumerate(periods) if item.id == period_id), None)
    if period_index is None:
        abort(404)

    period = periods[period_index]
    current_results = compute_period_class_results(academic_class, period)
    current_row = current_results.all_rows_by_enrollment.get(enrollment.id)
    previous_period = periods[period_index - 1] if period_index > 0 else None
    previous_row = None
    if previous_period is not None:
        previous_results = compute_period_class_results(academic_class, previous_period)
        previous_row = previous_results.all_rows_by_enrollment.get(enrollment.id)

    followup = build_family_followup(current_row, previous_row)
    parent_link = ParentStudentLink.query.filter_by(
        user_id=current_user.id,
        student_id=enrollment.student_id,
    ).first()
    sms_preference = (
        FamilySmsPreference.query.filter_by(parent_student_link_id=parent_link.id).first()
        if parent_link is not None
        else None
    )
    gateway_configured = FamilySmsGatewayConfig.query.filter_by(
        establishment_id=academic_class.establishment_id
    ).first() is not None
    sms_preview = None
    if (
        gateway_configured
        and sms_preference is not None
        and sms_preference.allow_results
        and is_feature_enabled("family_communication.preferences")
    ):
        sms_preview = build_neutral_followup_sms(enrollment.student.first_names)

    record_audit_log(
        "FAMILY_FOLLOWUP_VIEW",
        f"Fiche familiale consultée pour l'élève #{enrollment.student_id}",
        module="bulletins",
        target_type="ClassEnrollment",
        target_id=enrollment.id,
        commit=True,
    )
    return render_template(
        "operations/parent_followup.html",
        enrollment=enrollment,
        academic_class=academic_class,
        period=period,
        previous_period=previous_period,
        followup=followup,
        sms_preview=sms_preview,
        school_settings=EstablishmentSettings.get_singleton(),
    )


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
