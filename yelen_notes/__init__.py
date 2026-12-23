"""Fabrique d'application Flask (Application Factory) de OviCloud Notes."""

from __future__ import annotations

from datetime import date, datetime
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from flask_migrate import upgrade as alembic_upgrade
from flask_wtf.csrf import CSRFError
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix

from yelen_notes.blueprints import register_all_blueprints
from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.config import build_flask_config
from yelen_notes.extensions import csrf, db, login_manager, migrate
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_CONSULTATION,
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    Establishment,
    EstablishmentSettings,
    SchoolYear,
    User,
)
from yelen_notes.paths import RuntimePaths, build_runtime_paths, get_migrations_dir
from yelen_notes.security import (
    enforce_session_security,
    ensure_rbac_initialized,
    get_accessible_years_query,
    get_client_ip,
    get_current_establishment_id,
    get_user_accessible_establishment_ids,
    has_any_permission,
    has_permission,
    is_ajax_or_json_request,
    is_multipostes_network_teacher,
    is_primary_network_teacher,
    is_secondary_network_teacher,
    is_strictly_scoped_parent,
    is_super_admin,
)
from yelen_notes.services.backup_service import create_safe_backup, maybe_trigger_automatic_backup
from yelen_notes.services.calculation_service import format_compact_decimal_fr, format_decimal_fr
from yelen_notes.services.license_feature_service import (
    feature_for_endpoint,
    is_feature_enabled,
)
from yelen_notes.services.license_service import evaluate_runtime_license, is_deployment_edition


class _SecureSessionCookieMiddleware:
    """Ajoute Secure au cookie de session uniquement après négociation HTTPS fiable."""

    def __init__(self, app, cookie_name: str):
        self.app = app
        self.cookie_name = f"{cookie_name}="

    def __call__(self, environ, start_response):
        def secure_cookies(status, headers, exc_info=None):
            if environ.get("wsgi.url_scheme", "http").lower() == "https":
                updated = []
                for name, value in headers:
                    if name.lower() == "set-cookie" and value.startswith(self.cookie_name):
                        attributes = {item.strip().lower() for item in value.split(";")[1:]}
                        if "secure" not in attributes:
                            value = f"{value}; Secure"
                    updated.append((name, value))
                headers = updated
            return start_response(status, headers, exc_info)

        return self.app(environ, secure_cookies)


def _configure_logging(app: Flask, paths: RuntimePaths) -> None:
    log_file = paths.logs_dir / "application.log"
    if not any(isinstance(h, RotatingFileHandler) for h in app.logger.handlers):
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=2 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)
    app.logger.setLevel(logging.INFO)


def _database_migration_is_pending(migrations_dir: Path) -> bool:
    """Compare installed Alembic heads with packaged heads without running a migration."""
    config = migrate.get_config(directory=str(migrations_dir))
    script = ScriptDirectory.from_config(config)
    with db.engine.connect() as connection:
        installed_heads = set(MigrationContext.configure(connection).get_current_heads())
    return installed_heads != set(script.get_heads())


def initialize_database(app: Flask, run_migrations: bool = True) -> None:
    """Initialise ou met à jour le schéma du moteur actif avec sauvegarde préalable."""
    paths: RuntimePaths = app.config["RUNTIME_PATHS"]
    migrations_dir = get_migrations_dir(paths.program_root)

    with app.app_context():
        db_existed = inspect(db.engine).has_table("alembic_version")
        has_migrations = migrations_dir.is_dir() and (migrations_dir / "env.py").is_file()
        if run_migrations and has_migrations:
            backup_required = db_existed
            if db_existed:
                try:
                    backup_required = _database_migration_is_pending(migrations_dir)
                except Exception as exc:
                    # Fail safe: if the migration state cannot be read, keep the pre-migration backup.
                    app.logger.warning("Impossible de comparer les révisions Alembic; sauvegarde conservée : %s", exc)
                    backup_required = True
            if backup_required:
                try:
                    create_safe_backup(
                        paths,
                        app_version=app.config["APP_VERSION"],
                        trigger_type="PRE_MIGRATION",
                        created_by="système",
                        notes="Sauvegarde automatique avant migration du schéma",
                        record_in_db=False,
                    )
                except Exception as exc:
                    app.logger.warning("Échec sauvegarde pré-migration : %s", exc)
                    if db.engine.dialect.name == "postgresql":
                        raise RuntimeError(
                            "Migration PostgreSQL refusée : impossible de créer la sauvegarde pré-migration vérifiée."
                        ) from exc
            alembic_upgrade(directory=str(migrations_dir))
        elif run_migrations and db_existed:
            raise RuntimeError(
                "Scripts de migration absents ou introuvables pour cette installation; "
                f"impossible de vérifier le schéma existant (chemin recherché : {migrations_dir})."
            )
        else:
            db.create_all()

        # Garantir l'existence de la ligne singleton des paramètres généraux (sans préconfigurer de règles pédagogiques)
        if inspect(db.engine).has_table("establishment_settings"):
            EstablishmentSettings.get_singleton()
        ensure_rbac_initialized()


def create_app(
    *,
    runtime_paths: RuntimePaths | None = None,
    server_mode: str = "monoposte",
    config_overrides: dict[str, Any] | None = None,
    auto_init_db: bool = True,
) -> Flask:
    """Crée et configure une instance complète de l'application Flask OviCloud Notes."""
    paths = runtime_paths or build_runtime_paths()
    cfg = build_flask_config(paths, server_mode=server_mode, overrides=config_overrides)
    cfg.setdefault("WTF_CSRF_SSL_STRICT", False)

    app = Flask(
        __name__,
        template_folder=str(paths.templates_dir),
        static_folder=str(paths.static_dir),
        static_url_path="/static",
    )
    app.config.update(cfg)
    trusted_proxy_hops = max(0, min(3, int(app.config.get("TRUSTED_PROXY_HOPS", 0) or 0)))
    if trusted_proxy_hops:
        # N'activer que lorsque le proxy est explicitement configuré et remplace
        # les en-têtes Forwarded; sinon un client LAN pourrait usurper son IP/le schéma.
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app,
            x_for=trusted_proxy_hops,
            x_proto=trusted_proxy_hops,
            x_host=trusted_proxy_hops,
        )
    app.wsgi_app = _SecureSessionCookieMiddleware(
        app.wsgi_app, app.config.get("SESSION_COOKIE_NAME", "session")
    )  # type: ignore[method-assign]

    _configure_logging(app, paths)
    if paths.is_unc_path:
        app.logger.critical(
            "ALERTE ARCHITECTURE : Le répertoire de données pointe vers un partage réseau UNC (%s). "
            "SQLite doit impérativement résider sur un disque local de l'ordinateur serveur.",
            paths.data_dir,
        )

    db.init_app(app)
    migrate.init_app(app, db, directory=str(paths.program_root / "migrations"))
    csrf.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def _load_user(user_id: str) -> User | None:
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    register_all_blueprints(app)

    @app.route("/etat-sante")
    def health_check():
        # Point de sonde consommé localement par run.py : ne pas exposer la version,
        # le mode/licence ou l'état de démonstration aux clients du LAN.
        return jsonify({"ok": True})

    @app.before_request
    def _before_every_request():
        ep = request.endpoint or ""
        if ep == "admin.apply_offline_update_route":
            # Flask 3.1 request-scoped cap: big ONEDIR assets are accepted only on this route.
            request.max_content_length = app.config["MAX_OFFLINE_UPDATE_REQUEST_LENGTH"]
        elif ep == "admin.restore_backup":
            # Logical PostgreSQL archives can be larger than ordinary form uploads.
            request.max_content_length = app.config["MAX_BACKUP_RESTORE_REQUEST_LENGTH"]
        if not ep.startswith("static") and ep not in (
            "health_check",
            "licensing.activation_screen",
            "licensing.activate_submit",
            "licensing.import_legacy_license_migration_file",
            "admin.backups_manage",
            "admin.download_backup",
            "licensing.download_machine_request",
            "licensing.download_lease_request",
            "licensing.import_lease_file",
            "licensing.lease_authority_api",
        ):
            lic_eval = evaluate_runtime_license(
                paths,
                server_mode=str(app.config.get("SERVER_MODE", "monoposte")),
                remote_addr=get_client_ip(),
                force_client=bool(app.config.get("FORCE_CLIENT_EDITION", False)),
                fingerprint_override=app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE"),
                authority_url=str(app.config.get("LICENSE_AUTHORITY_URL") or "").strip() or None,
                lease_enabled=bool(app.config.get("LICENSE_LEASE_ENABLED", False)),
            )
            g.runtime_license_evaluation = lic_eval
            recoverable_login_statuses = {
                "EXPIRED",
                "REVOKED",
                "CLOCK_ROLLBACK",
                "AUTHORITY_UNAVAILABLE",
                "AUTHORITY_CONFIG_INVALID",
                "UNKNOWN",
                "INVALID",
            }
            recovery_login = (
                ep == "auth.login"
                and lic_eval.status_code in recoverable_login_statuses
                and User.query.count() > 0
            )
            if not lic_eval.allowed and not recovery_login:
                if is_ajax_or_json_request():
                    return (
                        jsonify(
                            {
                                "ok": False,
                                "error": lic_eval.reason,
                                "license_status": lic_eval.status_code,
                            }
                        ),
                        403,
                    )
                return redirect(url_for("licensing.activation_screen"))

        # Public, signed-license challenge endpoint is stateless and must remain callable
        # before the school account wizard; it authenticates requests by the license signature.
        if ep in {"licensing.lease_authority_api", "licensing.download_lease_request", "licensing.import_lease_file"}:
            return None

        sec_resp = enforce_session_security()
        if sec_resp is not None:
            return sec_resp
        recovery_endpoints = {"admin.backups_manage", "admin.download_backup"}
        feature_code = None if ep in recovery_endpoints else feature_for_endpoint(ep)
        card_module_parent_disabled = (
            ep.startswith("student_cards.")
            and getattr(current_user, "is_authenticated", False)
            and not is_feature_enabled("student_cards")
        )
        finance_feature_deferred = (
            ep.startswith("operations.")
            and bool(feature_code)
            and feature_code.startswith("accounting.")
        )
        if (
            feature_code
            and getattr(current_user, "is_authenticated", False)
            and not card_module_parent_disabled
            and not finance_feature_deferred
            and not is_feature_enabled(feature_code)
        ):
            abort(403, description="Cette fonctionnalité n’est pas comprise dans la licence active.")
        # Sauvegarde automatique périodique non bloquante sur requêtes GET authentifiées
        if request.method == "GET" and not ep.startswith("static"):
            try:
                maybe_trigger_automatic_backup(paths, app.config["APP_VERSION"])
            except Exception as exc:
                app.logger.warning("Échec sauvegarde automatique périodique : %s", exc)
        return None

    @app.after_request
    def _security_headers_and_cookies(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        # Démarrage en observation : inventaire des ressources avant de bloquer
        # les scripts/styles intégrés encore utilisés par certaines vues.
        response.headers.setdefault(
            "Content-Security-Policy-Report-Only",
            "default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=15552000")
        return response

    # Filtres Jinja2 français
    @app.template_filter("dec_fr")
    def _filter_dec_fr(val, places: int = 2) -> str:
        return format_decimal_fr(val, decimal_places=places)

    @app.template_filter("compact_fr")
    def _filter_compact_fr(val) -> str:
        return format_compact_decimal_fr(val)

    @app.template_filter("date_fr")
    def _filter_date_fr(val: date | datetime | None) -> str:
        if val is None:
            return "—"
        return val.strftime("%d/%m/%Y")

    @app.template_filter("datetime_fr")
    def _filter_datetime_fr(val: datetime | None) -> str:
        if val is None:
            return "—"
        return val.strftime("%d/%m/%Y à %H:%M")

    @app.template_filter("class_titular_display")
    def _filter_class_titular_display(academic_class, fallback: str = "") -> str:
        from yelen_notes.services.class_titular_service import class_titular_display

        return class_titular_display(academic_class, fallback=fallback)

    @app.context_processor
    def _inject_global_template_vars() -> dict[str, Any]:
        from flask_login import current_user as _cu

        settings = None
        nav_years = []
        nav_selected_year = None
        nav_establishments = []
        nav_current_est = None
        try:
            insp = inspect(db.engine)
            if insp.has_table("establishment_settings"):
                settings = EstablishmentSettings.get_singleton()
                if getattr(_cu, "is_authenticated", False):
                    nav_years = get_accessible_years_query(_cu).all()
                    nav_selected_year = get_selected_school_year()
                    if insp.has_table("establishments"):
                        allowed_ests = get_user_accessible_establishment_ids(_cu)
                        if allowed_ests is None:
                            nav_establishments = Establishment.query.filter_by(is_active=True).order_by(Establishment.id).all()
                        elif allowed_ests:
                            nav_establishments = (
                                Establishment.query.filter(
                                    Establishment.id.in_(allowed_ests),
                                    Establishment.is_active.is_(True),
                                )
                                .order_by(Establishment.id)
                                .all()
                            )
                        cur_est_id = get_current_establishment_id(_cu)
                        nav_current_est = db.session.get(Establishment, cur_est_id)
        except Exception:
            pass

        def _can_perm(code: str) -> bool:
            return has_permission(_cu, code) if getattr(_cu, "is_authenticated", False) else False

        def _has_any_perm(*codes: str) -> bool:
            return has_any_permission(_cu, *codes) if getattr(_cu, "is_authenticated", False) else False

        return {
            "app_name": app.config["APP_NAME"],
            "app_version": app.config["APP_VERSION"],
            "schema_version": app.config["SCHEMA_VERSION"],
            "server_mode": app.config["SERVER_MODE"],
            "is_demo_mode": bool(app.config["IS_DEMO_MODE"]),
            "is_unc_warning": paths.is_unc_path,
            "current_establishment": settings,
            "nav_establishments": nav_establishments,
            "nav_current_est": nav_current_est,
            "nav_years": nav_years,
            "nav_selected_year": nav_selected_year,
            "can_perm": _can_perm,
            "has_any_perm": _has_any_perm,
            "feature_enabled": is_feature_enabled,
            "is_parent_only": (is_strictly_scoped_parent(_cu) if getattr(_cu, "is_authenticated", False) else False),
            "is_multipostes_network_teacher": is_multipostes_network_teacher(_cu),
            "is_primary_network_teacher": is_primary_network_teacher(_cu),
            "is_secondary_network_teacher": is_secondary_network_teacher(_cu),
            "is_super_admin_user": (is_super_admin(_cu) if getattr(_cu, "is_authenticated", False) else False),
            "is_deployment_edition": is_deployment_edition(
                paths, force_client=bool(app.config.get("FORCE_CLIENT_EDITION", False))
            ),
            "runtime_license": getattr(g, "runtime_license_evaluation", None),
            "has_network_license": bool(
                getattr(getattr(g, "runtime_license_evaluation", None), "allowed", False)
                and getattr(getattr(g, "runtime_license_evaluation", None), "license_type", None) == "MULTIPOSTE"
            ),
            "ROLE_ADMIN": ROLE_ADMIN,
            "ROLE_DIRECTEUR": ROLE_DIRECTEUR,
            "ROLE_ENSEIGNANT": ROLE_ENSEIGNANT,
            "ROLE_CONSULTATION": ROLE_CONSULTATION,
        }

    # Gestionnaires d'erreurs propres sans fuite de détails techniques (§17 CdC)
    @app.errorhandler(CSRFError)
    def _handle_csrf_error(err: CSRFError):
        if is_ajax_or_json_request():
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Jeton de sécurité CSRF expiré ou manquant. Rechargez la page.",
                    }
                ),
                400,
            )
        return (
            render_template(
                "errors/error.html",
                code=400,
                title="Jeton de sécurité expiré",
                message="Le formulaire est resté inactif trop longtemps ou le jeton CSRF est invalide. "
                "Veuillez revenir à la page précédente et réessayer.",
            ),
            400,
        )

    @app.errorhandler(403)
    def _handle_403(_err):
        if is_ajax_or_json_request():
            return jsonify({"ok": False, "error": "Accès refusé pour votre profil utilisateur."}), 403
        return (
            render_template(
                "errors/error.html",
                code=403,
                title="Accès non autorisé",
                message="Votre profil utilisateur ne dispose pas des droits requis pour effectuer cette opération.",
            ),
            403,
        )

    @app.errorhandler(404)
    def _handle_404(_err):
        if is_ajax_or_json_request():
            return jsonify({"ok": False, "error": "Ressource introuvable."}), 404
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="Page ou élément introuvable",
                message="La page ou l'enregistrement demandé n'existe pas ou n'est plus disponible.",
            ),
            404,
        )

    @app.errorhandler(413)
    def _handle_413(_err):
        return (
            render_template(
                "errors/error.html",
                code=413,
                title="Fichier trop volumineux",
                message=(
                    "Le paquet signé dépasse la limite autorisée (257 Mio)."
                    if request.endpoint == "admin.apply_offline_update_route"
                    else "Le fichier envoyé dépasse la taille maximale autorisée (16 Mo)."
                ),
            ),
            413,
        )

    @app.errorhandler(500)
    def _handle_500(err):
        db.session.rollback()
        app.logger.exception("Erreur interne inattendue : %s", err)
        if is_ajax_or_json_request():
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Une erreur interne est survenue. L'opération a été annulée en toute sécurité.",
                    }
                ),
                500,
            )
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Erreur inattendue de l'application",
                message="Une erreur interne a été enregistrée dans le journal technique. "
                "Aucune donnée n'a été altérée. Vous pouvez reprendre votre travail.",
            ),
            500,
        )

    if auto_init_db:
        initialize_database(app)

    return app
