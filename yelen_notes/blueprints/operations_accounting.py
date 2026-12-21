"""Routed operations for accounting."""

from __future__ import annotations
from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import (
    require_network_finance_license_for_route as _require_network_finance_license,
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
