"""Helpers for configured educational cycles."""

import json

from sqlalchemy import func


ESTABLISHMENT_CYCLES = (
    ("primaire", "Primaire"),
    ("post_primaire_secondaire", "Post-primaire et Secondaire"),
    ("prescolaire", "Pré-scolaire"),
)


def read_cycle_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def read_cycle_directors(raw: str | None) -> dict[str, dict[str, str]]:
    """Read the director title/name configured for each cycle."""
    try:
        value = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        return {}
    directors = {}
    for cycle_name, details in value.items():
        if not isinstance(cycle_name, str) or not isinstance(details, dict):
            continue
        title = details.get("title")
        name = details.get("name")
        if isinstance(title, str) and isinstance(name, str):
            directors[cycle_name] = {"title": title, "name": name}
    return directors


def cycle_director_for(settings, cycle_name: str, establishment_id: int = 1) -> dict[str, str] | None:
    """Read the normalised cycle director, with a legacy JSON fallback."""
    key = (cycle_name or "").strip().casefold()
    if key:
        from yelen_notes.models import EducationalCycle

        cycle = EducationalCycle.query.filter(
            EducationalCycle.establishment_id == establishment_id,
            func.lower(EducationalCycle.name) == key,
        ).first()
        if cycle and cycle.director:
            return {"title": cycle.director.title, "name": cycle.director.full_name}
    return next(
        (details for label, details in read_cycle_directors(settings.cycle_directors_json).items() if label.casefold() == key),
        None,
    )


def available_cycles(settings) -> list[str]:
    """Return cycle labels enabled for the current establishment settings."""
    selected_codes = set(read_cycle_list(settings.educational_cycles_json))
    cycles = [label for code, label in ESTABLISHMENT_CYCLES if code in selected_codes]
    custom_names = read_cycle_list(settings.custom_cycles_json)
    selected_custom = {name.casefold() for name in read_cycle_list(settings.selected_custom_cycles_json)}
    for name in custom_names:
        if name.casefold() in selected_custom and name not in cycles:
            cycles.append(name)
    return cycles
