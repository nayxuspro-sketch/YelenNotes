"""Paramètres de l'établissement, téléversement du logo, années scolaires et périodes (§3, §4 CdC)."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from PIL import Image

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_login import current_user, login_required

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    LIFECYCLE_STATUSES,
    STATUS_BROUILLON,
    STATUS_CLOTUREE,
    STATUS_OUVERTE,
    Establishment,
    EstablishmentSettings,
    EducationalCycle,
    EvaluationPeriod,
    SchoolYear,
    User,
    utcnow_naive,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.services.educational_cycles import (
    ESTABLISHMENT_CYCLES,
    available_cycles,
    read_cycle_directors,
    read_cycle_list,
)
from yelen_notes.services.cycle_registry import save_cycle_director, sync_cycle_registry
from yelen_notes.security import (
    any_permission_required,
    get_accessible_years_query,
    get_current_establishment_id,
    has_any_permission,
    has_permission,
    is_strictly_scoped_teacher,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_close_year_periods,
    user_can_modify_year_periods,
)

settings_bp = Blueprint("settings", __name__)

def _parse_optional_date(raw: str | None):
    txt = (raw or "").strip()
    if not txt:
        return None
    return datetime.strptime(txt, "%Y-%m-%d").date()


def _cycle_director_form_values(active_cycles: list[str], previous: dict[str, dict[str, str]]):
    labels = request.form.getlist("cycle_director_cycle")
    titles = request.form.getlist("cycle_director_title")
    names = request.form.getlist("cycle_director_name")
    active = {cycle.casefold(): cycle for cycle in active_cycles}
    submitted = {}
    for index, raw_cycle in enumerate(labels):
        cycle = active.get((raw_cycle or "").strip().casefold())
        if not cycle:
            continue
        title = (titles[index] if index < len(titles) else "").strip()[:100]
        name = (names[index] if index < len(names) else "").strip()[:150]
        submitted[cycle.casefold()] = {"cycle": cycle, "title": title, "name": name}

    errors = []
    result = dict(previous)
    for cycle in active_cycles:
        profile = submitted.get(cycle.casefold())
        if not profile or not profile["title"] or not profile["name"]:
            errors.append(
                f"Pour le cycle « {cycle} », le titre et le nom du responsable d'établissement sont obligatoires."
            )
            continue
        result[cycle] = {"title": profile["title"], "name": profile["name"]}
    return result, errors


def _cycle_director_user_form_values(active_cycles: list[str], allowed_user_ids: set[int]):
    labels = request.form.getlist("cycle_director_cycle")
    user_ids = request.form.getlist("cycle_director_user_id")
    active = {cycle.casefold(): cycle for cycle in active_cycles}
    submitted: dict[str, int | None] = {}
    errors = []
    for index, raw_cycle in enumerate(labels):
        cycle = active.get((raw_cycle or "").strip().casefold())
        if not cycle:
            continue
        raw_user_id = (user_ids[index] if index < len(user_ids) else "").strip()
        if not raw_user_id:
            submitted[cycle] = None
            continue
        try:
            user_id = int(raw_user_id)
        except (TypeError, ValueError):
            errors.append(f"Le compte sélectionné pour le cycle « {cycle} » est invalide.")
            continue
        if user_id not in allowed_user_ids:
            errors.append(f"Le compte sélectionné pour le cycle « {cycle} » n'est pas actif ou accessible dans cet établissement.")
            continue
        submitted[cycle] = user_id
    return submitted, errors
