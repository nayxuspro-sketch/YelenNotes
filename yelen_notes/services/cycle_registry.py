"""Normalised registry and relations for establishment educational cycles."""

from __future__ import annotations

from yelen_notes.extensions import db
from yelen_notes.models import CycleDirector, EducationalCycle, EducationalLevel


def ensure_educational_cycle(establishment_id: int, name: str, *, is_active: bool = True) -> EducationalCycle:
    clean_name = " ".join((name or "").split())[:80]
    if not clean_name:
        raise ValueError("Le nom du cycle est obligatoire.")
    cycle = EducationalCycle.query.filter(
        EducationalCycle.establishment_id == establishment_id,
        db.func.lower(EducationalCycle.name) == clean_name.casefold(),
    ).first()
    if cycle is None:
        cycle = EducationalCycle(
            establishment_id=establishment_id,
            name=clean_name,
            is_active=is_active,
        )
        db.session.add(cycle)
        db.session.flush()
    else:
        cycle.is_active = is_active
    return cycle


def ensure_educational_level(cycle: EducationalCycle, name: str) -> EducationalLevel:
    clean_name = " ".join((name or "").split())[:80]
    if not clean_name:
        raise ValueError("Le niveau pédagogique est obligatoire.")
    level = EducationalLevel.query.filter(
        EducationalLevel.cycle_id == cycle.id,
        db.func.lower(EducationalLevel.name) == clean_name.casefold(),
    ).first()
    if level is None:
        level = EducationalLevel(cycle_id=cycle.id, name=clean_name)
        db.session.add(level)
        db.session.flush()
    return level


def sync_cycle_registry(
    establishment_id: int,
    configured_names: list[str],
    active_names: list[str],
) -> dict[str, EducationalCycle]:
    active = {name.casefold() for name in active_names}
    for existing in EducationalCycle.query.filter_by(establishment_id=establishment_id).all():
        existing.is_active = False
    cycles = {}
    for name in configured_names:
        clean_name = " ".join((name or "").split())[:80]
        if not clean_name:
            continue
        cycle = ensure_educational_cycle(
            establishment_id,
            clean_name,
            is_active=clean_name.casefold() in active,
        )
        cycles[clean_name.casefold()] = cycle
    return cycles


def save_cycle_director(
    cycle: EducationalCycle,
    title: str,
    full_name: str,
    user_id: int | None = None,
) -> CycleDirector:
    director = db.session.get(CycleDirector, cycle.id)
    if director is None:
        director = CycleDirector(
            cycle_id=cycle.id,
            title=title.strip()[:100],
            full_name=full_name.strip()[:150],
            user_id=user_id,
        )
        db.session.add(director)
    else:
        director.title = title.strip()[:100]
        director.full_name = full_name.strip()[:150]
        director.user_id = user_id
    return director
