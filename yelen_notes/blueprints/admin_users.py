"""Administration routes for users."""

from __future__ import annotations
from yelen_notes.blueprints.admin_context import *  # noqa: F401,F403
from yelen_notes.blueprints.admin_context import (
    _is_post_primary_secondary_cycle,
    _is_primary_cycle,
)


@admin_bp.route("/utilisateurs", methods=["GET", "POST"])
@permission_required("users.view", module="users")
def users_manage():
    ensure_rbac_initialized()
    accounts_feature_enabled = is_feature_enabled("user_management.accounts")
    password_reset_feature_enabled = is_feature_enabled("user_management.password_reset")
    if not accounts_feature_enabled and not password_reset_feature_enabled:
        abort(403)
    can_create_user = accounts_feature_enabled and (
        has_permission(current_user, "users.create") or has_permission(current_user, "users.manage")
    )
    can_update_user = accounts_feature_enabled and (
        has_permission(current_user, "users.update") or has_permission(current_user, "users.manage")
    )
    can_reset_user_password = password_reset_feature_enabled and (
        has_permission(current_user, "users.update") or has_permission(current_user, "users.manage")
    )

    if request.method == "POST":
        if not can_create_user:
            abort(403)

        username = (request.form.get("username") or "").strip().lower()
        full_name = (request.form.get("full_name") or "").strip()
        password = request.form.get("password") or ""
        must_change = request.form.get("must_change_password") == "1"

        role_ids = [int(rid) for rid in request.form.getlist("role_ids[]") if rid.isdigit()]
        if not role_ids:
            raw_role_code = (request.form.get("role") or ROLE_ENSEIGNANT).strip().upper()
            r_obj = Role.query.filter_by(code=raw_role_code).first()
            if r_obj:
                role_ids = [r_obj.id]

        selected_roles = Role.query.filter(Role.id.in_(role_ids), Role.is_active.is_(True)).all() if role_ids else []
        selected_role_codes = {role.code for role in selected_roles}
        secondary_network_role = ROLE_ENSEIGNANT_SECONDAIRE_RESEAU in selected_role_codes
        primary_network_role = ROLE_ENSEIGNANT_PRIMAIRE_RESEAU in selected_role_codes
        est_id = request.form.get("establishment_id", type=int) or get_current_establishment_id(current_user)
        if not is_super_admin(current_user):
            est_id = current_user.establishment_id or 1

        errors: list[str] = []
        if len(username) < 3 or " " in username:
            errors.append("L'identifiant doit comporter au moins 3 caractères sans espace.")
        if User.query.filter_by(username=username).first():
            errors.append(f"L'identifiant « {username} » est déjà utilisé.")
        if len(full_name) < 2:
            errors.append("Le nom complet est obligatoire.")
        if not selected_roles:
            errors.append("Veuillez sélectionner au moins un rôle actif.")
        password_error = password_policy_error(password)
        if password_error:
            errors.append(f"Mot de passe initial : {password_error}")
        if not is_super_admin(current_user) and any(r.code == ROLE_SUPER_ADMIN for r in selected_roles):
            errors.append("Seul un Super administrateur peut créer un compte Super administrateur.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return redirect(url_for("admin.users_manage"))

        user = User(
            username=username,
            full_name=full_name,
            role=selected_roles[0].code,
            establishment_id=est_id,
            is_active=True,
            must_change_password=must_change,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        try:
            assign_roles_to_user(
                target_user=user,
                role_ids=[r.id for r in selected_roles],
                actor=current_user,
            )
        except RBACSecurityError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("admin.users_manage"))

        # Affectations éventuelles aux classes (enseignants) et aux matières du post-primaire/secondaire.
        assigned_ids = list(dict.fromkeys(int(cid) for cid in request.form.getlist("class_ids[]") if cid.isdigit()))
        valid_assigned_ids: set[int] = set()
        for cid in assigned_ids:
            cls_obj = db.session.get(AcademicClass, cid)
            if (
                cls_obj
                and user_can_access_establishment(current_user, cls_obj.establishment_id)
                and (
                    (not secondary_network_role or _is_post_primary_secondary_cycle(cls_obj.cycle_name))
                    and (not primary_network_role or _is_primary_cycle(cls_obj.cycle_name))
                )
            ):
                db.session.add(TeacherClassAssignment(user_id=user.id, class_id=cid, can_edit_grades=True))
                valid_assigned_ids.add(cid)

        if selected_role_codes & {ROLE_ENSEIGNANT, ROLE_ENSEIGNANT_SECONDAIRE_RESEAU} and valid_assigned_ids:
            requested_subject_ids = {
                int(sid) for sid in request.form.getlist("subject_ids[]") if sid.isdigit()
            }
            if requested_subject_ids:
                selectable_subjects = Subject.query.filter(
                    Subject.id.in_(requested_subject_ids),
                    Subject.class_id.in_(valid_assigned_ids),
                    Subject.is_active.is_(True),
                ).all()
                for subject in selectable_subjects:
                    academic_class = db.session.get(AcademicClass, subject.class_id)
                    if academic_class and _is_post_primary_secondary_cycle(academic_class.cycle_name):
                        subject.teacher_id = user.id

        student_ids = [int(sid) for sid in request.form.getlist("student_ids[]") if sid.isdigit()]
        for sid in student_ids:
            st_obj = db.session.get(Student, sid)
            if st_obj and user_can_access_establishment(current_user, st_obj.establishment_id):
                db.session.add(ParentStudentLink(user_id=user.id, student_id=sid))

        invalidate_rbac_cache()
        record_audit_log(
            "USER_CREATE",
            f"Création du compte '{user.username}' avec rôle(s) {[r.code for r in selected_roles]}",
            module="users",
            establishment_id=est_id,
            target_type="User",
            target_id=user.id,
            details={"roles": [r.code for r in selected_roles], "establishment_id": est_id},
            commit=True,
        )
        flash(f"Compte « {user.username} » créé avec succès.", "success")
        return redirect(url_for("admin.users_manage"))

    allowed_ests = get_user_accessible_establishment_ids(current_user)
    u_query = User.query
    if allowed_ests is not None:
        u_query = u_query.filter(
            or_(User.establishment_id.in_(allowed_ests), User.establishment_id.is_(None))
        )
    users = u_query.order_by(User.username).all()

    roles_q = Role.query.filter_by(is_active=True).order_by(Role.is_system.desc(), Role.id)
    if not is_super_admin(current_user):
        roles_q = roles_q.filter(Role.code != ROLE_SUPER_ADMIN)
    available_roles = roles_q.all()

    all_classes = [
        c
        for c in AcademicClass.query.join(SchoolYear)
        .order_by(SchoolYear.label.desc(), AcademicClass.display_order, AcademicClass.name)
        .all()
        if user_can_access_establishment(current_user, c.establishment_id)
    ]
    class_subjects: dict[int, list[dict[str, object]]] = {c.id: [] for c in all_classes}
    if class_subjects:
        for subject in Subject.query.filter(
            Subject.class_id.in_(class_subjects),
            Subject.is_active.is_(True),
        ).order_by(Subject.class_id, Subject.display_order, Subject.name).all():
            academic_class = next((cls for cls in all_classes if cls.id == subject.class_id), None)
            if academic_class and _is_post_primary_secondary_cycle(academic_class.cycle_name):
                class_subjects[subject.class_id].append(
                    {"id": subject.id, "name": subject.name, "teacher_id": subject.teacher_id}
                )

    all_students = [
        s
        for s in Student.query.order_by(Student.last_name, Student.first_names).limit(300).all()
        if user_can_access_establishment(current_user, s.establishment_id)
    ]
    establishments = (
        Establishment.query.filter_by(is_active=True).order_by(Establishment.id).all()
        if allowed_ests is None
        else Establishment.query.filter(Establishment.id.in_(allowed_ests)).order_by(Establishment.id).all()
    )

    return render_template(
        "admin/users.html",
        users=users,
        available_roles=available_roles,
        all_classes=all_classes,
        class_subjects=class_subjects,
        all_students=all_students,
        establishments=establishments,
        can_create_user=can_create_user,
        can_update_user=can_update_user,
        can_reset_user_password=can_reset_user_password,
        user_is_super_admin=is_super_admin(current_user),
    )


@admin_bp.route("/utilisateurs/<int:user_id>/modifier", methods=["POST"])
@any_permission_required("users.update", "users.manage", module="users")
def update_user(user_id: int):
    user = db.get_or_404(User, user_id)
    if not user_can_access_establishment(current_user, user.establishment_id):
        abort(403)
    if is_super_admin(user) and not is_super_admin(current_user):
        abort(403)
    auth_version_before = user.auth_version
    previous_access_state = (user.is_active, user.suspended_until)
    previous_establishment_id = user.establishment_id
    previous_class_scopes = {
        (assignment.class_id, assignment.can_edit_grades)
        for assignment in TeacherClassAssignment.query.filter_by(user_id=user.id).all()
    }
    previous_student_scopes = {
        link.student_id for link in ParentStudentLink.query.filter_by(user_id=user.id).all()
    }

    full_name = (request.form.get("full_name") or "").strip()
    submitted_username = request.form.get("username")
    new_username = (submitted_username if submitted_username is not None else user.username).strip().lower()
    if len(new_username) < 3 or " " in new_username:
        flash("L'identifiant doit comporter au moins 3 caractères sans espace.", "danger")
        return redirect(url_for("admin.users_manage"))
    duplicate_username = User.query.filter(
        db.func.lower(User.username) == new_username,
        User.id != user.id,
    ).first()
    if duplicate_username:
        flash(f"L'identifiant « {new_username} » est déjà utilisé.", "danger")
        return redirect(url_for("admin.users_manage"))
    username_changed = new_username != user.username
    if user.id == current_user.id and username_changed:
        flash("Vous ne pouvez pas modifier l'identifiant de votre propre compte.", "danger")
        return redirect(url_for("admin.users_manage"))

    is_active = request.form.get("is_active") == "1"
    unlock = request.form.get("unlock") == "1"
    clear_suspension = request.form.get("clear_suspension") == "1"
    suspended_until_str = (request.form.get("suspended_until") or "").strip()
    suspension_reason = (request.form.get("suspension_reason") or "").strip()[:255] or None

    if user.id == current_user.id and (not is_active or suspended_until_str):
        flash("Vous ne pouvez ni désactiver ni suspendre votre propre compte.", "danger")
        return redirect(url_for("admin.users_manage"))

    old_codes = {r.code for r in ensure_user_role_synced(user)}
    if ROLE_SUPER_ADMIN in old_codes and not is_active:
        if count_other_active_super_admins(user.id) == 0:
            flash("Opération refusée : le système doit conserver au moins un Super administrateur actif.", "danger")
            return redirect(url_for("admin.users_manage"))

    # Mise à jour éventuelle des rôles attribués
    role_ids = [int(rid) for rid in request.form.getlist("role_ids[]") if rid.isdigit()]
    if not role_ids and request.form.get("role"):
        r_obj = Role.query.filter_by(code=request.form.get("role", "").strip().upper()).first()
        if r_obj:
            role_ids = [r_obj.id]

    if role_ids and user.id != current_user.id:
        try:
            assign_roles_to_user(target_user=user, role_ids=role_ids, actor=current_user)
        except RBACSecurityError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("admin.users_manage"))
    elif role_ids and user.id == current_user.id:
        submitted_codes = {r.code for r in Role.query.filter(Role.id.in_(role_ids)).all()}
        if submitted_codes != old_codes:
            record_audit_log(
                "SECURITY_VIOLATION",
                f"Tentative bloquée d'auto-modification des rôles par '{current_user.username}'",
                module="rbac",
                status="DENIED",
                target_type="User",
                target_id=user.id,
                commit=True,
            )
            flash("Sécurité RBAC : vous ne pouvez pas modifier les rôles de votre propre compte.", "danger")
            return redirect(url_for("admin.users_manage"))

    if full_name:
        user.full_name = full_name
    if username_changed:
        user.username = new_username
        user.failed_login_count = 0
        user.locked_until = None
    if is_super_admin(current_user) and user.id != current_user.id:
        est_id = request.form.get("establishment_id", type=int)
        if est_id and db.session.get(Establishment, est_id):
            user.establishment_id = est_id

    user.is_active = is_active
    if unlock:
        user.failed_login_count = 0
        user.locked_until = None

    if clear_suspension:
        user.suspended_until = None
        user.suspension_reason = None
    elif suspended_until_str:
        try:
            user.suspended_until = datetime.strptime(suspended_until_str, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59
            )
            user.suspension_reason = suspension_reason or "Suspension temporaire administrative"
        except ValueError:
            flash("Date de fin de suspension invalide.", "danger")
            return redirect(url_for("admin.users_manage"))

    # Mise à jour des classes affectées et matières enseignées
    active_role_codes = {role.code for role in ensure_user_role_synced(user)}
    secondary_network_role = ROLE_ENSEIGNANT_SECONDAIRE_RESEAU in active_role_codes
    primary_network_role = ROLE_ENSEIGNANT_PRIMAIRE_RESEAU in active_role_codes
    TeacherClassAssignment.query.filter_by(user_id=user.id).delete()
    assigned_ids = list(dict.fromkeys(int(cid) for cid in request.form.getlist("class_ids[]") if cid.isdigit()))
    valid_assigned_ids: set[int] = set()
    for cid in assigned_ids:
        cls_obj = db.session.get(AcademicClass, cid)
        if (
            cls_obj
            and user_can_access_establishment(current_user, cls_obj.establishment_id)
            and (
                (not secondary_network_role or _is_post_primary_secondary_cycle(cls_obj.cycle_name))
                and (not primary_network_role or _is_primary_cycle(cls_obj.cycle_name))
            )
        ):
            db.session.add(TeacherClassAssignment(user_id=user.id, class_id=cid, can_edit_grades=True))
            valid_assigned_ids.add(cid)

    if "subject_ids_present" in request.form:
        accessible_subject_class_ids = {
            cls.id
            for cls in AcademicClass.query.join(SchoolYear).all()
            if _is_post_primary_secondary_cycle(cls.cycle_name)
            and user_can_access_establishment(current_user, cls.establishment_id or cls.school_year.establishment_id)
        }
        if accessible_subject_class_ids:
            Subject.query.filter(
                Subject.teacher_id == user.id,
                Subject.class_id.in_(accessible_subject_class_ids),
            ).update({Subject.teacher_id: None}, synchronize_session=False)
        requested_subject_ids = {
            int(sid) for sid in request.form.getlist("subject_ids[]") if sid.isdigit()
        }
        if (
            active_role_codes & {ROLE_ENSEIGNANT, ROLE_ENSEIGNANT_SECONDAIRE_RESEAU}
            and valid_assigned_ids
            and requested_subject_ids
        ):
            subjects = Subject.query.filter(
                Subject.id.in_(requested_subject_ids),
                Subject.class_id.in_(valid_assigned_ids),
                Subject.is_active.is_(True),
            ).all()
            for subject in subjects:
                academic_class = db.session.get(AcademicClass, subject.class_id)
                if academic_class and _is_post_primary_secondary_cycle(academic_class.cycle_name):
                    subject.teacher_id = user.id

    if "student_ids_present" in request.form:
        ParentStudentLink.query.filter_by(user_id=user.id).delete()
        student_ids = [int(sid) for sid in request.form.getlist("student_ids[]") if sid.isdigit()]
        for sid in student_ids:
            st_obj = db.session.get(Student, sid)
            if st_obj and user_can_access_establishment(current_user, st_obj.establishment_id):
                db.session.add(ParentStudentLink(user_id=user.id, student_id=sid))

    current_class_scopes = {
        (assignment.class_id, assignment.can_edit_grades)
        for assignment in TeacherClassAssignment.query.filter_by(user_id=user.id).all()
    }
    current_student_scopes = {
        link.student_id for link in ParentStudentLink.query.filter_by(user_id=user.id).all()
    }
    access_scope_changed = (
        username_changed
        or previous_access_state != (user.is_active, user.suspended_until)
        or previous_establishment_id != user.establishment_id
        or previous_class_scopes != current_class_scopes
        or previous_student_scopes != current_student_scopes
    )
    if access_scope_changed and user.auth_version == auth_version_before:
        user.auth_version = max(1, user.auth_version or 0) + 1

    invalidate_rbac_cache()
    record_audit_log(
        "USER_UPDATE",
        f"Mise à jour du compte '{user.username}' (rôles={user.role_label}, actif={user.is_active})",
        module="users",
        establishment_id=user.establishment_id,
        target_type="User",
        target_id=user.id,
        commit=True,
    )
    flash(f"Compte « {user.username} » mis à jour.", "success")
    return redirect(url_for("admin.users_manage"))


@admin_bp.route("/utilisateurs/<int:user_id>/reinitialiser-mdp", methods=["POST"])
@any_permission_required("users.update", "users.manage", module="users")
def reset_user_password(user_id: int):
    user = db.get_or_404(User, user_id)
    if not user_can_access_establishment(current_user, user.establishment_id):
        abort(403)
    if is_super_admin(user) and not is_super_admin(current_user):
        abort(403)

    new_pw = request.form.get("new_password") or ""
    password_error = password_policy_error(new_pw)
    if password_error:
        flash(f"Mot de passe temporaire : {password_error}", "danger")
        return redirect(url_for("admin.users_manage"))

    user.set_password(new_pw)
    clear_login_attempts_for_username(user.username)
    user.must_change_password = user.id != current_user.id
    user.failed_login_count = 0
    user.locked_until = None

    record_audit_log(
        "USER_PASSWORD_RESET",
        f"Réinitialisation administrative du mot de passe de '{user.username}'",
        module="users",
        establishment_id=user.establishment_id,
        target_type="User",
        target_id=user.id,
        commit=True,
    )
    flash(f"Mot de passe réinitialisé pour « {user.username} ».", "success")
    return redirect(url_for("admin.users_manage"))
