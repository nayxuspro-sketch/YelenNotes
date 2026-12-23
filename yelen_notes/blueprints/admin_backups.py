"""Administration routes for backups."""

from __future__ import annotations
from yelen_notes.blueprints.admin_context import *  # noqa: F401,F403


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


@admin_bp.route("/sauvegardes/<int:record_id>/test-restauration", methods=["POST"])
@permission_required("settings.update", module="settings")
def test_backup_restore_isolated(record_id: int):
    rec = db.get_or_404(BackupRecord, record_id)
    result = test_restore_archive_isolated(Path(rec.file_path))
    if result.is_valid and result.operation == "isolated_restore":
        flash(f"Test de restauration isolé réussi pour « {rec.filename} » : {result.message}", "success")
    elif result.is_valid and result.operation == "snapshot_inspection":
        flash(
            f"Inspection du snapshot réussie pour « {rec.filename} » : {result.message}",
            "warning",
        )
    else:
        flash(f"Échec du test isolé pour « {rec.filename} » : {result.message}", "danger")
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
