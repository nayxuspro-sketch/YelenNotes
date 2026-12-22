"""Configuration applicative Flask / SQLAlchemy / Sécurité."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from yelen_notes.paths import RuntimePaths, build_runtime_paths, get_or_create_secret_key, load_ini_config
from yelen_notes.version import APP_NAME, SCHEMA_VERSION, get_app_version


def build_flask_config(
    runtime_paths: RuntimePaths | None = None,
    server_mode: str = "monoposte",
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Génère le dictionnaire de configuration Flask."""
    paths = runtime_paths or build_runtime_paths()
    ini_cfg = load_ini_config(paths.program_root)
    secret_key = get_or_create_secret_key(paths, ini_cfg)
    try:
        trusted_proxy_hops = max(0, min(3, ini_cfg.getint("security", "trusted_proxy_hops", fallback=0)))
    except (ValueError, TypeError):
        trusted_proxy_hops = 0

    try:
        lease_days = max(1, min(30, ini_cfg.getint("licensing", "lease_days", fallback=30)))
    except (ValueError, TypeError):
        lease_days = 30
    try:
        negative_lease_hours = max(1, min(6, ini_cfg.getint("licensing", "negative_lease_hours", fallback=6)))
    except (ValueError, TypeError):
        negative_lease_hours = 6
    try:
        authority_rate_limit = max(1, min(1000, ini_cfg.getint("licensing", "authority_rate_limit", fallback=20)))
    except (ValueError, TypeError):
        authority_rate_limit = 20
    try:
        authority_rate_window_seconds = max(
            60, min(86400, ini_cfg.getint("licensing", "authority_rate_window_seconds", fallback=900))
        )
    except (ValueError, TypeError):
        authority_rate_window_seconds = 900

    sqlite_uri = f"sqlite:///{Path(paths.db_path).as_posix()}"
    from yelen_notes.services.database_engine_service import load_database_settings, postgres_url

    db_settings = load_database_settings(paths.data_dir, secret_key)
    database_uri = postgres_url(db_settings) if db_settings.get("engine") == "postgresql" else sqlite_uri
    engine_options: dict[str, Any] = {"pool_pre_ping": True}
    if db_settings.get("engine") != "postgresql":
        engine_options["connect_args"] = {"timeout": 15, "check_same_thread": False}

    config: dict[str, Any] = {
        "APP_NAME": APP_NAME,
        "APP_VERSION": get_app_version(paths.program_root),
        "SCHEMA_VERSION": SCHEMA_VERSION,
        "SERVER_MODE": server_mode,
        # La synchronisation des baux reste inactive par défaut pour préserver les installations existantes.
        "LICENSE_AUTHORITY_URL": ini_cfg.get("licensing", "authority_url", fallback="").strip(),
        "LICENSE_AUTHORITY_ENABLED": ini_cfg.getboolean("licensing", "authority_enabled", fallback=False),
        "LICENSE_LEASE_ENABLED": ini_cfg.getboolean("licensing", "lease_enabled", fallback=False),
        "LICENSE_LEASE_DAYS": lease_days,
        "LICENSE_NEGATIVE_LEASE_HOURS": negative_lease_hours,
        "LICENSE_AUTHORITY_RATE_LIMIT": authority_rate_limit,
        "LICENSE_AUTHORITY_RATE_WINDOW_SECONDS": authority_rate_window_seconds,
        "IS_DEMO_MODE": paths.is_demo_mode,
        "RUNTIME_PATHS": paths,
        "SECRET_KEY": secret_key,
        "SQLALCHEMY_DATABASE_URI": database_uri,
        "ACTIVE_DATABASE_ENGINE": db_settings.get("engine", "sqlite"),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": engine_options,
        "WTF_CSRF_ENABLED": True,
        "WTF_CSRF_TIME_LIMIT": 14400,  # 4h pour éviter l'expiration brutale en cours de saisie
        "MAX_CONTENT_LENGTH": 66 * 1024 * 1024,  # limites habituelles des formulaires fichier
        "MAX_OFFLINE_UPDATE_REQUEST_LENGTH": 258 * 1024 * 1024,  # asset ONEDIR signé 257 Mio + multipart
        "MAX_BACKUP_RESTORE_REQUEST_LENGTH": 530 * 1024 * 1024,  # archive logique (512 Mio max) + multipart
        "SESSION_COOKIE_NAME": "yelen_notes_session",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": False,
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=12),
        # Waitress est en HTTP par défaut. 1 uniquement derrière un reverse proxy TLS approuvé.
        "TRUSTED_PROXY_HOPS": trusted_proxy_hops,
        "LOGIN_IP_MAX_FAILURES": 20,
        "LOGIN_ACCOUNT_IP_MAX_FAILURES": 5,
        "LOGIN_IP_WINDOW_SECONDS": 600,
        "LOGIN_IP_BLOCK_SECONDS": 300,
        "JSON_AS_ASCII": False,
    }
    if overrides:
        config.update(overrides)
    return config
