"""Module centralisé d'administration des Rôles, Permissions (RBAC), Périmètres et Établissements (§10 RBAC)."""

from __future__ import annotations

import csv
from datetime import datetime
import io

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from yelen_notes.extensions import db
from yelen_notes.services.audit_integrity import (
    AuditIntegrityError,
    build_audit_chain_export,
    derive_audit_export_key,
)
from yelen_notes.models import (
    ALL_PERMISSION_ACTIONS,
    PERMISSION_ACTION_LABELS,
    AcademicClass,
    AuditLog,
    Establishment,
    ParentStudentLink,
    Permission,
    Role,
    SchoolYear,
    Student,
    TeacherClassAssignment,
    User,
    UserEstablishmentScope,
    UserRole,
    utcnow_naive,
)
from yelen_notes.security import (
    RBACSecurityError,
    any_permission_required,
    assign_roles_to_user,
    create_custom_permission,
    create_role,
    delete_role,
    ensure_rbac_initialized,
    ensure_user_role_synced,
    get_effective_permissions,
    get_user_accessible_establishment_ids,
    has_permission,
    invalidate_rbac_cache,
    is_super_admin,
    permission_required,
    record_audit_log,
    remove_user_permission_override,
    set_user_permission_override,
    update_role,
    update_role_permissions,
    user_can_access_establishment,
)
from yelen_notes.security.rbac_service import MODULES_ORDER

rbac_bp = Blueprint("rbac_admin", __name__, url_prefix="/administration")


def _build_permissions_matrix_rows() -> list[dict]:
    """Organise toutes les permissions par module et par action standard pour l'affichage matriciel (§5)."""
    all_perms = Permission.query.order_by(Permission.module, Permission.id).all()
    by_module: dict[str, dict] = {}
    ordered_module_keys = [m[0] for m in MODULES_ORDER]

    for p in all_perms:
        if p.module not in by_module:
            by_module[p.module] = {
                "module": p.module,
                "module_label": p.module_label,
                "by_action": {},
                "all_perms": [],
            }
        by_module[p.module]["all_perms"].append(p)
        by_module[p.module]["by_action"].setdefault(p.action, []).append(p)

    sorted_keys = sorted(
        by_module.keys(),
        key=lambda k: (ordered_module_keys.index(k) if k in ordered_module_keys else 999, k),
    )
    return [by_module[k] for k in sorted_keys]
