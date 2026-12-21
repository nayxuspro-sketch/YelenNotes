"""Façade de compatibilité pour les routes d'administration."""

from __future__ import annotations

from yelen_notes.blueprints.admin_context import *  # noqa: F401,F403
from yelen_notes.blueprints.admin_context import (
    _is_post_primary_secondary_cycle,
    _is_primary_cycle,
)

from yelen_notes.blueprints.admin_users import users_manage, update_user, reset_user_password
from yelen_notes.blueprints.admin_updates import (
    updates_manage,
    apply_online_update_route,
    apply_offline_update_route,
)
from yelen_notes.blueprints.admin_backups import (
    backups_manage,
    _database_credentials_transport_is_secure,
    test_database_engine,
    migrate_database_engine,
    trigger_manual_backup,
    download_backup,
    verify_existing_backup,
    update_backup_settings,
    restore_backup,
)
from yelen_notes.blueprints.admin_audit import audit_logs_view
