"""Façade de compatibilité pour les routes académiques."""

from __future__ import annotations

from yelen_notes.blueprints.academics_context import *  # noqa: F401,F403
from yelen_notes.blueprints.academics_context import (
    _available_establishment_cycles,
    _subject_level_options,
    _teachers_for_cycle,
    _titulars_for_cycle,
    _copyable_titulaire_id,
    _user_can_delete_class_subjects,
    _parse_dec,
)

from yelen_notes.blueprints.academics_classes import classes_list, update_class
from yelen_notes.blueprints.academics_subjects import (
    subjects_entry_shortcut,
    subject_teachers,
    class_subjects,
    update_subject,
    delete_subject,
)
from yelen_notes.blueprints.academics_policies import policies_and_scales
