"""Façade de compatibilité pour la gestion des emplois du temps."""

from __future__ import annotations

from yelen_notes.blueprints.timetables_context import *  # noqa: F401,F403
from yelen_notes.blueprints.timetables_context import (
    _normalise,
    _class_cycle,
    _accessible_years,
    _select_year,
    _class_options,
    _get_entry_or_404,
    _available_teachers,
    _can_manage,
    _parse_form,
    _find_conflict,
    _redirect_to_week,
)

from yelen_notes.blueprints.timetables_views import week_view
from yelen_notes.blueprints.timetables_mutations import save_entry, delete_entry
