"""Services de rubriques, paiements élèves, reçus et contrôle d'accès financier."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_

from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    EnrollmentStudentStatus,
    FeeCategoryTotal,
    FeeSchedule,
    FinanceCategory,
    StudentPayment,
    StudentPaymentReceipt,
    StudentStatus,
)

DEFAULT_FINANCE_CATEGORIES = (("Scolarité", True), ("Cotisation APE", False), ("Frais annexes", False))
PAYMENT_METHODS = ("Espèces", "Mobile Money", "Virement bancaire", "Chèque", "Autre")


class FinanceValidationError(ValueError):
    """Erreur de validation pour une rubrique ou un paiement."""


ALL_ACADEMIC_LEVELS = "*"


def normalize_fee_level(value: str | None) -> str:
    """Normalise le niveau; « * » représente une catégorie applicable à tous les niveaux."""
    clean = (value or "").strip()
    return clean or ALL_ACADEMIC_LEVELS


def allocated_amount_for_fee_total(
    *,
    establishment_id: int,
    school_year_id: int,
    category_id: int,
    academic_level: str,
    exclude_schedule_id: int | None = None,
) -> Decimal:
    """Somme des montants des tranches déjà définies pour le périmètre catégorie/niveau."""
    query = db.session.query(func.coalesce(func.sum(FeeSchedule.amount_due), 0)).filter(
        FeeSchedule.establishment_id == establishment_id,
        FeeSchedule.school_year_id == school_year_id,
        FeeSchedule.category_id == category_id,
    )
    if academic_level == ALL_ACADEMIC_LEVELS:
        query = query.filter(FeeSchedule.academic_level.is_(None))
    else:
        query = query.filter(FeeSchedule.academic_level == academic_level)
    if exclude_schedule_id is not None:
        query = query.filter(FeeSchedule.id != exclude_schedule_id)
    value = query.scalar()
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def ensure_default_finance_categories(establishment_id: int) -> list[FinanceCategory]:
    """Initialise le catalogue minimal lors du premier accès au module financier."""
    categories = FinanceCategory.query.filter_by(establishment_id=establishment_id).order_by(FinanceCategory.id).all()
    if not categories:
        db.session.add_all(
            FinanceCategory(establishment_id=establishment_id, name=name, is_schooling=is_schooling)
            for name, is_schooling in DEFAULT_FINANCE_CATEGORIES
        )
        db.session.commit()
        categories = FinanceCategory.query.filter_by(establishment_id=establishment_id).order_by(FinanceCategory.id).all()
    return categories


def total_paid_for_schedule(enrollment_id: int, fee_schedule_id: int) -> Decimal:
    value = (
        db.session.query(func.coalesce(func.sum(StudentPayment.amount), 0))
        .filter_by(enrollment_id=enrollment_id, fee_schedule_id=fee_schedule_id)
        .scalar()
    )
    return Decimal(str(value or 0))


def remaining_for_schedule(enrollment_id: int, schedule: FeeSchedule) -> Decimal:
    return max(Decimal("0.00"), Decimal(str(schedule.amount_due)) - total_paid_for_schedule(enrollment_id, schedule.id))


def schooling_balance_for_enrollment(enrollment: ClassEnrollment) -> dict[str, Decimal | int] | None:
    """Solde des seuls frais dont la catégorie est explicitement marquée « scolarité ».

    Un résultat None signifie qu'aucune rubrique de scolarité n'est configurée pour
    le niveau et l'année; cette absence de configuration ne vaut pas preuve de non-redevance.
    """
    establishment_id = (
        enrollment.academic_class.establishment_id
        or enrollment.academic_class.school_year.establishment_id
        or 1
    )
    level = (enrollment.academic_class.level_label or "").strip()
    schedules = (
        FeeSchedule.query.join(FinanceCategory, FinanceCategory.id == FeeSchedule.category_id)
        .filter(
            FeeSchedule.establishment_id == establishment_id,
            FeeSchedule.school_year_id == enrollment.academic_class.school_year_id,
            FinanceCategory.establishment_id == establishment_id,
            FinanceCategory.is_schooling.is_(True),
            or_(
                FeeSchedule.academic_level.is_(None),
                FeeSchedule.academic_level == "",
                FeeSchedule.academic_level == level,
            ),
        )
        .order_by(FeeSchedule.id)
        .all()
    )
    if not schedules:
        return None

    due_total = Decimal("0.00")
    paid_total = Decimal("0.00")
    remaining_total = Decimal("0.00")
    for schedule in schedules:
        due = Decimal(str(schedule.amount_due))
        paid = total_paid_for_schedule(enrollment.id, schedule.id)
        due_total += due
        paid_total += paid
        remaining_total += max(Decimal("0.00"), due - paid)
    return {
        "due": due_total,
        "paid": paid_total,
        "remaining": remaining_total,
        "schedule_count": len(schedules),
    }


def applicable_fee_schedules(enrollment: ClassEnrollment, *, include_inactive: bool = False) -> list[FeeSchedule]:
    """Renvoie les rubriques de l'année et du niveau d'inscription.

    Les rubriques désactivées ne sont incluses qu'au règlement d'un solde historique.
    """
    level = (enrollment.academic_class.level_label or "").strip()
    query = FeeSchedule.query.join(FinanceCategory).filter(
        FeeSchedule.establishment_id == (enrollment.academic_class.establishment_id or enrollment.academic_class.school_year.establishment_id or 1),
        FeeSchedule.school_year_id == enrollment.academic_class.school_year_id,
        or_(FeeSchedule.academic_level.is_(None), FeeSchedule.academic_level == level),
    )
    if not include_inactive:
        query = query.filter(FeeSchedule.is_active.is_(True), FinanceCategory.is_active.is_(True))
    return query.order_by(FinanceCategory.name, FeeSchedule.name, FeeSchedule.id).all()


def record_student_payment(
    *,
    enrollment: ClassEnrollment,
    schedule: FeeSchedule,
    amount: Decimal,
    payment_date: date,
    due_date: date | None,
    notes: str | None = None,
    payment_method: str = "Espèces",
    receipt: StudentPaymentReceipt | None = None,
    recorded_by_id: int | None = None,
) -> StudentPayment:
    """Valide un versement partiel ou complet et crée son reçu numéroté."""
    establishment_id = enrollment.academic_class.establishment_id or enrollment.academic_class.school_year.establishment_id or 1
    if schedule.establishment_id != establishment_id or schedule.school_year_id != enrollment.academic_class.school_year_id:
        raise FinanceValidationError("Cette rubrique n'appartient pas à l'année et à l'établissement de l'élève.")
    level = (enrollment.academic_class.level_label or "").strip()
    if schedule.academic_level and schedule.academic_level != level:
        raise FinanceValidationError("Cette rubrique ne s'applique pas au niveau de l'élève.")
    try:
        paid_amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise FinanceValidationError("Montant versé invalide.") from None
    remaining = remaining_for_schedule(enrollment.id, schedule)
    if paid_amount <= 0:
        raise FinanceValidationError("Le montant versé doit être supérieur à zéro.")
    if paid_amount > remaining:
        raise FinanceValidationError(f"Le montant dépasse le solde dû ({remaining:.2f} FCFA).")
    if paid_amount < remaining and due_date is None:
        raise FinanceValidationError("Une date d'échéance est obligatoire lorsqu'un paiement est partiel.")
    if payment_date is None:
        raise FinanceValidationError("La date du paiement est obligatoire.")
    school_year = enrollment.academic_class.school_year
    if school_year.start_date and payment_date < school_year.start_date:
        raise FinanceValidationError(
            f"La date du paiement précède le début de l'année scolaire de la rubrique ({school_year.label})."
        )
    is_prior_year_credit_payment = bool(
        school_year.end_date and payment_date > school_year.end_date and remaining > 0
    )
    if school_year.end_date and payment_date > school_year.end_date and not is_prior_year_credit_payment:
        raise FinanceValidationError("Aucun solde antérieur à régler pour cette rubrique.")
    if (not schedule.is_active or not schedule.category.is_active) and not is_prior_year_credit_payment:
        raise FinanceValidationError("Cette rubrique est désactivée.")
    clean_method = (payment_method or "").strip()
    if clean_method not in PAYMENT_METHODS:
        raise FinanceValidationError("Choisissez un mode de paiement valide.")

    if receipt is None:
        receipt = StudentPaymentReceipt(
            establishment_id=establishment_id,
            enrollment_id=enrollment.id,
            payment_date=payment_date,
            payment_method=clean_method,
            recorded_by_id=recorded_by_id,
        )
        db.session.add(receipt)
        db.session.flush()
    elif (
        receipt.establishment_id != establishment_id
        or receipt.enrollment_id != enrollment.id
        or receipt.payment_date != payment_date
        or receipt.payment_method != clean_method
    ):
        raise FinanceValidationError("Toutes les lignes d'un reçu doivent concerner le même élève, la même date et le même mode de paiement.")

    payment = StudentPayment(
        establishment_id=establishment_id,
        enrollment_id=enrollment.id,
        receipt=receipt,
        fee_schedule_id=schedule.id,
        amount=paid_amount,
        payment_method=clean_method,
        payment_date=payment_date,
        receipt_number="EN ATTENTE",
        fee_category_name_snapshot=schedule.category.name,
        fee_name_snapshot=schedule.name,
        amount_due_snapshot=schedule.amount_due,
        due_date=due_date if paid_amount < remaining else None,
        notes=(notes or "").strip()[:255] or None,
        recorded_by_id=recorded_by_id,
    )
    db.session.add(payment)
    db.session.flush()
    payment.receipt_number = f"REC-{payment.payment_date:%Y}-{payment.id:07d}"
    if receipt.receipt_number is None:
        receipt.receipt_number = payment.receipt_number
    db.session.flush()
    return payment


def financially_blocked_enrollment_ids(enrollment_ids: list[int] | set[int]) -> set[int]:
    """Élèves sous statut obligatoire sans aucun paiement de scolarité dans l'année de l'inscription."""
    ids = {int(value) for value in enrollment_ids}
    if not ids:
        return set()
    mandatory_ids = {
        row[0]
        for row in (
            db.session.query(EnrollmentStudentStatus.enrollment_id)
            .join(StudentStatus, StudentStatus.id == EnrollmentStudentStatus.status_id)
            .filter(
                EnrollmentStudentStatus.enrollment_id.in_(ids),
                StudentStatus.is_schooling_mandatory.is_(True),
            )
            .distinct()
            .all()
        )
    }
    if not mandatory_ids:
        return set()
    paid_rows = (
        db.session.query(StudentPayment.enrollment_id, func.sum(StudentPayment.amount))
        .join(FeeSchedule, FeeSchedule.id == StudentPayment.fee_schedule_id)
        .join(FinanceCategory, FinanceCategory.id == FeeSchedule.category_id)
        .join(ClassEnrollment, ClassEnrollment.id == StudentPayment.enrollment_id)
        .join(AcademicClass, AcademicClass.id == ClassEnrollment.class_id)
        .filter(
            StudentPayment.enrollment_id.in_(mandatory_ids),
            FinanceCategory.is_schooling.is_(True),
            FeeSchedule.school_year_id == AcademicClass.school_year_id,
        )
        .group_by(StudentPayment.enrollment_id)
        .all()
    )
    paid_by_id = {enrollment_id: Decimal(str(total or 0)) for enrollment_id, total in paid_rows}
    return {enrollment_id for enrollment_id in mandatory_ids if paid_by_id.get(enrollment_id, Decimal("0")) == 0}


def is_financially_blocked(enrollment_id: int) -> bool:
    return enrollment_id in financially_blocked_enrollment_ids([enrollment_id])
