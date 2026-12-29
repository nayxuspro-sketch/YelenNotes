"""Routed operations for finance payments."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import (
    require_network_finance_license_for_route as _require_network_finance_license,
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
    schedule_group_totals = {
        level_label: sum(
            (Decimal(str(schedule.amount_due)) for schedule in level_schedules if schedule.is_active),
            Decimal("0.00"),
        )
        for level_label, level_schedules in schedule_groups
    }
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
        schedule_group_totals=schedule_group_totals,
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
    schedules = applicable_fee_schedules(enrollment, include_inactive=True)
    line_rows = []
    receipt_total_due = Decimal("0.00")
    receipt_total_paid = Decimal("0.00")
    receipt_total_remaining = Decimal("0.00")
    paid_by_schedule_at_receipt = {}
    due_snapshot_by_schedule_at_receipt = {}
    if receipt and schedules:
        schedule_ids = {schedule.id for schedule in schedules}
        paid_rows = (
            db.session.query(StudentPayment.fee_schedule_id, db.func.sum(StudentPayment.amount))
            .join(StudentPaymentReceipt, StudentPaymentReceipt.id == StudentPayment.receipt_id)
            .filter(
                StudentPayment.enrollment_id == enrollment.id,
                StudentPayment.fee_schedule_id.in_(schedule_ids),
                StudentPaymentReceipt.id <= receipt.id,
            )
            .group_by(StudentPayment.fee_schedule_id)
            .all()
        )
        paid_by_schedule_at_receipt = {
            schedule_id: Decimal(str(paid_amount or 0)) for schedule_id, paid_amount in paid_rows
        }
        snapshot_rows = (
            StudentPayment.query.join(StudentPaymentReceipt, StudentPaymentReceipt.id == StudentPayment.receipt_id)
            .filter(
                StudentPayment.enrollment_id == enrollment.id,
                StudentPayment.fee_schedule_id.in_(schedule_ids),
                StudentPaymentReceipt.id <= receipt.id,
            )
            .order_by(StudentPayment.id)
            .all()
        )
        for paid_line in snapshot_rows:
            due_snapshot_by_schedule_at_receipt[paid_line.fee_schedule_id] = Decimal(
                str(paid_line.amount_due_snapshot)
            )
    for schedule in schedules:
        line_due = due_snapshot_by_schedule_at_receipt.get(
            schedule.id, Decimal(str(schedule.amount_due))
        )
        line_paid = (
            paid_by_schedule_at_receipt.get(schedule.id, Decimal("0.00"))
            if receipt
            else total_paid_for_schedule(enrollment.id, schedule.id)
        )
        line_remaining = max(Decimal("0.00"), line_due - line_paid)
        line_rows.append({
            "schedule": schedule,
            "category_name": schedule.category.name,
            "due": line_due,
            "paid": line_paid,
            "remaining": line_remaining,
            "status": "Soldé" if line_remaining <= 0 else "En cours" if line_paid > 0 else "Non payé",
        })
        receipt_total_due += line_due
        receipt_total_paid += line_paid
        receipt_total_remaining += line_remaining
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
        printed_by=(current_user.full_name or current_user.username),
        qr_data_uri=qr_data_uri,
        auto_print=request.args.get("print") == "1",
        settings=EstablishmentSettings.get_singleton(),
    )
