"""Helpers for configured educational cycles."""

import json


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
