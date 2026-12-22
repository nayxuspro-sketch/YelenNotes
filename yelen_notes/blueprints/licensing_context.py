"""Module de gestion des licences d'utilisation (exclusivement réservé au Super Admin)
et écran de verrouillage / activation matérielle des postes clients."""

from __future__ import annotations

from datetime import datetime
from functools import wraps
import io
import json
from typing import Any, Callable

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user

from yelen_notes.extensions import db
from yelen_notes.models import (
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    LICENSE_TYPES,
    IssuedLicense,
    LicenseFeatureAvailability,
    utcnow_naive,
)
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import (
    get_client_ip,
    is_ajax_or_json_request,
    is_super_admin,
    record_audit_log,
)
from yelen_notes.services.license_feature_service import (
    LICENSE_FEATURES,
    all_feature_codes,
    grouped_feature_matrix,
)
from yelen_notes.services.license_service import (
    LICENSE_TYPE_LABELS,
    LicenseError,
    build_client_school_kit_zip,
    build_ylic_file_content,
    convert_current_installation_to_client,
    evaluate_runtime_license,
    generate_signed_license,
    get_machine_identity,
    install_license_on_machine,
    is_deployment_edition,
    load_publisher_public_key,
    regenerate_publisher_keypair,
    verify_license_token_signature,
)

licensing_bp = Blueprint("licensing", __name__)


def super_admin_only(view_func: Callable) -> Callable:
    """Garantit côté serveur un accès strictement exclusif au rôle SUPER_ADMIN."""

    @wraps(view_func)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not current_user.is_authenticated:
            if is_ajax_or_json_request():
                return jsonify({"ok": False, "error": "Authentification Super Admin requise."}), 401
            return redirect(url_for("auth.login", next=request.full_path))
        if (
            not current_user.is_active
            or current_user.is_suspended()
            or current_user.is_locked()
            or not is_super_admin(current_user)
        ):
            record_audit_log(
                "ACCESS_DENIED",
                f"Accès refusé au module Super Admin des licences ({request.path}) pour {current_user.username}",
                module="licensing",
                status="REFUSED",
                commit=True,
            )
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped


def _current_license_eval():
    from yelen_notes.blueprints.licensing import evaluate_runtime_license as evaluate_license

    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    return evaluate_license(
        paths,
        server_mode=str(current_app.config.get("SERVER_MODE", "monoposte")),
        remote_addr=get_client_ip(),
        force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False)),
        fingerprint_override=current_app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE"),
        authority_url=str(current_app.config.get("LICENSE_AUTHORITY_URL") or "").strip() or None,
        lease_enabled=bool(current_app.config.get("LICENSE_LEASE_ENABLED", False)),
    )


# ============================================================================
# 1. Écran public de verrouillage / activation matérielle du poste client
# ============================================================================
