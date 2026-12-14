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


@admin_bp.route("/mises-a-jour")
@any_permission_required("online_updates.check", "online_updates.install", module="updates")
def updates_manage():
    can_check_updates = has_permission(current_user, "online_updates.check")
    can_install_updates = has_permission(current_user, "online_updates.install")
    if request.args.get("verifier") == "1" and (
        not can_check_updates or not is_feature_enabled("online_updates.check")
    ):
        abort(403)
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    current_version = str(current_app.config["APP_VERSION"])
    result = check_online_update(paths, current_version) if request.args.get("verifier") == "1" else None
    return render_template(
        "admin/updates.html",
        paths=paths,
        current_version=current_version,
        update_result=result,
        update_history=load_update_history(paths),
        is_frozen=bool(getattr(sys, "frozen", False)),
        can_apply_frozen_updates=(paths.program_root / "_internal" / "packaging" / "apply_frozen_update.ps1").is_file(),
        can_check_updates=can_check_updates,
        can_install_updates=can_install_updates,
    )


@admin_bp.route("/mises-a-jour/appliquer-en-ligne", methods=["POST"])
@permission_required("online_updates.install", module="updates")
def apply_online_update_route():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    current_version = str(current_app.config["APP_VERSION"])
    is_frozen = bool(getattr(sys, "frozen", False))
    try:
        check = check_online_update(paths, current_version)
        if not check.reachable:
            raise UpdateError(check.error_message or "Serveur de mise à jour injoignable.")
        if not check.update_available or not check.download_tag:
            raise UpdateError("Aucune version plus récente n'est actuellement disponible.")
        archive = download_signed_online_release_bundle(paths, check.download_tag)
        source_label = f"GitHub Release {check.download_tag}"
        mode = str(current_app.config.get("SERVER_MODE", "monoposte"))
        is_demo = bool(current_app.config.get("IS_DEMO_MODE", False))
        port = int(request.environ.get("SERVER_PORT", 5000))

        if is_frozen:
            prepared = prepare_frozen_update(
                paths,
                archive,
                current_version=current_version,
                actor_username=current_user.username,
                expected_signed_version=check.download_tag,
            )
            record_audit_log(
                "PROGRAM_UPDATE_STAGED",
                f"Mise à jour compilée préparée : v{prepared.previous_version} vers v{prepared.new_version}",
                module="updates",
                details={
                    "source": source_label,
                    "stage_directory": str(prepared.stage_directory),
                    "backup_filename": prepared.backup_filename,
                },
                commit=True,
            )
            schedule_frozen_update_swap(
                paths,
                prepared,
                server_mode=mode,
                is_demo=is_demo,
                port=port,
            )
            flash(
                f"Le paquet signé v{prepared.new_version} est vérifié et préparé. "
                "Le serveur va s’arrêter, remplacer l’application et redémarrer. "
                f"Sauvegarde vérifiée : {prepared.backup_filename}.",
                "success",
            )
            return redirect(url_for("admin.updates_manage"))

        info = apply_program_update(
            paths,
            archive,
            current_version=current_version,
            actor_username=current_user.username,
            source_label=source_label,
            require_signature=True,
            expected_signed_version=check.download_tag,
        )
        record_audit_log(
            "PROGRAM_UPDATE",
            f"Mise à jour en ligne appliquée : v{info.previous_version} vers v{info.new_version}",
            module="updates",
            details={"source": info.source_label, "files_updated": info.files_updated},
            commit=True,
        )
        restart_scheduled = schedule_graceful_server_restart(paths, mode, is_demo, port)
        if restart_scheduled:
            flash(
                f"Mise à jour v{info.new_version} appliquée. Le serveur va redémarrer dans quelques secondes; "
                "vos données scolaires, paramètres et licence ont été conservés.",
                "success",
            )
        else:
            flash(
                f"Mise à jour v{info.new_version} appliquée. Une sauvegarde vérifiée a été créée : "
                f"{info.backup_filename}. Redémarrez le serveur pour charger la nouvelle version.",
                "success",
            )
    except (UpdateError, BackupError, OSError) as exc:
        flash(f"Mise à jour en ligne annulée : {exc}", "danger")
    return redirect(url_for("admin.updates_manage"))


@admin_bp.route("/mises-a-jour/importer", methods=["POST"])
@permission_required("online_updates.install", module="updates")
def apply_offline_update_route():
    is_frozen = bool(getattr(sys, "frozen", False))
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    current_version = str(current_app.config["APP_VERSION"])
    uploaded = request.files.get("update_zip")
    if not uploaded or not uploaded.filename or not uploaded.filename.lower().endswith(".zip"):
        flash("Veuillez sélectionner une archive de mise à jour .zip.", "danger")
        return redirect(url_for("admin.updates_manage"))
    try:
        archive = uploaded.stream.read(MAX_OFFLINE_UPDATE_BYTES + 1)
        if len(archive) > MAX_OFFLINE_UPDATE_BYTES:
            raise UpdateError("Enveloppe signée trop volumineuse (limite : 257 Mio).")
        if is_frozen:
            prepared = prepare_frozen_update(
                paths,
                archive,
                current_version=current_version,
                actor_username=current_user.username,
            )
            source_label = f"Import hors ligne : {Path(uploaded.filename).name}"
            record_audit_log(
                "PROGRAM_UPDATE_STAGED",
                f"Mise à jour compilée préparée hors ligne : v{prepared.previous_version} vers v{prepared.new_version}",
                module="updates",
                details={
                    "source": source_label,
                    "stage_directory": str(prepared.stage_directory),
                    "backup_filename": prepared.backup_filename,
                },
                commit=True,
            )
            schedule_frozen_update_swap(
                paths,
                prepared,
                server_mode=str(current_app.config.get("SERVER_MODE", "monoposte")),
                is_demo=bool(current_app.config.get("IS_DEMO_MODE", False)),
                port=int(request.environ.get("SERVER_PORT", 5000)),
            )
            flash(
                f"Le paquet signé v{prepared.new_version} est vérifié et préparé. "
                "Le serveur va s’arrêter puis redémarrer sur la nouvelle version. "
                f"Sauvegarde vérifiée : {prepared.backup_filename}. La licence et les données restent conservées.",
                "success",
            )
            return redirect(url_for("admin.updates_manage"))
        info = apply_program_update(
            paths,
            archive,
            current_version=current_version,
            actor_username=current_user.username,
            source_label=f"Import hors ligne : {Path(uploaded.filename).name}",
            allow_same_or_older=request.form.get("force_reinstall") == "1",
            require_signature=True,
        )
        record_audit_log(
            "PROGRAM_UPDATE",
            f"Mise à jour hors ligne appliquée : v{info.previous_version} vers v{info.new_version}",
            module="updates",
            details={"source": info.source_label, "files_updated": info.files_updated},
            commit=True,
        )
        restart_scheduled = schedule_graceful_server_restart(
            paths,
            str(current_app.config.get("SERVER_MODE", "monoposte")),
            bool(current_app.config.get("IS_DEMO_MODE", False)),
            request.environ.get("SERVER_PORT", 5000),
        )
        if restart_scheduled:
            flash(
                f"Mise à jour v{info.new_version} appliquée et sauvegarde vérifiée créée. "
                "Le serveur va redémarrer.",
                "success",
            )
        else:
            flash(
                f"Mise à jour v{info.new_version} appliquée. Sauvegarde vérifiée : {info.backup_filename}. "
                "Redémarrez le serveur pour charger la nouvelle version.",
                "success",
            )
    except (UpdateError, BackupError, OSError) as exc:
        flash(f"Import de mise à jour annulé : {exc}", "danger")
    return redirect(url_for("admin.updates_manage"))


@admin_bp.route("/sauvegardes")
@permission_required("settings.view", module="settings")
def backups_manage():
    if not (has_permission(current_user, "settings.update") or has_permission(current_user, "settings.manage")):
        abort(403)
    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    records = BackupRecord.query.order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc()).limit(50).all()
    active_engine = db.engine.dialect.name
    db_ok, db_msg = run_active_database_integrity_check(paths)
    stored_db_settings = load_database_settings(paths.data_dir, current_app.config["SECRET_KEY"])
    db_settings = {key: stored_db_settings.get(key) for key in ("host", "port", "database", "username")}

    return render_template(
        "admin/backups.html",
        settings=settings,
        paths=paths,
        records=records,
        db_ok=db_ok,
        db_msg=db_msg,
        is_admin=has_permission(current_user, "settings.manage"),
        active_engine=active_engine,
        database_settings=db_settings,
        is_super_admin=is_super_admin(current_user),
    )


def _database_credentials_transport_is_secure() -> bool:
    if request.is_secure:
        return True
    try:
        return ip_address(request.remote_addr or "").is_loopback
    except ValueError:
        return False


@admin_bp.route("/sauvegardes/moteur/test", methods=["POST"])
@super_admin_only
def test_database_engine():
    if not _database_credentials_transport_is_secure():
        flash("Par sécurité, les identifiants PostgreSQL ne peuvent être envoyés depuis un autre ordinateur qu'en HTTPS.", "danger")
        return redirect(url_for("admin.backups_manage"))
    values = {
        "host": (request.form.get("pg_host") or "localhost").strip(),
        "port": request.form.get("pg_port", type=int) or 5432,
        "database": (request.form.get("pg_database") or "").strip(),
        "username": (request.form.get("pg_username") or "").strip(),
        "password": request.form.get("pg_password") or "",
    }
    if not all(values.get(key) for key in ("database", "username", "password")):
        flash("Renseignez la base, l'utilisateur et le mot de passe PostgreSQL.", "warning")
    else:
        try:
            version = check_postgresql(values)
            flash(f"PostgreSQL est joignable et authentifie correctement ({version}).", "success")
        except DatabaseEngineError as exc:
            flash(str(exc), "danger")
    return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/sauvegardes/moteur/migrer", methods=["POST"])
@super_admin_only
def migrate_database_engine():
    if not _database_credentials_transport_is_secure():
        flash("Par sécurité, les identifiants PostgreSQL ne peuvent être envoyés depuis un autre ordinateur qu'en HTTPS.", "danger")
        return redirect(url_for("admin.backups_manage"))
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    values = {
        "host": (request.form.get("pg_host") or "localhost").strip(),
        "port": request.form.get("pg_port", type=int) or 5432,
        "database": (request.form.get("pg_database") or "").strip(),
        "username": (request.form.get("pg_username") or "").strip(),
        "password": request.form.get("pg_password") or "",
    }
    if request.form.get("confirm_migration") != "MIGRER" or not values["password"]:
        flash("Confirmation incorrecte ou mot de passe PostgreSQL manquant. Migration annulée.", "danger")
        return redirect(url_for("admin.backups_manage"))
    if db.engine.dialect.name != "sqlite":
        flash("Le changement de moteur guidé est désactivé : seul le retour de PostgreSQL vers SQLite peut être géré par une procédure dédiée.", "warning")
        return redirect(url_for("admin.backups_manage"))
    backup_path = None
    try:
        check_postgresql(values)
        backup_path = create_safe_backup(
            paths,
            app_version=current_app.config["APP_VERSION"],
            trigger_type="PRE_POSTGRESQL_MIGRATION",
            created_by=current_user.username,
            notes="Sauvegarde vérifiée avant migration vers PostgreSQL; fichier SQLite conservé.",
        )
        counts = migrate_sqlite_to_postgresql(values)
        save_postgresql_settings(paths.data_dir, current_app.config["SECRET_KEY"], values)
        record_audit_log(
            "DATABASE_ENGINE_MIGRATION",
            f"Migration SQLite vers PostgreSQL validée; {sum(counts.values())} enregistrements copiés. Sauvegarde: {backup_path.name}",
            module="settings",
            commit=True,
        )
        port = request.environ.get("SERVER_PORT", 5000)
        restarted = schedule_graceful_server_restart(
            paths,
            str(current_app.config.get("SERVER_MODE", "monoposte")),
            bool(current_app.config.get("IS_DEMO_MODE", False)),
            port,
        )
        if restarted:
            flash("Migration vérifiée. Le serveur redémarre automatiquement sur PostgreSQL. La base SQLite et sa sauvegarde restent intactes.", "success")
        else:
            flash("Migration validée et configuration protégée. Redémarrez manuellement le serveur pour activer PostgreSQL; SQLite et sa sauvegarde sont conservées.", "success")
    except (DatabaseEngineError, BackupError, OSError) as exc:
        db.session.rollback()
        flash(f"Basculement annulé : {exc}", "danger")
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Échec migration PostgreSQL")
        flash(f"Basculement annulé ({type(exc).__name__}). SQLite reste active; consultez les journaux du serveur.", "danger")
    return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/sauvegardes/creer", methods=["POST"] )
@permission_required("settings.update", module="settings")
def trigger_manual_backup():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    notes = (request.form.get("notes") or "").strip() or "Sauvegarde manuelle"
    custom_dest = (request.form.get("custom_destination") or "").strip() or None

    try:
        archive = create_safe_backup(
            paths,
            app_version=current_app.config["APP_VERSION"],
            trigger_type="MANUAL",
            created_by=current_user.username,
            notes=notes,
            destination_dir=custom_dest,
            record_in_db=True,
        )
        record_audit_log(
            "BACKUP_CREATE",
            f"Sauvegarde manuelle créée et vérifiée : {archive.name}",
            module="settings",
            details={"path": str(archive)},
            commit=True,
        )
        flash(f"Sauvegarde créée et vérifiée avec succès : {archive.name}", "success")
    except (BackupError, OSError) as exc:
        flash(f"Échec de la sauvegarde : {exc}", "danger")

    return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/sauvegardes/<int:record_id>/telecharger", methods=["GET", "POST"])
@permission_required("settings.update", module="settings")
def download_backup(record_id: int):
    rec = db.get_or_404(BackupRecord, record_id)
    if request.method == "GET":
        flash(
            "Le téléchargement ZIP brut est désactivé. Utilisez « Export chiffré (USB) » pour créer un fichier .ovb.",
            "warning",
        )
        return redirect(url_for("admin.backups_manage"))
    file_path = Path(rec.file_path)
    if not file_path.is_file():
        flash("Le fichier de sauvegarde n'est plus présent à l'emplacement enregistré.", "danger")
        return redirect(url_for("admin.backups_manage"))

    passphrase = request.form.get("backup_encryption_passphrase", "")
    confirmation = request.form.get("backup_encryption_confirmation", "")
    if passphrase != confirmation:
        flash("Les deux phrases secrètes ne correspondent pas; aucun fichier n'a été téléchargé.", "danger")
        return redirect(url_for("admin.backups_manage"))

    verification = verify_backup_archive(file_path)
    if not verification.is_valid:
        flash(f"Export annulé : la sauvegarde n'est pas valide ({verification.message}).", "danger")
        return redirect(url_for("admin.backups_manage"))

    try:
        from yelen_notes.services.backup_encryption import (
            BackupEncryptionError,
            encrypt_backup_stream,
        )
    except ImportError:
        flash("Export chiffré indisponible : installez les dépendances cryptographiques du paquet officiel.", "danger")
        return redirect(url_for("admin.backups_manage"))

    encrypted_file = tempfile.TemporaryFile(mode="w+b")
    try:
        with file_path.open("rb") as source:
            encrypt_backup_stream(source, encrypted_file, passphrase)
        encrypted_file.seek(0)
    except (BackupEncryptionError, OSError) as exc:
        encrypted_file.close()
        flash(f"Export chiffré annulé : {exc}", "danger")
        return redirect(url_for("admin.backups_manage"))

    record_audit_log(
        "BACKUP_EXPORT_ENCRYPTED",
        f"Copie chiffrée de la sauvegarde exportée : {rec.filename}",
        module="settings",
        details={"filename": rec.filename},
        commit=True,
    )
    download_name = (secure_filename(Path(rec.filename).stem) or "sauvegarde") + ".ovb"
    return send_file(
        encrypted_file,
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=download_name,
        max_age=0,
    )


@admin_bp.route("/sauvegardes/<int:record_id>/verifier", methods=["POST"])
@permission_required("settings.update", module="settings")
def verify_existing_backup(record_id: int):
    rec = db.get_or_404(BackupRecord, record_id)
    ver = verify_backup_archive(Path(rec.file_path))
    rec.integrity_verified = ver.is_valid
    db.session.commit()
    if ver.is_valid:
        flash(f"Contrôle d'intégrité réussi pour « {rec.filename} » ({ver.message}).", "success")
    else:
        flash(f"Alerte d'intégrité sur « {rec.filename} » : {ver.message}", "danger")
    return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/sauvegardes/parametres", methods=["POST"])
@permission_required("settings.manage", module="settings")
def update_backup_settings():
    settings = EstablishmentSettings.get_singleton()
    settings.auto_backup_enabled = request.form.get("auto_backup_enabled") == "1"
    interval = request.form.get("auto_backup_interval_hours", type=int) or 24
    retention = request.form.get("backup_retention_count", type=int) or 15
    custom_dir = (request.form.get("backup_directory") or "").strip() or None

    if custom_dir:
        try:
            Path(custom_dir).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            flash(f"Impossible d'accéder au dossier de sauvegarde indiqué : {exc}", "danger")
            return redirect(url_for("admin.backups_manage"))

    settings.auto_backup_interval_hours = max(1, min(interval, 720))
    settings.backup_retention_count = max(1, min(retention, 200))
    settings.backup_directory = custom_dir
    record_audit_log(
        "BACKUP_SETTINGS_UPDATE",
        "Mise à jour de la politique de sauvegarde automatique",
        module="settings",
        commit=True,
    )
    flash("Paramètres de sauvegarde automatique enregistrés.", "success")
    return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/sauvegardes/restaurer", methods=["POST"])
@permission_required("settings.manage", module="settings")
def restore_backup():
    if not is_super_admin(current_user):
        abort(403)
    confirmation = (request.form.get("confirm_word") or "").strip().upper()
    if confirmation != "RESTAURER":
        flash("Restauration annulée : veuillez saisir exactement le mot RESTAURER pour confirmer.", "warning")
        return redirect(url_for("admin.backups_manage"))

    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    record_id = request.form.get("record_id", type=int)
    uploaded_zip = request.files.get("backup_zip")

    try:
        if uploaded_zip and uploaded_zip.filename:
            upload_suffix = Path(uploaded_zip.filename).suffix.lower()
            if upload_suffix not in {".zip", ".ovb"}:
                raise BackupError("Format de sauvegarde refusé : choisissez un fichier .zip ou .ovb.")
            with tempfile.TemporaryDirectory(prefix="yelen_restore_upload_") as temp_dir:
                uploaded_path = Path(temp_dir) / ("upload" + upload_suffix)
                uploaded_zip.save(uploaded_path)
                restore_path = uploaded_path
                if upload_suffix == ".ovb":
                    passphrase = request.form.get("backup_decryption_passphrase", "")
                    try:
                        from yelen_notes.services.backup_encryption import (
                            BackupEncryptionError,
                            decrypt_backup_stream,
                        )
                    except ImportError as exc:
                        raise BackupError(
                            "Restauration chiffrée indisponible : dépendance cryptographique manquante."
                        ) from exc
                    restore_path = Path(temp_dir) / "decrypted_backup.zip"
                    try:
                        with uploaded_path.open("rb") as source, restore_path.open("wb") as target:
                            decrypt_backup_stream(source, target, passphrase)
                    except (BackupEncryptionError, OSError) as exc:
                        restore_path.unlink(missing_ok=True)
                        raise BackupError(f"Déchiffrement refusé : {exc}") from exc
                restore_from_backup_archive(
                    restore_path,
                    paths,
                    app_version=current_app.config["APP_VERSION"],
                    restored_by=current_user.username,
                )
        elif record_id:
            rec = db.get_or_404(BackupRecord, record_id)
            restore_from_backup_archive(
                Path(rec.file_path),
                paths,
                app_version=current_app.config["APP_VERSION"],
                restored_by=current_user.username,
            )
        else:
            flash("Aucune sauvegarde sélectionnée pour la restauration.", "danger")
            return redirect(url_for("admin.backups_manage"))

        invalidate_rbac_cache()
        flash(
            f"Restauration effectuée et intégrité {('PostgreSQL' if db.engine.dialect.name == 'postgresql' else 'SQLite')} vérifiée. "
            "Une sauvegarde de sécurité préalable (PRE_RESTORE) a été conservée.",
            "success",
        )
        return redirect(url_for("dashboard.index"))
    except BackupError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin.backups_manage"))


@admin_bp.route("/journaux")
@permission_required("audit.view", module="audit")
def audit_logs_view():
    action_filter = (request.args.get("action") or "").strip()
    module_filter = (request.args.get("module") or "").strip()
    status_filter = (request.args.get("status") or "").strip()

    query = AuditLog.query
    allowed_ests = get_user_accessible_establishment_ids(current_user)
    if allowed_ests is not None:
        query = query.filter(
            or_(AuditLog.establishment_id.in_(allowed_ests), AuditLog.establishment_id.is_(None))
        )

    if action_filter:
        query = query.filter(AuditLog.action == action_filter)
    if module_filter:
        query = query.filter(AuditLog.module == module_filter)
    if status_filter:
        query = query.filter(AuditLog.status == status_filter)

    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(250).all()

    distinct_actions = [
        r[0] for r in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action).all() if r[0]
    ]
    distinct_modules = [
        r[0] for r in db.session.query(AuditLog.module).distinct().order_by(AuditLog.module).all() if r[0]
    ]
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    db_ok, db_msg = run_active_database_integrity_check(paths)
    if db.engine.dialect.name == "sqlite":
        journal_mode = "inconnu"
        try:
            row = db.session.execute(db.text("PRAGMA journal_mode;")).fetchone()
            if row:
                journal_mode = str(row[0]).upper()
        except Exception:
            pass
    else:
        journal_mode = "PostgreSQL"

    return render_template(
        "admin/audit_logs.html",
        logs=logs,
        distinct_actions=distinct_actions,
        distinct_modules=distinct_modules,
        action_filter=action_filter,
        module_filter=module_filter,
        status_filter=status_filter,
        can_export_audit=has_permission(current_user, "audit.export"),
        paths=paths,
        db_ok=db_ok,
        db_msg=db_msg,
        journal_mode=journal_mode,
        lan_ips=detect_lan_ip_addresses(),
    )
