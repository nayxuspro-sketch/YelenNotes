"""Financial routes for certificates."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import require_network_finance_license_for_route as _require_network_finance_license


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
        printed_by=(current_user.full_name or current_user.username),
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
