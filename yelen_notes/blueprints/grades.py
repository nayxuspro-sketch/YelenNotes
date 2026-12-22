"""Façade de compatibilité pour les routes de gestion des notes."""

from __future__ import annotations

from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import (
    _class_cycle_label,
    _is_post_primary_secondary_class,
    _is_primary_class,
    _resolve_class_and_period,
)

from yelen_notes.blueprints.grades_entry import grade_entry
from yelen_notes.blueprints.grades_reports import (
    _render_secondary_subject_check_sheet,
    print_secondary_subject_averages,
    print_secondary_weighted_scores,
    average_distribution_sheet,
    class_period_balance,
    print_subject_grade_sheet,
    print_blank_subject_grade_sheet,
)
from yelen_notes.blueprints.grades_remediation import (
    progress_remediation,
    _remediation_assistant_context,
    remediation_assistant,
    remediation_assistant_resource,
)
from yelen_notes.blueprints.grades_api import api_save_cell, save_grid_form
from yelen_notes.blueprints.grades_observations import period_observations
from yelen_notes.blueprints.grades_history import grade_history_view
