"""License routes for maintenance."""

from __future__ import annotations
from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403
from yelen_notes.services.license_service import is_deployment_signing_key_compromised


@licensing_bp.route("/administration/licences/kit-client", methods=["GET"])
@super_admin_only
def download_client_kit():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if not is_deployment_edition(
        paths, force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False))
    ):
        abort(403)
    version = str(current_app.config.get("APP_VERSION", "1.2.4"))
    zip_bytes = build_client_school_kit_zip(paths, version)
    record_audit_log(
        "CLIENT_KIT_EXPORT",
        f"Export du Kit Client École (sans clé privée de déploiement) v{version}",
        module="licensing",
        commit=True,
    )
    return send_file(
        io.BytesIO(zip_bytes),
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"YelenNotes-Client-Ecole-v{version}.zip",
    )


@licensing_bp.route("/administration/licences/verrouiller-client", methods=["POST"])
@super_admin_only
def lock_to_client_edition():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    try:
        convert_current_installation_to_client(
            paths,
            server_mode=str(current_app.config.get("SERVER_MODE", "monoposte")),
            fingerprint_override=current_app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE"),
        )
    except LicenseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("licensing.manage_licenses"))

    record_audit_log(
        "EDITION_CONVERT_TO_CLIENT",
        "Conversion de l'installation locale en Poste Client verrouillé (retrait de la clé de déploiement)",
        module="licensing",
        commit=True,
    )
    flash(
        "Cette installation est désormais verrouillée en Poste Client sous licence matérielle. "
        "La clé de déploiement Super Admin a été retirée de ce poste.",
        "success",
    )
    return redirect(url_for("licensing.manage_licenses"))


@licensing_bp.route("/administration/licences/regenerer-cles", methods=["POST"])
@super_admin_only
def regenerate_keys():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if not is_deployment_edition(
        paths, force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False))
    ):
        abort(403)
    if is_deployment_signing_key_compromised(paths):
        flash(
            "Rotation différée : préparez d'abord une migration compatible des licences existantes. "
            "Ne régénérez pas la paire ici, car cela pourrait invalider les postes déjà installés.",
            "danger",
        )
        return redirect(url_for("licensing.manage_licenses"))
    new_key_id = regenerate_publisher_keypair(paths)
    record_audit_log(
        "PUBLISHER_KEY_REGENERATE",
        f"Régénération de la paire de clés maîtresse RSA-2048 ({new_key_id}) par le Super Admin",
        module="licensing",
        commit=True,
    )
    flash(
        f"Nouvelle paire de clés maîtresse RSA-2048 générée ({new_key_id}). "
        "Exportez un nouveau Kit Client École pour les prochains déploiements.",
        "success",
    )
    return redirect(url_for("licensing.manage_licenses"))
