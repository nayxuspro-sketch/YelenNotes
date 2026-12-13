"""Authentification, amorçage du 1er administrateur sur base vierge et gestion du mot de passe."""

from __future__ import annotations

from collections import defaultdict, deque
import threading
import time
from urllib.parse import urlsplit

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_SUPER_ADMIN,
    Establishment,
    EstablishmentSettings,
    Role,
    User,
    UserRole,
    utcnow_naive,
)
from yelen_notes.security import (
    clear_login_attempts_for_username,
    ensure_rbac_initialized,
    get_client_ip,
    invalidate_rbac_cache,
    is_multipostes_network_teacher,
    is_strictly_scoped_parent,
    is_establishment_suspended,
    is_super_admin,
    has_permission,
    record_audit_log,
)
from yelen_notes.security.password_policy import password_policy_error
from yelen_notes.services.license_feature_service import is_feature_enabled

auth_bp = Blueprint("auth", __name__)

def _login_rate_state() -> tuple[dict[str, deque[float]], threading.Lock]:
    state = current_app.extensions.setdefault(
        "ovicloud_login_rate_state",
        {"events": defaultdict(deque), "lock": threading.Lock()},
    )
    return state["events"], state["lock"]


def _login_rate_keys(ip_address: str, username: str) -> tuple[str, str]:
    ip_key = f"ip:{ip_address or 'local'}"
    account_key = f"account:{ip_address or 'local'}:{(username or '').strip().lower()}"
    return ip_key, account_key


def _login_ip_retry_after(ip_address: str, username: str) -> int:
    """Limite par adresse et par couple adresse/compte, sans verrouiller le compte globalement."""
    now = time.monotonic()
    window = max(60, int(current_app.config.get("LOGIN_IP_WINDOW_SECONDS", 600)))
    ip_threshold = max(3, int(current_app.config.get("LOGIN_IP_MAX_FAILURES", 20)))
    account_threshold = max(3, int(current_app.config.get("LOGIN_ACCOUNT_IP_MAX_FAILURES", 5)))
    block_seconds = max(30, int(current_app.config.get("LOGIN_IP_BLOCK_SECONDS", 300)))
    failure_events, lock = _login_rate_state()
    with lock:
        # Nettoyage borné pour éviter qu'une succession d'adresses conserve une mémoire illimitée.
        for old_key in list(failure_events)[:4096]:
            events = failure_events[old_key]
            while events and now - events[0] > window:
                events.popleft()
            if not events:
                failure_events.pop(old_key, None)
        while len(failure_events) > 4096:
            failure_events.pop(next(iter(failure_events)))

        waits = []
        for key, threshold in zip(_login_rate_keys(ip_address, username), (ip_threshold, account_threshold)):
            events = failure_events[key]
            while events and now - events[0] > window:
                events.popleft()
            if len(events) >= threshold:
                remaining = block_seconds - (now - events[-threshold])
                if remaining > 0:
                    waits.append(max(1, int(remaining) + 1))
        return max(waits, default=0)


def _record_login_failure(ip_address: str, username: str) -> None:
    now = time.monotonic()
    window = max(60, int(current_app.config.get("LOGIN_IP_WINDOW_SECONDS", 600)))
    failure_events, lock = _login_rate_state()
    with lock:
        for key in _login_rate_keys(ip_address, username):
            events = failure_events[key]
            events.append(now)
            while events and now - events[0] > window:
                events.popleft()


def _clear_login_failures(username: str) -> None:
    # Le succès réinitialise les compteurs du compte sur les IPs précédentes,
    # mais pas les quotas globaux des adresses concernées.
    clear_login_attempts_for_username(username)


def _safe_next_url(target: str | None) -> str:
    if is_strictly_scoped_parent(current_user):
        default_url = (
            url_for("operations.parent_portal")
            if is_feature_enabled("parent_portal")
            else url_for("auth.change_password")
        )
    elif is_multipostes_network_teacher(current_user) and is_feature_enabled("grades"):
        default_url = url_for("grades.grade_entry")
    elif is_feature_enabled("dashboard"):
        default_url = url_for("dashboard.index")
    elif is_feature_enabled("grades") and has_permission(current_user, "grades.view"):
        default_url = url_for("grades.grade_entry")
    elif is_feature_enabled("absences") and has_permission(current_user, "absences.view"):
        default_url = url_for("operations.absences_manage")
    else:
        default_url = url_for("auth.change_password")
    if not target:
        return default_url
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/"):
        return default_url
    return target


def _bind_session_to_user_state(user: User) -> None:
    """Lie la session à la version d'identifiants du compte, pas aux connexions ordinaires."""
    session["user_state"] = f"{user.id}:{user.auth_version}"


@auth_bp.route("/initialisation", methods=["GET", "POST"])
def bootstrap_admin():
    """Assistant d'amorçage lors du tout premier lancement sur une base 100 % vierge."""
    if User.query.count() > 0:
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        full_name = (request.form.get("full_name") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        school_name = (request.form.get("school_name") or "").strip()
        ceb = (request.form.get("ceb") or "").strip()

        errors: list[str] = []
        if len(username) < 3 or " " in username:
            errors.append("L'identifiant doit comporter au moins 3 caractères sans espace.")
        if len(full_name) < 2:
            errors.append("Veuillez indiquer le nom complet de l'administrateur.")
        password_error = password_policy_error(password)
        if password_error:
            errors.append(password_error)
        if password != confirm:
            errors.append("La confirmation du mot de passe ne correspond pas.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/bootstrap_admin.html",
                form_data=request.form,
            )

        ensure_rbac_initialized()
        admin_user = User(
            username=username,
            full_name=full_name,
            role=ROLE_SUPER_ADMIN,
            establishment_id=1,
            is_active=True,
            must_change_password=False,
            last_login_at=utcnow_naive(),
        )
        admin_user.set_password(password)
        db.session.add(admin_user)
        db.session.flush()

        sa_role = Role.query.filter_by(code=ROLE_SUPER_ADMIN).first()
        if sa_role is not None:
            db.session.add(UserRole(user_id=admin_user.id, role_id=sa_role.id))

        settings = EstablishmentSettings.get_singleton()
        est1 = db.session.get(Establishment, 1)
        if school_name:
            settings.school_name = school_name
            if est1 is not None:
                est1.name = school_name
        if ceb:
            settings.ceb = ceb
            if est1 is not None:
                est1.ceb = ceb

        invalidate_rbac_cache()

        record_audit_log(
            "INITIAL_BOOTSTRAP",
            f"Initialisation du premier compte administrateur '{username}' sur base vierge",
            user=admin_user,
            target_type="User",
            target_id=admin_user.id,
            commit=True,
        )

        login_user(admin_user)
        session.permanent = True
        _bind_session_to_user_state(admin_user)
        session["last_activity_ts"] = int(utcnow_naive().timestamp())
        flash(
            "Compte administrateur créé avec succès. Bienvenue dans OviCloud Notes ! "
            "Suivez le guide de configuration ci-dessous pour paramétrer votre école.",
            "success",
        )
        return redirect(url_for("dashboard.index"))

    return render_template("auth/bootstrap_admin.html", form_data={})


@auth_bp.route("/connexion", methods=["GET", "POST"])
def login():
    if User.query.count() == 0:
        return redirect(url_for("auth.bootstrap_admin"))

    if current_user.is_authenticated:
        return redirect(_safe_next_url(None))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        password = request.form.get("password") or ""
        next_url = request.form.get("next") or request.args.get("next")
        client_ip = get_client_ip()
        retry_after = _login_ip_retry_after(client_ip, username)
        if retry_after:
            flash("Trop de tentatives depuis ce poste. Réessayez dans quelques minutes.", "danger")
            return render_template("auth/login.html", next_url=next_url), 429

        user = User.query.filter_by(username=username).first()
        now = utcnow_naive()

        if user is not None and user.is_locked(now):
            record_audit_log(
                "AUTH_LOCKED",
                f"Tentative de connexion sur le compte temporairement verrouillé '{username}'",
                user=user,
                commit=True,
            )
            flash("Identifiant ou mot de passe incorrect, ou compte inactif.", "danger")
            return render_template("auth/login.html", next_url=next_url), 401

        if user is not None and user.is_suspended(now):
            record_audit_log(
                "AUTH_SUSPENDED",
                f"Tentative de connexion sur le compte suspendu '{username}'",
                user=user,
                module="auth",
                status="DENIED",
                commit=True,
            )
            flash("Identifiant ou mot de passe incorrect, ou compte inactif.", "danger")
            return render_template("auth/login.html", next_url=next_url), 401

        if user is None or not user.is_active or not user.check_password(password):
            _record_login_failure(client_ip, username)
            if user is not None:
                user.failed_login_count = (user.failed_login_count or 0) + 1
            record_audit_log(
                "AUTH_FAIL",
                f"Échec d'authentification pour l'identifiant '{username or 'inconnu'}'",
                user=user,
                commit=True,
            )
            flash("Identifiant ou mot de passe incorrect, ou compte inactif.", "danger")
            return render_template("auth/login.html", next_url=next_url), 401

        primary_establishment_id = user.establishment_id or 1
        has_available_secondary_scope = any(
            scope.establishment
            and scope.establishment.is_active
            and not is_establishment_suspended(scope.establishment_id, now)
            for scope in user.extra_establishments
        )
        if (
            not is_super_admin(user)
            and is_establishment_suspended(primary_establishment_id, now)
            and not has_available_secondary_scope
        ):
            record_audit_log(
                "AUTH_ESTABLISHMENT_SUSPENDED",
                f"Tentative de connexion sur le compte '{username}' : établissement temporairement suspendu",
                user=user,
                module="auth",
                status="DENIED",
                establishment_id=primary_establishment_id,
                commit=True,
            )
            flash("L'accès de votre établissement est temporairement suspendu. Contactez le Super administrateur.", "warning")
            return render_template("auth/login.html", next_url=next_url), 403

        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        login_user(user)
        session.permanent = True
        session["last_activity_ts"] = int(now.timestamp())
        record_audit_log(
            "AUTH_LOGIN",
            f"Connexion réussie de '{user.username}' ({user.role})",
            user=user,
            commit=True,
        )
        _bind_session_to_user_state(user)
        _clear_login_failures(username)
        if user.must_change_password:
            return redirect(url_for("auth.change_password"))
        return redirect(_safe_next_url(next_url))

    return render_template(
        "auth/login.html",
        next_url=request.args.get("next", ""),
        is_demo=bool(current_app.config.get("IS_DEMO_MODE")),
    )


@auth_bp.route("/deconnexion", methods=["POST"])
@login_required
def logout():
    record_audit_log(
        "AUTH_LOGOUT",
        f"Déconnexion de '{current_user.username}'",
        commit=True,
    )
    logout_user()
    session.clear()
    flash("Vous avez été déconnecté en toute sécurité.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/mon-mot-de-passe", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if not current_user.check_password(current_pw):
            flash("Le mot de passe actuel est incorrect.", "danger")
            return render_template("auth/change_password.html")
        password_error = password_policy_error(new_pw)
        if password_error:
            flash(password_error, "danger")
            return render_template("auth/change_password.html")
        if new_pw != confirm_pw:
            flash("La confirmation du nouveau mot de passe ne correspond pas.", "danger")
            return render_template("auth/change_password.html")
        if new_pw == current_pw:
            flash("Veuillez choisir un mot de passe différent de l'ancien.", "warning")
            return render_template("auth/change_password.html")

        current_user.set_password(new_pw)
        current_user.must_change_password = False
        record_audit_log(
            "PASSWORD_CHANGE",
            f"Changement de mot de passe effectué par '{current_user.username}'",
            commit=True,
        )
        _bind_session_to_user_state(current_user)
        clear_login_attempts_for_username(current_user.username)
        flash("Votre mot de passe a été mis à jour avec succès.", "success")
        return redirect(_safe_next_url(None))

    return render_template("auth/change_password.html")
