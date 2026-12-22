"""Façade de compatibilité pour le contrôle et l'administration des licences."""

from __future__ import annotations

from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403
from yelen_notes.blueprints.licensing_context import _current_license_eval

from yelen_notes.blueprints.licensing_activation import (
    activation_screen,
    download_machine_request,
    activate_submit,
)
from yelen_notes.blueprints.licensing_features import manage_license_features
from yelen_notes.blueprints.licensing_issued import (
    manage_licenses,
    issue_license,
    download_issued_license,
    revoke_issued_license,
)
from yelen_notes.blueprints.licensing_maintenance import (
    download_client_kit,
    lock_to_client_edition,
    regenerate_keys,
)
