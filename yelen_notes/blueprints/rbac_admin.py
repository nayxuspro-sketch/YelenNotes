"""Façade de compatibilité pour l'administration RBAC."""

from __future__ import annotations

from yelen_notes.blueprints.rbac_context import *  # noqa: F401,F403
from yelen_notes.blueprints.rbac_context import _build_permissions_matrix_rows

from yelen_notes.blueprints.rbac_roles import (
    index,
    create_role_route,
    update_role_route,
    delete_role_route,
    save_role_matrix,
    create_permission_route,
)
from yelen_notes.blueprints.rbac_users import (
    inspect_user_permissions,
    update_user_roles_and_scope,
    add_user_override,
    delete_user_override,
)
from yelen_notes.blueprints.rbac_establishments import (
    create_establishment,
    suspend_establishment,
    lift_establishment_suspension,
    switch_establishment,
)
from yelen_notes.blueprints.rbac_audit import export_audit_logs_csv, export_audit_logs_integrity
