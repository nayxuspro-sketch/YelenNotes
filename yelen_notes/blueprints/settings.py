"""Façade de compatibilité pour les paramètres de l'établissement."""

from __future__ import annotations

from yelen_notes.blueprints.settings_context import *  # noqa: F401,F403
from yelen_notes.blueprints.settings_context import (
    _parse_optional_date,
    _cycle_director_form_values,
)

from yelen_notes.blueprints.settings_establishment import school_logo, establishment
from yelen_notes.blueprints.settings_years import school_years, update_school_year
from yelen_notes.blueprints.settings_periods import periods, change_period_status, update_period
