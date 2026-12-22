"""Administration routes for updates."""

from __future__ import annotations
from functools import wraps
from flask import g
from yelen_notes.blueprints.admin_context import *  # noqa: F401,F403
from yelen_notes.blueprints.admin_context import (
    check_online_update_for_route as check_online_update,
    prepare_frozen_update_for_route as prepare_frozen_update,
    schedule_frozen_update_swap_for_route as schedule_frozen_update_swap,
)


def update_entitlement_required(view_func):
    """Apply distinct signed update rights only when the lease system is explicitly enabled.

    Legacy installations without an authority URL retain their historical update behavior.
    """
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if (
            str(current_app.config.get("LICENSE_AUTHORITY_URL") or "").strip()
            or current_app.config.get("LICENSE_LEASE_ENABLED", False)
        ):
            evaluation = getattr(g, "runtime_license_evaluation", None)
            payload = getattr(evaluation, "license_payload", None)
            rights = payload.get("rights") if isinstance(payload, dict) else None
            if not isinstance(rights, dict) or rights.get("updates") is not True:
                abort(403, description="Cette licence autorise l'utilisation, mais pas la réception des mises à jour.")
        return view_func(*args, **kwargs)

    return wrapped


@admin_bp.route("/mises-a-jour")
@any_permission_required("online_updates.check", "online_updates.install", module="updates")
@update_entitlement_required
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
@update_entitlement_required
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
@update_entitlement_required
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
