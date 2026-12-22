"""License routes for activation."""

from __future__ import annotations
from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403
from yelen_notes.blueprints.licensing_context import (
    _current_license_eval,
)
from yelen_notes.extensions import csrf
from yelen_notes.services.license_service import get_client_license_paths, publisher_key_is_compromised
from yelen_notes.services.license_legacy_migration import import_legacy_license_allowlist
from yelen_notes.services.license_lease_service import (
    create_lease_request,
    import_lease_response,
    issue_license_lease,
)
from yelen_notes.services.license_authority_rate_limit import allow_authority_request


def _lease_feature_enabled() -> bool:
    return bool(
        str(current_app.config.get("LICENSE_AUTHORITY_URL") or "").strip()
        or current_app.config.get("LICENSE_LEASE_ENABLED", False)
    )


@licensing_bp.route("/licence/activation", methods=["GET"])
def activation_screen():
    lic_eval = _current_license_eval()
    return render_template(
        "licensing/activate.html",
        lic_eval=lic_eval,
        server_mode=current_app.config.get("SERVER_MODE", "monoposte"),
        lease_feature_enabled=bool(
            str(current_app.config.get("LICENSE_AUTHORITY_URL") or "").strip()
            or current_app.config.get("LICENSE_LEASE_ENABLED", False)
        ),
        license_migration_available=not publisher_key_is_compromised(current_app.config["RUNTIME_PATHS"]),
    )


@licensing_bp.route("/licence/migration/importer", methods=["POST"])
def import_legacy_license_migration_file():
    """Install a replacement-key-signed allowlist after the new public key is provisioned."""
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if publisher_key_is_compromised(paths):
        abort(404)
    uploaded = request.files.get("migration_file")
    if uploaded is None or not uploaded.filename:
        flash("Choisissez le fichier signé de migration des licences.", "warning")
        return redirect(url_for("licensing.activation_screen"))
    try:
        raw = uploaded.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError("Le fichier de migration dépasse 16 Mio.")
        imported_count = import_legacy_license_allowlist(paths, raw)
    except (OSError, ValueError, TypeError) as exc:
        flash(f"Fichier de migration refusé : {exc}", "danger")
        return redirect(url_for("licensing.activation_screen"))
    flash(f"Migration de confiance importée : {imported_count} licence(s) existante(s) reconnue(s).", "success")
    return redirect(url_for("licensing.activation_screen"))


@licensing_bp.route("/licence/demande-activation.req", methods=["GET"])
def download_machine_request():
    fp_override = current_app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE")
    ident = get_machine_identity(fp_override)
    req_doc = {
        "schema": "YELEN-ACTIVATION-REQUEST-V1",
        "machine_fingerprint": ident.fingerprint,
        "hostname": ident.hostname,
        "os_label": ident.os_label,
        "requested_mode": str(current_app.config.get("SERVER_MODE", "monoposte")).upper(),
        "generated_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    safe_host = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in ident.hostname)[:40]
    filename = f"demande_licence_{safe_host or 'poste'}.req"
    raw = (json.dumps(req_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return send_file(
        io.BytesIO(raw),
        mimetype="application/json",
        as_attachment=True,
        download_name=filename,
    )


@licensing_bp.route("/licence/api/lease", methods=["POST"])
@csrf.exempt
def lease_authority_api():
    """Point d'émission activé explicitement seulement sur le serveur d'autorité."""
    if not current_app.config.get("LICENSE_AUTHORITY_ENABLED", False):
        abort(404)
    request.max_content_length = 64 * 1024
    if request.content_length and request.content_length > 64 * 1024:
        abort(413)
    if not is_deployment_edition(
        current_app.config["RUNTIME_PATHS"],
        force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False)),
    ):
        abort(404)
    allowed, retry_after = allow_authority_request(
        request.remote_addr,
        limit=current_app.config.get("LICENSE_AUTHORITY_RATE_LIMIT", 20),
        window_seconds=current_app.config.get("LICENSE_AUTHORITY_RATE_WINDOW_SECONDS", 900),
    )
    if not allowed:
        response = jsonify({"ok": False, "error": "Trop de demandes. Réessayez plus tard."})
        response.status_code = 429
        response.headers["Retry-After"] = str(retry_after)
        return response
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("license_token"), str) or not isinstance(data.get("nonce"), str):
        return jsonify({"ok": False, "error": "Requête de bail invalide."}), 400
    try:
        envelope = issue_license_lease(
            current_app.config["RUNTIME_PATHS"],
            data["license_token"],
            data["nonce"],
            lease_days=int(current_app.config.get("LICENSE_LEASE_DAYS", 30)),
            negative_lease_hours=int(current_app.config.get("LICENSE_NEGATIVE_LEASE_HOURS", 6)),
        )
    except (LicenseError, ValueError):
        return jsonify({"ok": False, "error": "Licence ou défi invalide."}), 400
    return jsonify(envelope)


@licensing_bp.route("/licence/bail/demande", methods=["GET"])
def download_lease_request():
    if not _lease_feature_enabled():
        abort(404)
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    installed = next((candidate for candidate in get_client_license_paths(paths) if candidate.is_file()), None)
    if installed is None:
        flash("Installez d'abord une licence officielle avant de demander un bail.", "warning")
        return redirect(url_for("licensing.activation_screen"))
    try:
        request_bytes = create_lease_request(paths, installed.read_text(encoding="utf-8"))
    except (OSError, LicenseError, ValueError) as exc:
        flash(f"Impossible de préparer la demande de bail : {exc}", "danger")
        return redirect(url_for("licensing.activation_screen"))
    return send_file(
        io.BytesIO(request_bytes),
        mimetype="application/json",
        as_attachment=True,
        download_name="demande_bail_yelen.json",
    )


@licensing_bp.route("/licence/bail/importer", methods=["POST"])
def import_lease_file():
    if not _lease_feature_enabled():
        abort(404)
    uploaded = request.files.get("lease_file")
    if uploaded is None or not uploaded.filename:
        flash("Choisissez le fichier de réponse de bail à importer.", "warning")
        return redirect(url_for("licensing.activation_screen"))
    try:
        payload = import_lease_response(
            current_app.config["RUNTIME_PATHS"],
            uploaded.read(64 * 1024 + 1),
        )
    except (OSError, ValueError) as exc:
        flash(f"Réponse de bail refusée : {exc}", "danger")
        return redirect(url_for("licensing.activation_screen"))
    if payload.get("status") == "VALID":
        flash("Bail signé importé. Le dernier bail valide est disponible hors ligne.", "success")
    else:
        flash(f"L'autorité a répondu : {payload.get('status')}.", "warning")
    return redirect(url_for("licensing.activation_screen"))


@licensing_bp.route("/licence/activer", methods=["POST"])
def activate_submit():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    fp_override = current_app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE")

    raw_input = ""
    uploaded = request.files.get("license_file")
    if uploaded and uploaded.filename:
        raw_input = uploaded.read().decode("utf-8", errors="replace")
    if not raw_input.strip():
        raw_input = (request.form.get("license_key") or "").strip()

    try:
        payload = install_license_on_machine(
            paths,
            raw_input,
            fingerprint_override=fp_override,
        )
    except LicenseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("licensing.activation_screen"))

    try:
        record_audit_log(
            "LICENSE_ACTIVATE",
            (
                f"Activation de la licence {payload.get('serial')} ({payload.get('license_type')}) "
                f"pour « {payload.get('beneficiary_name')} » sur l'empreinte {payload.get('machine_fingerprint')}"
            ),
            module="licensing",
            commit=True,
        )
    except Exception:
        db.session.rollback()

    recheck = _current_license_eval()
    if not recheck.allowed:
        flash(
            f"Licence installée ({payload.get('serial')}), mais attention : {recheck.reason}",
            "warning",
        )
        return redirect(url_for("licensing.activation_screen"))

    flash(
        f"Licence {LICENSE_TYPE_LABELS.get(str(payload.get('license_type')), '')} activée avec succès "
        f"sur cet ordinateur ({recheck.current_machine_fingerprint}).",
        "success",
    )
    return redirect(url_for("dashboard.index"))
