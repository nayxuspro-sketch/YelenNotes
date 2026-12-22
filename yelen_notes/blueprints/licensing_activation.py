"""License routes for activation."""

from __future__ import annotations
from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403
from yelen_notes.blueprints.licensing_context import (
    _current_license_eval,
)


@licensing_bp.route("/licence/activation", methods=["GET"])
def activation_screen():
    lic_eval = _current_license_eval()
    return render_template(
        "licensing/activate.html",
        lic_eval=lic_eval,
        server_mode=current_app.config.get("SERVER_MODE", "monoposte"),
    )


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
