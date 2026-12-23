"""Administration : comptes utilisateurs multi-rôles, sauvegardes/restaurations et journaux d'audit (§6, §9, §10 RBAC)."""

from __future__ import annotations

from datetime import datetime
from ipaddress import ip_address
from pathlib import Path
import re
import socket
import sys
import tempfile
import unicodedata

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user
from sqlalchemy import or_
from werkzeug.utils import secure_filename

from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    ROLE_SUPER_ADMIN,
    AcademicClass,
    AuditLog,
    BackupRecord,
    Establishment,
    EstablishmentSettings,
    ParentStudentLink,
    Role,
    SchoolYear,
    Student,
    Subject,
    TeacherClassAssignment,
    User,
    UserRole,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import (
    RBACSecurityError,
    clear_login_attempts_for_username,
    any_permission_required,
    assign_roles_to_user,
    ensure_rbac_initialized,
    ensure_user_role_synced,
    get_current_establishment_id,
    get_user_accessible_establishment_ids,
    has_permission,
    invalidate_rbac_cache,
    is_super_admin,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
)
from yelen_notes.security.password_policy import password_policy_error
from yelen_notes.security.rbac_service import count_other_active_super_admins
from yelen_notes.services.backup_service import (
    BackupError,
    create_safe_backup,
    restore_from_backup_archive,
    run_active_database_integrity_check,
    test_restore_archive_isolated,
    verify_backup_archive,
)
from yelen_notes.services.database_engine_service import (
    DatabaseEngineError,
    check_postgresql,
    load_database_settings,
    migrate_sqlite_to_postgresql,
    save_postgresql_settings,
)
from yelen_notes.blueprints.licensing import super_admin_only
from yelen_notes.services.license_feature_service import is_feature_enabled
from yelen_notes.services.update_service import (
    MAX_OFFLINE_UPDATE_BYTES,
    UpdateError,
    apply_program_update,
    check_online_update,
    download_signed_online_release_bundle,
    load_update_history,
    prepare_frozen_update,
    schedule_frozen_update_swap,
    schedule_graceful_server_restart,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/administration")


def detect_lan_ip_addresses() -> list[str]:
    """Détecte les adresses IPv4 locales utiles pour le mode multiposte sans Internet."""
    ips: set[str] = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = info[4][0]
            if addr and not addr.startswith("127."):
                ips.add(addr)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        addr = s.getsockname()[0]
        if addr and not addr.startswith("127."):
            ips.add(addr)
        s.close()
    except OSError:
        pass
    return sorted(ips)


def _is_post_primary_secondary_cycle(cycle_name: str | None) -> bool:
    normalized = unicodedata.normalize("NFKD", cycle_name or "").encode("ascii", "ignore").decode().casefold()
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized).strip()
    return "post" in normalized and "secondaire" in normalized


def _is_primary_cycle(cycle_name: str | None) -> bool:
    normalized = unicodedata.normalize("NFKD", cycle_name or "").encode("ascii", "ignore").decode().casefold()
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized).strip()
    return ("primaire" in normalized or "primary" in normalized) and "post" not in normalized.split()


def check_online_update_for_route(*args, **kwargs):
    """Honor callers that replace the online checker on the legacy admin module."""
    from yelen_notes.blueprints.admin import check_online_update

    return check_online_update(*args, **kwargs)


def prepare_frozen_update_for_route(*args, **kwargs):
    """Honor callers that replace the update preparer on the legacy admin module."""
    from yelen_notes.blueprints.admin import prepare_frozen_update

    return prepare_frozen_update(*args, **kwargs)


def schedule_frozen_update_swap_for_route(*args, **kwargs):
    """Honor callers that replace the update swap scheduler on the legacy admin module."""
    from yelen_notes.blueprints.admin import schedule_frozen_update_swap

    return schedule_frozen_update_swap(*args, **kwargs)
