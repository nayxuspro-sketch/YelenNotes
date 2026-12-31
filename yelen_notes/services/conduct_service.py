"""Calculs métier des notes de conduite approuvées."""

from __future__ import annotations

from decimal import Decimal
import unicodedata

from yelen_notes.extensions import db
from yelen_notes.models import (
    ConductCategory,
    ConductPeriodPolicy,
    ConductPeriodValidator,
    StudentConductEvent,
    utcnow_naive,
)


def is_supported_conduct_class(academic_class) -> bool:
    """Les notes de conduite sont offertes au post-primaire et au secondaire uniquement."""
    raw_cycle = getattr(academic_class, "cycle_name", None) or (
        academic_class.educational_cycle.name if getattr(academic_class, "educational_cycle", None) else ""
    )
    normalized = " ".join(
        unicodedata.normalize("NFKD", raw_cycle).encode("ascii", "ignore").decode("ascii").casefold().replace("-", " ").split()
    )
    return "secondaire" in normalized or "secondary" in normalized or "post primaire" in normalized or "post primary" in normalized


def ensure_period_policy(period, establishment_id: int) -> ConductPeriodPolicy:
    policy = ConductPeriodPolicy.query.filter_by(period_id=period.id).first()
    if policy is None:
        policy = ConductPeriodPolicy(
            period_id=period.id,
            establishment_id=establishment_id,
            initial_score=Decimal("20"),
            minimum_score=Decimal("0"),
            maximum_score=Decimal("20"),
        )
        db.session.add(policy)
        db.session.flush()
    return policy


def conduct_score(enrollment_id: int, period_id: int) -> dict[str, Decimal]:
    policy = ConductPeriodPolicy.query.filter_by(period_id=period_id).first()
    if policy is None:
        return {"initial": Decimal("20"), "penalties": Decimal("0"), "bonuses": Decimal("0"), "score": Decimal("20")}

    approved = (
        db.session.query(StudentConductEvent, ConductCategory)
        .join(ConductCategory, StudentConductEvent.category_id == ConductCategory.id)
        .filter(
            StudentConductEvent.enrollment_id == enrollment_id,
            StudentConductEvent.period_id == period_id,
            StudentConductEvent.status == "APPROVED",
        )
        .all()
    )
    penalties = sum(
        (Decimal(str(event.points_snapshot)) for event, category in approved if event.kind_snapshot == "PENALTY"),
        Decimal("0"),
    )
    bonuses = sum(
        (Decimal(str(event.points_snapshot)) for event, category in approved if event.kind_snapshot == "BONUS"),
        Decimal("0"),
    )
    raw = Decimal(str(policy.initial_score)) - penalties + bonuses
    score = max(Decimal(str(policy.minimum_score)), min(Decimal(str(policy.maximum_score)), raw))
    return {
        "initial": Decimal(str(policy.initial_score)),
        "penalties": penalties,
        "bonuses": bonuses,
        "score": score,
    }


def configure_period_policy(period, establishment_id: int, initial, minimum, maximum, validator_ids: list[int]):
    policy = ensure_period_policy(period, establishment_id)
    policy.initial_score = initial
    policy.minimum_score = minimum
    policy.maximum_score = maximum
    ConductPeriodValidator.query.filter_by(policy_id=policy.id).delete(synchronize_session=False)
    for user_id in sorted(set(validator_ids)):
        db.session.add(ConductPeriodValidator(policy_id=policy.id, user_id=user_id))
    policy.updated_at = utcnow_naive()
    return policy
