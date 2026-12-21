"""RBAC routes for users."""

from __future__ import annotations
from yelen_notes.blueprints.rbac_context import *  # noqa: F401,F403
from yelen_notes.blueprints.rbac_context import (
    _build_permissions_matrix_rows,
)


@rbac_bp.route("/roles-et-permissions/utilisateur/<int:user_id>")
@any_permission_required("rbac.view", "users.view", module="rbac")
def inspect_user_permissions(user_id: int):
    target_user = db.get_or_404(User, user_id)
    if not user_can_access_establishment(current_user, target_user.establishment_id):
        record_audit_log(
            "ACCESS_DENIED",
            f"Tentative de consultation hors établissement du compte '{target_user.username}'",
            module="rbac",
            status="DENIED",
            commit=True,
        )
        abort(403)

    active_roles = ensure_user_role_synced(target_user)
    effective_codes = get_effective_permissions(target_user)
    all_roles = Role.query.order_by(Role.is_system.desc(), Role.name).all()
    all_perms = Permission.query.order_by(Permission.module_label, Permission.code).all()
    establishments = Establishment.query.filter_by(is_active=True).order_by(Establishment.id).all()

    est_id = target_user.establishment_id or 1
    available_classes = (
        AcademicClass.query.join(SchoolYear)
        .filter(or_(AcademicClass.establishment_id == est_id, AcademicClass.establishment_id.is_(None)))
        .order_by(SchoolYear.label.desc(), AcademicClass.display_order, AcademicClass.name)
        .all()
    )
    available_students = (
        Student.query.filter(or_(Student.establishment_id == est_id, Student.establishment_id.is_(None)))
        .order_by(Student.last_name, Student.first_names)
        .limit(300)
        .all()
    )

    return render_template(
        "admin/user_permissions_detail.html",
        target_user=target_user,
        active_roles=active_roles,
        effective_codes=effective_codes,
        matrix_rows=_build_permissions_matrix_rows(),
        all_roles=all_roles,
        all_perms=all_perms,
        establishments=establishments,
        available_classes=available_classes,
        available_students=available_students,
        can_manage=(
            has_permission(current_user, "rbac.manage")
            or has_permission(current_user, "users.manage")
        ),
        user_is_super_admin=is_super_admin(current_user),
    )


@rbac_bp.route("/roles-et-permissions/utilisateur/<int:user_id>/roles", methods=["POST"])
@any_permission_required("rbac.manage", "users.manage", module="rbac")
def update_user_roles_and_scope(user_id: int):
    target_user = db.get_or_404(User, user_id)
    auth_version_before = target_user.auth_version
    old_establishment_id = target_user.establishment_id
    old_establishment_scopes = {
        scope.establishment_id
        for scope in UserEstablishmentScope.query.filter_by(user_id=target_user.id).all()
    }
    old_class_scopes = {
        (assignment.class_id, assignment.can_edit_grades)
        for assignment in TeacherClassAssignment.query.filter_by(user_id=target_user.id).all()
    }
    old_student_scopes = {
        link.student_id for link in ParentStudentLink.query.filter_by(user_id=target_user.id).all()
    }
    role_ids = [int(rid) for rid in request.form.getlist("role_ids[]") if rid.isdigit()]

    try:
        assigned = assign_roles_to_user(
            target_user=target_user,
            role_ids=role_ids,
            actor=current_user,
        )

        # Périmètre établissement (modifiable par Super Admin)
        if is_super_admin(current_user) and current_user.id != target_user.id:
            est_id = request.form.get("establishment_id", type=int)
            if est_id and db.session.get(Establishment, est_id):
                target_user.establishment_id = est_id
            extra_est_ids = [
                int(eid) for eid in request.form.getlist("extra_establishment_ids[]") if eid.isdigit()
            ]
            UserEstablishmentScope.query.filter_by(user_id=target_user.id).delete()
            for eid in extra_est_ids:
                if eid != target_user.establishment_id and db.session.get(Establishment, eid):
                    db.session.add(UserEstablishmentScope(user_id=target_user.id, establishment_id=eid))

        # Affectations classes si enseignant & rattachement enfants si parent
        if "update_scopes" in request.form:
            class_ids = [int(cid) for cid in request.form.getlist("class_ids[]") if cid.isdigit()]
            TeacherClassAssignment.query.filter_by(user_id=target_user.id).delete()
            for cid in class_ids:
                cls_obj = db.session.get(AcademicClass, cid)
                if cls_obj and user_can_access_establishment(current_user, cls_obj.establishment_id):
                    db.session.add(
                        TeacherClassAssignment(user_id=target_user.id, class_id=cid, can_edit_grades=True)
                    )

            student_ids = [int(sid) for sid in request.form.getlist("student_ids[]") if sid.isdigit()]
            ParentStudentLink.query.filter_by(user_id=target_user.id).delete()
            for sid in student_ids:
                st_obj = db.session.get(Student, sid)
                if st_obj and user_can_access_establishment(current_user, st_obj.establishment_id):
                    db.session.add(ParentStudentLink(user_id=target_user.id, student_id=sid))

        new_establishment_scopes = {
            scope.establishment_id
            for scope in UserEstablishmentScope.query.filter_by(user_id=target_user.id).all()
        }
        new_class_scopes = {
            (assignment.class_id, assignment.can_edit_grades)
            for assignment in TeacherClassAssignment.query.filter_by(user_id=target_user.id).all()
        }
        new_student_scopes = {
            link.student_id for link in ParentStudentLink.query.filter_by(user_id=target_user.id).all()
        }
        scope_changed = (
            target_user.establishment_id != old_establishment_id
            or new_establishment_scopes != old_establishment_scopes
            or new_class_scopes != old_class_scopes
            or new_student_scopes != old_student_scopes
        )
        if scope_changed and target_user.auth_version == auth_version_before:
            target_user.auth_version = max(1, target_user.auth_version or 0) + 1

        invalidate_rbac_cache()
        record_audit_log(
            "RBAC_USER_ROLES_UPDATE",
            f"Attribution des rôles {[r.code for r in assigned]} à '{target_user.username}'",
            module="rbac",
            target_type="User",
            target_id=target_user.id,
            details={"roles": [r.code for r in assigned]},
            commit=True,
        )
        flash(f"Rôles et périmètres mis à jour pour « {target_user.username} ».", "success")
    except RBACSecurityError as exc:
        db.session.rollback()
        record_audit_log(
            "SECURITY_VIOLATION",
            f"Refus de modification des rôles de '{target_user.username}' par '{current_user.username}' : {exc}",
            module="rbac",
            status="DENIED",
            target_type="User",
            target_id=target_user.id,
            commit=True,
        )
        flash(str(exc), "danger")

    return redirect(url_for("rbac_admin.inspect_user_permissions", user_id=target_user.id))


@rbac_bp.route("/roles-et-permissions/utilisateur/<int:user_id>/exception", methods=["POST"])
@permission_required("rbac.manage", module="rbac")
def add_user_override(user_id: int):
    target_user = db.get_or_404(User, user_id)
    perm_id = request.form.get("permission_id", type=int)
    effect = request.form.get("effect") or "ALLOW"
    reason = request.form.get("reason") or ""
    expires_str = (request.form.get("expires_at") or "").strip()

    perm = db.session.get(Permission, perm_id) if perm_id else None
    if perm is None:
        flash("Veuillez sélectionner une permission valide.", "danger")
        return redirect(url_for("rbac_admin.inspect_user_permissions", user_id=target_user.id))

    expires_dt = None
    if expires_str:
        try:
            expires_dt = datetime.strptime(expires_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        except ValueError:
            flash("Date d'expiration invalide.", "danger")
            return redirect(url_for("rbac_admin.inspect_user_permissions", user_id=target_user.id))

    try:
        ov = set_user_permission_override(
            target_user=target_user,
            permission=perm,
            effect=effect,
            reason=reason,
            actor=current_user,
            expires_at=expires_dt,
        )
        record_audit_log(
            "RBAC_USER_OVERRIDE_SET",
            f"Permission individuelle {ov.effect} '{perm.code}' sur '{target_user.username}' (motif : {ov.reason})",
            module="rbac",
            target_type="User",
            target_id=target_user.id,
            details={"permission": perm.code, "effect": ov.effect, "reason": ov.reason},
            commit=True,
        )
        flash(
            f"Permission individuelle exceptionnelle ({ov.effect}) enregistrée pour « {target_user.username} ».",
            "success",
        )
    except RBACSecurityError as exc:
        db.session.rollback()
        record_audit_log(
            "SECURITY_VIOLATION",
            f"Tentative interdite de permission individuelle sur '{target_user.username}' : {exc}",
            module="rbac",
            status="DENIED",
            target_type="User",
            target_id=target_user.id,
            commit=True,
        )
        flash(str(exc), "danger")

    return redirect(url_for("rbac_admin.inspect_user_permissions", user_id=target_user.id))


@rbac_bp.route("/roles-et-permissions/exception/<int:override_id>/supprimer", methods=["POST"])
@permission_required("rbac.manage", module="rbac")
def delete_user_override(override_id: int):
    ov_obj = db.session.get(User, 1)  # fallback uniquement pour redirection si erreur
    target_uid = None
    try:
        removed = remove_user_permission_override(override_id, actor=current_user)
        target_uid = removed.user_id
        record_audit_log(
            "RBAC_USER_OVERRIDE_REMOVE",
            f"Retrait de la permission individuelle '{removed.permission.code}' sur user_id={target_uid}",
            module="rbac",
            target_type="User",
            target_id=target_uid,
            commit=True,
        )
        flash("Permission individuelle exceptionnelle retirée.", "info")
    except RBACSecurityError as exc:
        db.session.rollback()
        record_audit_log(
            "SECURITY_VIOLATION",
            f"Refus de suppression d'exception RBAC #{override_id} : {exc}",
            module="rbac",
            status="DENIED",
            commit=True,
        )
        flash(str(exc), "danger")

    if target_uid:
        return redirect(url_for("rbac_admin.inspect_user_permissions", user_id=target_uid))
    return redirect(url_for("rbac_admin.index", tab="users"))
