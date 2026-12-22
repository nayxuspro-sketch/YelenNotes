"""RBAC routes for roles."""

from __future__ import annotations
from yelen_notes.blueprints.rbac_context import *  # noqa: F401,F403
from yelen_notes.blueprints.rbac_context import (
    _build_permissions_matrix_rows,
)


@rbac_bp.route("/roles-et-permissions")
@permission_required("rbac.view", module="rbac")
def index():
    ensure_rbac_initialized()
    active_tab = (request.args.get("tab") or "roles").strip().lower()
    if active_tab not in ("roles", "matrix", "users", "audit", "establishments"):
        active_tab = "roles"

    roles = Role.query.order_by(Role.is_system.desc(), Role.id).all()
    selected_role_id = request.args.get("role_id", type=int)
    selected_role = (
        db.session.get(Role, selected_role_id)
        if selected_role_id
        else (roles[0] if roles else None)
    )

    selected_role_perm_ids: set[int] = set()
    role_users: list[User] = []
    if selected_role is not None:
        selected_role_perm_ids = {rp.permission_id for rp in selected_role.role_permissions}
        user_q = User.query.join(UserRole, User.id == UserRole.user_id).filter(
            UserRole.role_id == selected_role.id
        )
        allowed_ests = get_user_accessible_establishment_ids(current_user)
        if allowed_ests is not None:
            user_q = user_q.filter(
                or_(User.establishment_id.in_(allowed_ests), User.establishment_id.is_(None))
            )
        role_users = user_q.order_by(User.username).all()

    # Liste des utilisateurs gérables dans le périmètre
    users_query = User.query
    allowed_ests = get_user_accessible_establishment_ids(current_user)
    if allowed_ests is not None:
        users_query = users_query.filter(
            or_(User.establishment_id.in_(allowed_ests), User.establishment_id.is_(None))
        )
    scoped_users = users_query.order_by(User.username).all()

    # Journaux d'audit récents relatifs à la sécurité & RBAC
    audit_query = AuditLog.query
    if allowed_ests is not None:
        audit_query = audit_query.filter(
            or_(AuditLog.establishment_id.in_(allowed_ests), AuditLog.establishment_id.is_(None))
        )
    rbac_logs = (
        audit_query.filter(
            AuditLog.module.in_(("rbac", "users", "auth", "settings", "system"))
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(100)
        .all()
    )

    establishments = Establishment.query.order_by(Establishment.id).all()
    role_user_counts = {
        r.id: UserRole.query.filter_by(role_id=r.id).count() for r in roles
    }

    return render_template(
        "admin/rbac_center.html",
        active_tab=active_tab,
        roles=roles,
        role_user_counts=role_user_counts,
        selected_role=selected_role,
        selected_role_perm_ids=selected_role_perm_ids,
        role_users=role_users,
        matrix_rows=_build_permissions_matrix_rows(),
        action_codes=ALL_PERMISSION_ACTIONS,
        action_labels=PERMISSION_ACTION_LABELS,
        scoped_users=scoped_users,
        rbac_logs=rbac_logs,
        establishments=establishments,
        today_iso=utcnow_naive().date().isoformat(),
        modules_order=MODULES_ORDER,
        can_create_rbac=has_permission(current_user, "rbac.create"),
        can_update_rbac=has_permission(current_user, "rbac.update"),
        can_delete_rbac=has_permission(current_user, "rbac.delete"),
        can_manage_rbac=has_permission(current_user, "rbac.manage"),
        user_is_super_admin=is_super_admin(current_user),
    )


@rbac_bp.route("/roles-et-permissions/roles/creer", methods=["POST"])
@permission_required("rbac.create", module="rbac")
def create_role_route():
    name = request.form.get("name") or ""
    code = request.form.get("code") or ""
    description = request.form.get("description") or ""
    is_active = request.form.get("is_active", "1") == "1"
    copy_from_id = request.form.get("copy_from_role_id", type=int)

    try:
        role = create_role(
            name=name,
            code=code,
            description=description,
            is_active=is_active,
            copy_from_role_id=copy_from_id,
        )
        record_audit_log(
            "ROLE_CREATE",
            f"Création du rôle '{role.name}' ({role.code})",
            module="rbac",
            target_type="Role",
            target_id=role.id,
            commit=True,
        )
        flash(f"Rôle « {role.name} » ({role.code}) créé avec succès.", "success")
        return redirect(url_for("rbac_admin.index", tab="matrix", role_id=role.id))
    except RBACSecurityError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("rbac_admin.index", tab="roles"))


@rbac_bp.route("/roles-et-permissions/roles/<int:role_id>/modifier", methods=["POST"])
@permission_required("rbac.update", module="rbac")
def update_role_route(role_id: int):
    role = db.get_or_404(Role, role_id)
    name = request.form.get("name") or role.name
    description = request.form.get("description")
    is_active = request.form.get("is_active") == "1"

    try:
        update_role(role=role, name=name, description=description, is_active=is_active)
        record_audit_log(
            "ROLE_UPDATE",
            f"Modification du rôle '{role.name}' ({role.code}, actif={role.is_active})",
            module="rbac",
            target_type="Role",
            target_id=role.id,
            commit=True,
        )
        flash(f"Rôle « {role.name} » mis à jour.", "success")
    except RBACSecurityError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("rbac_admin.index", tab="roles"))


@rbac_bp.route("/roles-et-permissions/roles/<int:role_id>/supprimer", methods=["POST"])
@permission_required("rbac.delete", module="rbac")
def delete_role_route(role_id: int):
    role = db.get_or_404(Role, role_id)
    reassign_id = request.form.get("reassign_to_role_id", type=int)
    role_name = role.name
    role_code = role.code

    try:
        reassigned = delete_role(role, reassign_to_role_id=reassign_id)
        record_audit_log(
            "ROLE_DELETE",
            f"Suppression du rôle '{role_name}' ({role_code}) — {reassigned} utilisateur(s) réaffecté(s)",
            module="rbac",
            target_type="Role",
            target_id=role_id,
            details={"reassigned_users": reassigned, "reassign_to_role_id": reassign_id},
            commit=True,
        )
        flash(
            f"Rôle « {role_name} » supprimé"
            + (f" ({reassigned} utilisateur(s) réaffecté(s))." if reassigned else "."),
            "info",
        )
    except RBACSecurityError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("rbac_admin.index", tab="roles"))


@rbac_bp.route("/roles-et-permissions/matrice/<int:role_id>", methods=["POST"])
@permission_required("rbac.update", module="rbac")
def save_role_matrix(role_id: int):
    role = db.get_or_404(Role, role_id)
    perm_ids = [int(pid) for pid in request.form.getlist("permission_ids[]") if pid.isdigit()]

    try:
        total = update_role_permissions(role, perm_ids, actor=current_user)
        record_audit_log(
            "RBAC_MATRIX_UPDATE",
            f"Mise à jour de la matrice des permissions du rôle '{role.name}' ({total} permission(s))",
            module="rbac",
            target_type="Role",
            target_id=role.id,
            details={"permission_count": total},
            commit=True,
        )
        flash(
            f"Matrice enregistrée pour « {role.name} » ({total} permission(s) active(s)). Application immédiate.",
            "success",
        )
    except RBACSecurityError as exc:
        db.session.rollback()
        record_audit_log(
            "SECURITY_VIOLATION",
            f"Refus de modification de matrice sur '{role.code}' : {exc}",
            module="rbac",
            status="DENIED",
            target_type="Role",
            target_id=role.id,
            commit=True,
        )
        flash(str(exc), "danger")
    return redirect(url_for("rbac_admin.index", tab="matrix", role_id=role.id))


@rbac_bp.route("/roles-et-permissions/permissions/creer", methods=["POST"])
@permission_required("rbac.create", module="rbac")
def create_permission_route():
    try:
        perm = create_custom_permission(
            code=request.form.get("code") or "",
            module=request.form.get("module") or "",
            module_label=request.form.get("module_label") or "",
            resource=request.form.get("resource") or "",
            action=request.form.get("action") or "",
            description=request.form.get("description") or "",
        )
        record_audit_log(
            "PERM_CREATE",
            f"Ajout de la permission granulaire '{perm.code}' ({perm.module_label})",
            module="rbac",
            target_type="Permission",
            target_id=perm.id,
            commit=True,
        )
        flash(f"Permission « {perm.code} » ajoutée au catalogue.", "success")
    except RBACSecurityError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("rbac_admin.index", tab="matrix"))
