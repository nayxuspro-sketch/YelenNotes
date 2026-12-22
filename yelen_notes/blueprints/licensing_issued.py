"""License routes for issued."""

from __future__ import annotations
from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403
from yelen_notes.blueprints.licensing_context import (
    _current_license_eval,
)
from yelen_notes.services.license_lease_service import export_lease_response
from yelen_notes.services.license_service import is_deployment_signing_key_compromised


@licensing_bp.route("/administration/licences", methods=["GET"])
@super_admin_only
def manage_licenses():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    lic_eval = _current_license_eval()
    dep_active = is_deployment_edition(
        paths, force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False))
    )
    _pub_n, _pub_e, pub_key_id = load_publisher_public_key(paths)

    issued_list = IssuedLicense.query.order_by(IssuedLicense.issued_at.desc(), IssuedLicense.id.desc()).all()
    last_created_id = session.pop("last_issued_license_id", None)
    last_created = db.session.get(IssuedLicense, int(last_created_id)) if last_created_id else None

    mono_count = sum(
        1 for item in issued_list
        if item.license_type == LICENSE_MONOPOSTE and not item.is_revoked and not item.is_expired
    )
    multi_count = sum(
        1 for item in issued_list
        if item.license_type == LICENSE_MULTIPOSTE and not item.is_revoked and not item.is_expired
    )

    return render_template(
        "admin/licenses.html",
        lic_eval=lic_eval,
        is_deployment_edition=dep_active,
        pub_key_id=pub_key_id,
        signing_key_compromised=is_deployment_signing_key_compromised(paths),
        issued_licenses=issued_list,
        last_created=last_created,
        mono_count=mono_count,
        multi_count=multi_count,
        LICENSE_MONOPOSTE=LICENSE_MONOPOSTE,
        LICENSE_MULTIPOSTE=LICENSE_MULTIPOSTE,
        LICENSE_TYPE_LABELS=LICENSE_TYPE_LABELS,
    )


@licensing_bp.route("/administration/licences/generer", methods=["POST"])
@super_admin_only
def issue_license():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if not is_deployment_edition(
        paths, force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False))
    ):
        flash(
            "Action réservée à la Version de Déploiement du Super Admin (clé privée de signature absente sur ce poste client).",
            "danger",
        )
        return redirect(url_for("licensing.manage_licenses"))

    license_type = (request.form.get("license_type") or "").strip().upper()
    beneficiary_name = (request.form.get("beneficiary_name") or "").strip()
    machine_fingerprint = (request.form.get("machine_fingerprint") or "").strip()
    raw_expires = (request.form.get("expires_at") or "").strip()
    notes = (request.form.get("notes") or "").strip()[:255] or None
    install_here = request.form.get("install_on_current_pc") == "1"

    expires_date = None
    if raw_expires:
        try:
            expires_date = datetime.strptime(raw_expires, "%Y-%m-%d").date()
        except ValueError:
            flash("Format de date d'expiration invalide.", "danger")
            return redirect(url_for("licensing.manage_licenses"))

    try:
        serial, token, payload = generate_signed_license(
            paths,
            license_type=license_type,
            beneficiary_name=beneficiary_name,
            machine_fingerprint=machine_fingerprint,
            expires_at=expires_date,
            updates_entitled=request.form.get("updates_entitled") == "1",
        )
    except LicenseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("licensing.manage_licenses"))

    rec = IssuedLicense(
        license_serial=serial,
        license_type=payload["license_type"],
        beneficiary_name=payload["beneficiary_name"],
        machine_fingerprint=payload["machine_fingerprint"],
        expires_at=expires_date,
        notes=notes,
        license_token=token,
        is_revoked=False,
        issued_by_id=current_user.id,
    )
    db.session.add(rec)
    db.session.flush()

    installed_msg = ""
    if install_here:
        try:
            install_license_on_machine(
                paths,
                token,
                fingerprint_override=current_app.config.get("TEST_MACHINE_FINGERPRINT_OVERRIDE"),
            )
            installed_msg = " et installée sur cet ordinateur"
        except LicenseError as exc:
            flash(
                f"Licence générée ({serial}), mais non installée localement : {exc}",
                "warning",
            )

    record_audit_log(
        "LICENSE_ISSUE",
        (
            f"Émission de la licence {serial} ({payload['license_type']}) pour « {payload['beneficiary_name']} » "
            f"[Empreinte : {payload['machine_fingerprint']}]"
        ),
        module="licensing",
        target_type="IssuedLicense",
        target_id=rec.id,
        commit=True,
    )
    session["last_issued_license_id"] = rec.id
    flash(
        f"Licence {serial} ({LICENSE_TYPE_LABELS.get(payload['license_type'], payload['license_type'])}) "
        f"générée avec succès{installed_msg}.",
        "success",
    )
    return redirect(url_for("licensing.manage_licenses"))


@licensing_bp.route("/administration/licences/bail/exporter", methods=["POST"])
@super_admin_only
def export_signed_lease_file():
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if not is_deployment_edition(
        paths, force_client=bool(current_app.config.get("FORCE_CLIENT_EDITION", False))
    ):
        flash("Seule la Version de Déploiement peut traiter une demande de bail.", "danger")
        return redirect(url_for("licensing.manage_licenses"))
    uploaded = request.files.get("lease_request")
    if uploaded is None or not uploaded.filename:
        flash("Choisissez le fichier de demande de bail reçu du poste client.", "warning")
        return redirect(url_for("licensing.manage_licenses"))
    try:
        response_bytes = export_lease_response(
            paths,
            uploaded.read(64 * 1024 + 1),
            lease_days=int(current_app.config.get("LICENSE_LEASE_DAYS", 30)),
            negative_lease_hours=int(current_app.config.get("LICENSE_NEGATIVE_LEASE_HOURS", 6)),
        )
    except (OSError, ValueError, LicenseError) as exc:
        flash(f"Demande de bail refusée : {exc}", "danger")
        return redirect(url_for("licensing.manage_licenses"))
    return send_file(
        io.BytesIO(response_bytes),
        mimetype="application/json",
        as_attachment=True,
        download_name="reponse_bail_yelen.json",
    )


@licensing_bp.route("/administration/licences/<int:lic_id>/telecharger", methods=["GET"])
@super_admin_only
def download_issued_license(lic_id: int):
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    rec = db.get_or_404(IssuedLicense, lic_id)
    try:
        token, payload = verify_license_token_signature(paths, rec.license_token)
    except LicenseError:
        payload = {
            "serial": rec.license_serial,
            "license_type": rec.license_type,
            "beneficiary_name": rec.beneficiary_name,
            "machine_fingerprint": rec.machine_fingerprint,
            "issued_at": rec.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
        }
        token = rec.license_token

    ylic_bytes = build_ylic_file_content(token, payload)
    filename = f"licence_{rec.license_type.lower()}_{rec.license_serial}.ylic"
    return send_file(
        io.BytesIO(ylic_bytes),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=filename,
    )


@licensing_bp.route("/administration/licences/<int:lic_id>/revoquer", methods=["POST"])
@super_admin_only
def revoke_issued_license(lic_id: int):
    rec = db.get_or_404(IssuedLicense, lic_id)
    if not rec.is_revoked:
        rec.is_revoked = True
        rec.revoked_at = utcnow_naive()
        record_audit_log(
            "LICENSE_REVOKE",
            f"Révocation de la licence {rec.license_serial} ({rec.beneficiary_name} / {rec.machine_fingerprint})",
            module="licensing",
            target_type="IssuedLicense",
            target_id=rec.id,
            commit=True,
        )
        flash(f"La licence {rec.license_serial} a été révoquée.", "warning")
    return redirect(url_for("licensing.manage_licenses"))
