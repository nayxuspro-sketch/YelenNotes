"""Financial routes for payment reports."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import require_network_finance_license_for_route as _require_network_finance_license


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
