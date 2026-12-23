"""Sauvegardes cohérentes SQLite/PostgreSQL, contrôle d'intégrité et restauration sécurisée."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from yelen_notes.extensions import db
from yelen_notes.models import BackupRecord, EstablishmentSettings, utcnow_naive
from yelen_notes.paths import RuntimePaths
from yelen_notes.security import record_audit_log
from yelen_notes.version import APP_NAME, SCHEMA_VERSION


class BackupError(RuntimeError):
    """Erreur lors d'une opération de sauvegarde ou de restauration."""


@dataclass
class BackupVerification:
    is_valid: bool
    message: str
    manifest: dict
    operation: str = "verification"


MAX_BACKUP_ARCHIVE_MEMBERS = 2048
MAX_BACKUP_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_BACKUP_LOGO_BYTES = 16 * 1024 * 1024
MAX_BACKUP_LIBRARY_FILE_BYTES = 25 * 1024 * 1024
_LIBRARY_BACKUP_PATH_RE = re.compile(
    r"^documents/bibliotheque_pedagogique/[1-9][0-9]*/[0-9a-f]{32}\.(?:pdf|png|jpe?g|mp3|wav|ogg)$"
)


def _validated_backup_members(
    zf: zipfile.ZipFile,
) -> tuple[zipfile.ZipInfo, zipfile.ZipInfo, list[zipfile.ZipInfo], list[zipfile.ZipInfo]]:
    """Accepte la structure de sauvegarde connue et rejette les chemins ZIP dangereux."""
    infos = zf.infolist()
    if not infos or len(infos) > MAX_BACKUP_ARCHIVE_MEMBERS:
        raise BackupError("Archive de sauvegarde vide ou contenant trop d'éléments.")

    seen: set[str] = set()
    total_size = 0
    database_info = None
    manifest_info = None
    database_names = {"database/ecole.db", "database/postgresql.jsonl"}
    logo_infos: list[zipfile.ZipInfo] = []
    library_infos: list[zipfile.ZipInfo] = []

    for info in infos:
        raw_name = info.filename
        name = raw_name
        if (
            not name
            or chr(92) in name
            or name.startswith("/")
            or ":" in name
            or any(ord(char) < 32 for char in name)
        ):
            raise BackupError("Archive rejetée : chemin ou nom de fichier illégal.")

        if info.is_dir() and (
            name not in {"database/", "logos/"}
            or info.file_size != 0
            or info.compress_size != 0
        ):
            raise BackupError("Archive rejetée : dossier ZIP inattendu ou contenant des données.")
        normalized_name = name.casefold()
        if normalized_name in seen:
            raise BackupError("Archive rejetée : membre ZIP dupliqué.")
        seen.add(normalized_name)

        if info.is_dir():
            continue
        if stat.S_ISLNK(info.external_attr >> 16):
            raise BackupError("Archive rejetée : les liens symboliques sont interdits.")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise BackupError("Archive rejetée : méthode de compression non prise en charge.")
        total_size += info.file_size
        if total_size > MAX_BACKUP_UNCOMPRESSED_BYTES:
            raise BackupError("Archive rejetée : taille décompressée supérieure à 512 Mo.")

        if name in database_names:
            if database_info is not None:
                raise BackupError("Archive rejetée : plusieurs fichiers de base de données.")
            database_info = info
        elif name == "manifest.json":
            manifest_info = info
        elif name.startswith("documents/"):
            if (
                not _LIBRARY_BACKUP_PATH_RE.fullmatch(name)
                or info.file_size < 1
                or info.file_size > MAX_BACKUP_LIBRARY_FILE_BYTES
            ):
                raise BackupError("Archive rejetée : chemin ou taille de ressource pédagogique invalide.")
            library_infos.append(info)
        elif name.startswith("logos/"):
            logo_name = name.removeprefix("logos/")
            reserved_names = {
                "con", "prn", "aux", "nul",
                *(f"com{i}" for i in range(1, 10)),
                *(f"lpt{i}" for i in range(1, 10)),
            }
            stem = logo_name.split(".", 1)[0].casefold()
            if (
                not logo_name
                or "/" in logo_name
                or chr(92) in logo_name
                or logo_name in {".", ".."}
                or logo_name.endswith((" ", "."))
                or any(char in '<>:"|?*' for char in logo_name)
                or stem in reserved_names
                or info.file_size > MAX_BACKUP_LOGO_BYTES
            ):
                raise BackupError("Archive rejetée : nom ou taille de logo invalide.")
            logo_infos.append(info)
        else:
            raise BackupError(f"Archive rejetée : membre inattendu ({name}).")

    if database_info is None or manifest_info is None:
        raise BackupError("Archive non reconnue : base ou manifeste manquant.")
    if manifest_info.file_size > 64 * 1024:
        raise BackupError("Archive rejetée : manifeste de sauvegarde trop volumineux.")
    return database_info, manifest_info, logo_infos, library_infos


def _copy_zip_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(info, "r") as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target, length=64 * 1024)


def _add_pedagogical_library_files(zf: zipfile.ZipFile, documents_dir: Path) -> None:
    """Ajoute uniquement des pièces jointes de la bibliothèque aux sauvegardes."""
    library_root = documents_dir / "bibliotheque_pedagogique"
    if not library_root.is_dir():
        return
    root_resolved = library_root.resolve()
    count = 0
    for item in library_root.rglob("*"):
        if item.is_symlink():
            raise BackupError("Sauvegarde refusée : lien symbolique dans la bibliothèque pédagogique.")
        if not item.is_file():
            continue
        try:
            relative = item.resolve().relative_to(root_resolved)
        except ValueError as exc:
            raise BackupError("Sauvegarde refusée : fichier pédagogique hors de son espace.") from exc
        archive_name = f"documents/bibliotheque_pedagogique/{relative.as_posix()}"
        size = item.stat().st_size
        if not _LIBRARY_BACKUP_PATH_RE.fullmatch(archive_name) or size < 1 or size > MAX_BACKUP_LIBRARY_FILE_BYTES:
            raise BackupError("Sauvegarde refusée : fichier pédagogique invalide ou trop volumineux.")
        count += 1
        if count > MAX_BACKUP_ARCHIVE_MEMBERS - 2:
            raise BackupError("Sauvegarde refusée : trop de fichiers pédagogiques.")
        zf.write(item, arcname=archive_name)


def _restore_pedagogical_library_files(
    zf: zipfile.ZipFile, library_infos: list[zipfile.ZipInfo], paths: RuntimePaths
) -> None:
    """Restaure les fichiers sous le seul répertoire de données de la bibliothèque."""
    documents_root = paths.documents_dir.resolve()
    base = (paths.documents_dir / "bibliotheque_pedagogique").resolve()
    if base.parent != documents_root:
        raise BackupError("Restauration refusée : espace de bibliothèque non sécurisé.")
    for info in library_infos:
        relative = Path(info.filename.removeprefix("documents/bibliotheque_pedagogique/"))
        destination = (base / relative).resolve()
        try:
            destination.relative_to(base)
        except ValueError as exc:
            raise BackupError("Restauration refusée : chemin de ressource pédagogique hors limites.") from exc
        _copy_zip_member(zf, info, destination)


def _compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_sqlite_integrity_check(sqlite_file: Path) -> tuple[bool, str]:
    """Exécute `PRAGMA integrity_check;` et `PRAGMA foreign_key_check;` sur un fichier SQLite."""
    if not sqlite_file.is_file():
        return False, "Fichier de base de données introuvable."
    conn = sqlite3.connect(f"file:{sqlite_file.as_posix()}?mode=ro", uri=True, timeout=10)
    try:
        cur = conn.cursor()
        rows = cur.execute("PRAGMA integrity_check;").fetchall()
        status_msg = "; ".join(str(r[0]) for r in rows)
        if len(rows) != 1 or str(rows[0][0]).lower() != "ok":
            return False, f"Échec integrity_check : {status_msg}"
        fk_issues = cur.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_issues:
            return False, f"Violations de clés étrangères détectées ({len(fk_issues)})."
        return True, "ok"
    except sqlite3.Error as exc:
        return False, f"Fichier SQLite illisible ou corrompu : {exc}"
    finally:
        conn.close()


def run_postgresql_integrity_check() -> tuple[bool, str]:
    """Vérifie la connexion active et l'absence de contraintes FK non validées."""
    try:
        with db.engine.connect() as connection:
            connection.execute(db.text("SELECT 1"))
            invalid = connection.execute(db.text(
                "SELECT COUNT(*) FROM pg_constraint WHERE contype = 'f' AND NOT convalidated"
            )).scalar_one()
            if invalid:
                return False, f"Contraintes de clés étrangères non validées : {invalid}."
        return True, "Connexion PostgreSQL et contraintes vérifiées."
    except Exception as exc:
        return False, f"Contrôle PostgreSQL impossible ({type(exc).__name__})."


def run_active_database_integrity_check(paths: RuntimePaths) -> tuple[bool, str]:
    if db.engine.dialect.name == "sqlite":
        return run_sqlite_integrity_check(paths.db_path)
    if db.engine.dialect.name == "postgresql":
        return run_postgresql_integrity_check()
    return False, "Moteur de base non pris en charge."


def resolve_backup_directory(paths: RuntimePaths, custom_dir: str | None = None) -> Path:
    """Détermine le répertoire effectif des sauvegardes (configurable vers clé USB / disque externe)."""
    if custom_dir and custom_dir.strip():
        target = Path(custom_dir.strip()).expanduser()
    else:
        settings = db.session.get(EstablishmentSettings, 1)
        if settings and settings.backup_directory and settings.backup_directory.strip():
            target = Path(settings.backup_directory.strip()).expanduser()
        else:
            target = paths.backups_dir
    target.mkdir(parents=True, exist_ok=True)
    return target


def create_postgresql_backup(
    paths: RuntimePaths,
    *,
    app_version: str = "1.0.0",
    trigger_type: str = "MANUAL",
    created_by: str = "système",
    notes: str | None = None,
    destination_dir: Path | str | None = None,
    record_in_db: bool = True,
) -> Path:
    """Crée une sauvegarde PostgreSQL logique, cohérente et vérifiée sans pg_dump externe."""
    from yelen_notes.services.pg_backup_service import PostgreSQLBackupError, write_postgresql_snapshot

    target_dir = resolve_backup_directory(paths, str(destination_dir) if destination_dir else None)
    now = utcnow_naive()
    stamp = now.strftime("%Y%m%d_%H%M%S_%f")
    archive_name = f"yelen_notes_backup_{trigger_type.lower()}_{stamp}.zip"
    archive_path = target_dir / archive_name

    with tempfile.TemporaryDirectory(prefix="yelen_pg_bkp_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        snapshot = tmp_dir / "postgresql.jsonl"
        try:
            _counts, db_sha256 = write_postgresql_snapshot(db.engine, snapshot)
        except PostgreSQLBackupError as exc:
            raise BackupError(str(exc)) from exc
        manifest = {
            "application": APP_NAME,
            "app_version": app_version,
            "schema_version": SCHEMA_VERSION,
            "database_engine": "postgresql",
            "trigger_type": trigger_type,
            "created_at_utc": now.isoformat(),
            "created_by": created_by,
            "db_sha256": db_sha256,
            "notes": notes or "",
        }
        manifest_path = tmp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(snapshot, arcname="database/postgresql.jsonl")
            zf.write(manifest_path, arcname="manifest.json")
            if paths.logos_dir.is_dir():
                for logo_file in paths.logos_dir.iterdir():
                    if logo_file.is_file() and not logo_file.is_symlink():
                        zf.write(logo_file, arcname=f"logos/{logo_file.name}")
            _add_pedagogical_library_files(zf, paths.documents_dir)

    verification = verify_backup_archive(archive_path)
    if not verification.is_valid:
        archive_path.unlink(missing_ok=True)
        raise BackupError(f"La sauvegarde PostgreSQL n'a pas passé la vérification : {verification.message}")
    if record_in_db:
        db.session.add(BackupRecord(
            filename=archive_name,
            file_path=str(archive_path),
            size_bytes=archive_path.stat().st_size,
            sha256_hash=_compute_sha256(archive_path),
            trigger_type=trigger_type,
            integrity_verified=True,
            app_version=app_version,
            schema_version=SCHEMA_VERSION,
            created_by_username=created_by,
            notes=notes,
        ))
        db.session.commit()
        _prune_old_auto_backups(target_dir)
    return archive_path


def create_safe_backup(
    paths: RuntimePaths,
    *,
    app_version: str = "1.0.0",
    trigger_type: str = "MANUAL",
    created_by: str = "système",
    notes: str | None = None,
    destination_dir: Path | str | None = None,
    record_in_db: bool = True,
) -> Path:
    """Crée une sauvegarde cohérente à chaud selon le moteur actif."""
    if db.engine.dialect.name == "postgresql":
        return create_postgresql_backup(
            paths,
            app_version=app_version,
            trigger_type=trigger_type,
            created_by=created_by,
            notes=notes,
            destination_dir=destination_dir,
            record_in_db=record_in_db,
        )
    if db.engine.dialect.name != "sqlite":
        raise BackupError("Moteur de base non pris en charge pour la sauvegarde.")
    if not paths.db_path.is_file():
        raise BackupError("Aucune base de données SQLite active à sauvegarder.")

    target_dir = resolve_backup_directory(paths, str(destination_dir) if destination_dir else None)
    now = utcnow_naive()
    stamp = now.strftime("%Y%m%d_%H%M%S_%f")
    archive_name = f"yelen_notes_backup_{trigger_type.lower()}_{stamp}.zip"
    archive_path = target_dir / archive_name

    with tempfile.TemporaryDirectory(prefix="yelen_bkp_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        snapshot_db = tmp_dir / "ecole.db"

        # Copie transactionnellement sûre avec l'API SQLite native
        src_conn = sqlite3.connect(str(paths.db_path), timeout=15)
        dst_conn = sqlite3.connect(str(snapshot_db), timeout=15)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        ok, check_msg = run_sqlite_integrity_check(snapshot_db)
        if not ok:
            raise BackupError(f"La sauvegarde générée a échoué au contrôle d'intégrité : {check_msg}")

        db_sha256 = _compute_sha256(snapshot_db)
        manifest = {
            "application": APP_NAME,
            "app_version": app_version,
            "schema_version": SCHEMA_VERSION,
            "trigger_type": trigger_type,
            "created_at_utc": now.isoformat(),
            "created_by": created_by,
            "db_sha256": db_sha256,
            "notes": notes or "",
        }
        manifest_path = tmp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(snapshot_db, arcname="database/ecole.db")
            zf.write(manifest_path, arcname="manifest.json")
            if paths.logos_dir.is_dir():
                for logo_file in paths.logos_dir.iterdir():
                    if logo_file.is_file() and not logo_file.is_symlink():
                        zf.write(logo_file, arcname=f"logos/{logo_file.name}")
            _add_pedagogical_library_files(zf, paths.documents_dir)

    archive_verification = verify_backup_archive(archive_path)
    if not archive_verification.is_valid:
        try:
            archive_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise BackupError(
            f"La sauvegarde produite n'a pas passé la validation complète : {archive_verification.message}"
        )

    archive_sha256 = _compute_sha256(archive_path)
    size_bytes = archive_path.stat().st_size

    if record_in_db:
        rec = BackupRecord(
            filename=archive_name,
            file_path=str(archive_path),
            size_bytes=size_bytes,
            sha256_hash=archive_sha256,
            trigger_type=trigger_type,
            integrity_verified=True,
            app_version=app_version,
            schema_version=SCHEMA_VERSION,
            created_by_username=created_by,
            notes=notes,
        )
        db.session.add(rec)
        db.session.commit()
        _prune_old_auto_backups(target_dir)

    return archive_path


def _prune_old_auto_backups(target_dir: Path) -> None:
    """Conserve les N générations récentes de sauvegardes automatiques (§14 CdC)."""
    settings = db.session.get(EstablishmentSettings, 1)
    keep = max(1, settings.backup_retention_count if settings else 15)
    auto_records = (
        BackupRecord.query.filter_by(trigger_type="AUTO")
        .order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())
        .all()
    )
    for stale in auto_records[keep:]:
        stale_path = Path(stale.file_path)
        if stale_path.is_file() and stale_path.parent.resolve() == target_dir.resolve():
            stale_path.unlink(missing_ok=True)
        db.session.delete(stale)
    if len(auto_records) > keep:
        db.session.commit()


def verify_backup_archive(archive_path: Path) -> BackupVerification:
    """Vérifie l'archive ZIP, l'empreinte SHA-256 et l'intégrité SQLite avant restauration."""
    if not archive_path.is_file():
        return BackupVerification(False, "Fichier de sauvegarde introuvable.", {})

    try:
        with tempfile.TemporaryDirectory(prefix="yelen_verify_") as tmp_str:
            tmp_dir = Path(tmp_str)
            with zipfile.ZipFile(archive_path, "r") as zf:
                database_info, manifest_info, _logo_infos, _library_infos = _validated_backup_members(zf)
                damaged = zf.testzip()
                if damaged:
                    return BackupVerification(False, f"Archive ZIP corrompue ({damaged}).", {})
                extracted_db = tmp_dir / database_info.filename
                extracted_manifest = tmp_dir / "manifest.json"
                _copy_zip_member(zf, database_info, extracted_db)
                _copy_zip_member(zf, manifest_info, extracted_manifest)

            manifest = json.loads(extracted_manifest.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                return BackupVerification(False, "Manifeste de sauvegarde invalide.", {})
            engine_name = manifest.get("database_engine", "sqlite")
            if (engine_name, database_info.filename) not in {
                ("sqlite", "database/ecole.db"),
                ("postgresql", "database/postgresql.jsonl"),
            }:
                return BackupVerification(False, "Le moteur indiqué ne correspond pas au contenu de l'archive.", manifest)
            expected_hash = manifest.get("db_sha256")
            if engine_name == "postgresql" and not expected_hash:
                return BackupVerification(False, "Empreinte SHA-256 manquante pour l'archive PostgreSQL.", manifest)
            if expected_hash:
                if not isinstance(expected_hash, str) or len(expected_hash) != 64:
                    return BackupVerification(False, "Empreinte SHA-256 invalide dans le manifeste.", manifest)
                actual_hash = _compute_sha256(extracted_db)
                if actual_hash != expected_hash:
                    return BackupVerification(
                        False,
                        "Empreinte SHA-256 invalide : le fichier de sauvegarde a été altéré.",
                        manifest,
                    )

            if engine_name == "postgresql":
                from yelen_notes.services.pg_backup_service import PostgreSQLBackupError, inspect_postgresql_snapshot

                try:
                    counts, row_count = inspect_postgresql_snapshot(extracted_db)
                except PostgreSQLBackupError as exc:
                    return BackupVerification(False, str(exc), manifest)
                message = f"Snapshot PostgreSQL valide : {row_count} lignes dans {len(counts)} tables."
            else:
                ok, message = run_sqlite_integrity_check(extracted_db)
                if not ok:
                    return BackupVerification(False, message, manifest)
            return BackupVerification(True, message if engine_name == "postgresql" else "Intégrité vérifiée avec succès.", manifest)
    except BackupError as exc:
        return BackupVerification(False, str(exc), {})
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, ValueError, zlib.error) as exc:
        return BackupVerification(False, f"Archive de sauvegarde invalide : {exc}", {})


def test_restore_archive_isolated(archive_path: Path) -> BackupVerification:
    """Exécute un exercice de récupération dans un répertoire temporaire, sans toucher aux données actives."""
    if not archive_path.is_file():
        return BackupVerification(False, "Fichier de sauvegarde introuvable.", {})

    try:
        with tempfile.TemporaryDirectory(prefix="yelen_restore_drill_") as temporary_root:
            sandbox = Path(temporary_root)
            immutable_archive = sandbox / "source_backup.zip"
            shutil.copyfile(archive_path, immutable_archive)
            pre_check = verify_backup_archive(immutable_archive)
            if not pre_check.is_valid:
                return pre_check

            source_engine = str(pre_check.manifest.get("database_engine", "sqlite")).lower()
            if source_engine == "postgresql":
                # L'inspection du snapshot est hors connexion; aucune restauration
                # PostgreSQL réelle n'est tentée sans instance jetable dédiée.
                return BackupVerification(
                    True,
                    "Snapshot PostgreSQL vérifié hors connexion; aucune restauration PostgreSQL réelle n'a été exécutée.",
                    pre_check.manifest,
                    operation="snapshot_inspection",
                )
            if source_engine != "sqlite":
                return BackupVerification(False, "Moteur de sauvegarde non pris en charge pour le test isolé.", pre_check.manifest)

            with zipfile.ZipFile(immutable_archive, "r") as archive:
                database_info, _manifest_info, logo_infos, library_infos = _validated_backup_members(archive)
                if database_info.filename != "database/ecole.db":
                    return BackupVerification(False, "Fichier SQLite inattendu dans l'archive.", pre_check.manifest)
                extracted_database = sandbox / "source" / "ecole.db"
                _copy_zip_member(archive, database_info, extracted_database)
                for info in logo_infos:
                    _copy_zip_member(archive, info, sandbox / "restored_files" / "logos" / Path(info.filename).name)
                for info in library_infos:
                    _copy_zip_member(archive, info, sandbox / "restored_files" / Path(info.filename))

            isolated_database = sandbox / "isolated_restore" / "ecole.db"
            isolated_database.parent.mkdir(parents=True, exist_ok=True)
            source_connection = sqlite3.connect(str(extracted_database), timeout=15)
            try:
                destination_connection = sqlite3.connect(str(isolated_database), timeout=15)
                try:
                    source_connection.backup(destination_connection)
                finally:
                    destination_connection.close()
            finally:
                source_connection.close()

            integrity_ok, _integrity_message = run_sqlite_integrity_check(isolated_database)
            if not integrity_ok:
                return BackupVerification(
                    False,
                    "Le test de récupération SQLite isolé n'a pas confirmé l'intégrité de la copie temporaire.",
                    pre_check.manifest,
                )
            return BackupVerification(
                True,
                "Restauration de test SQLite isolée réussie; intégrité de la copie temporaire confirmée.",
                pre_check.manifest,
                operation="isolated_restore",
            )
    except BackupError as exc:
        return BackupVerification(False, f"Test de récupération refusé : {exc}", {})
    except (OSError, sqlite3.Error, zipfile.BadZipFile, RuntimeError, EOFError, ValueError, zlib.error) as exc:
        return BackupVerification(False, f"Test de récupération impossible ({type(exc).__name__}).", {})


def restore_from_backup_archive(
    archive_path: Path,
    paths: RuntimePaths,
    *,
    app_version: str = "1.0.0",
    restored_by: str = "admin",
) -> BackupVerification:
    """Snapshotte l'archive avant vérification/restauration pour neutraliser les remplacements concurrents."""
    if not archive_path.is_file():
        raise BackupError("Restauration annulée — fichier de sauvegarde introuvable.")
    with tempfile.TemporaryDirectory(prefix="yelen_restore_source_") as source_tmp:
        snapshot_path = Path(source_tmp) / "source_backup.zip"
        try:
            shutil.copyfile(archive_path, snapshot_path)
        except OSError as exc:
            raise BackupError(f"Impossible de figer l'archive avant restauration : {exc}") from exc
        return _restore_verified_backup_archive(
            snapshot_path,
            paths,
            app_version=app_version,
            restored_by=restored_by,
            source_filename=archive_path.name,
        )


def _restore_verified_backup_archive(
    archive_path: Path,
    paths: RuntimePaths,
    *,
    app_version: str,
    restored_by: str,
    source_filename: str,
) -> BackupVerification:
    """Restaure un snapshot immuable après vérification et sauvegarde pré-restauration."""
    pre_check = verify_backup_archive(archive_path)
    if not pre_check.is_valid:
        raise BackupError(f"Restauration annulée — {pre_check.message}")

    source_engine = pre_check.manifest.get("database_engine", "sqlite")
    active_engine = db.engine.dialect.name
    if source_engine == "postgresql":
        if active_engine != "postgresql":
            raise BackupError("Cette archive PostgreSQL ne peut être restaurée que lorsque PostgreSQL est le moteur actif.")
        create_safe_backup(
            paths,
            app_version=app_version,
            trigger_type="PRE_RESTORE",
            created_by=restored_by,
            notes=f"Sauvegarde PostgreSQL de sécurité avant restauration de {source_filename}",
            record_in_db=False,
        )
        db.session.remove()
        db.engine.dispose()
        from yelen_notes.services.pg_backup_service import PostgreSQLBackupError, restore_postgresql_snapshot
        try:
            with zipfile.ZipFile(archive_path, "r") as zf, tempfile.TemporaryDirectory(prefix="yelen_pg_restore_") as tmp_str:
                database_info, _manifest_info, logo_infos, library_infos = _validated_backup_members(zf)
                if database_info.filename != "database/postgresql.jsonl":
                    raise BackupError("Archive incompatible avec le moteur PostgreSQL actif.")
                snapshot = Path(tmp_str) / "postgresql.jsonl"
                _copy_zip_member(zf, database_info, snapshot)
                restore_postgresql_snapshot(db.engine, snapshot)
                if logo_infos:
                    paths.logos_dir.mkdir(parents=True, exist_ok=True)
                    for info in logo_infos:
                        _copy_zip_member(zf, info, Path(tmp_str) / "logos" / Path(info.filename).name)
                    for logo in (Path(tmp_str) / "logos").iterdir():
                        if logo.is_file():
                            shutil.copy2(logo, paths.logos_dir / logo.name)
                _restore_pedagogical_library_files(zf, library_infos, paths)
        except PostgreSQLBackupError as exc:
            raise BackupError(str(exc)) from exc
        except OSError as exc:
            raise BackupError(f"Opération d'archive PostgreSQL impossible sur un fichier annexe : {exc}. Vérifiez les logos et l'état de la base avant une nouvelle tentative.") from exc
        post_ok, post_msg = run_postgresql_integrity_check()
        if not post_ok:
            raise BackupError(f"Échec du contrôle post-restauration PostgreSQL ({post_msg}).")
        record_audit_log(
            "BACKUP_RESTORE",
            f"Restauration PostgreSQL complète depuis l'archive {source_filename}",
            details={"archive": source_filename, "manifest": pre_check.manifest},
            commit=True,
        )
        return pre_check
    if active_engine != "sqlite":
        raise BackupError("Une archive SQLite ne peut pas être restaurée dans PostgreSQL.")

    # 1. Sauvegarde automatique de sécurité de l'état actuel avant écrasement
    if paths.db_path.is_file():
        create_safe_backup(
            paths,
            app_version=app_version,
            trigger_type="PRE_RESTORE",
            created_by=restored_by,
            notes=f"Sauvegarde de sécurité avant restauration de {source_filename}",
            record_in_db=False,
        )

    # 2. Libérer les connexions SQLAlchemy actives
    db.session.remove()
    db.engine.dispose()

    with tempfile.TemporaryDirectory(prefix="yelen_restore_") as tmp_str:
        tmp_dir = Path(tmp_str)
        with zipfile.ZipFile(archive_path, "r") as zf:
            database_info, _manifest_info, logo_infos, library_infos = _validated_backup_members(zf)
            damaged = zf.testzip()
            if damaged:
                raise BackupError(f"Restauration annulée : archive ZIP corrompue ({damaged}).")
            extracted_db = tmp_dir / "database" / "ecole.db"
            _copy_zip_member(zf, database_info, extracted_db)
            extracted_logos = tmp_dir / "logos"
            for logo_info in logo_infos:
                _copy_zip_member(zf, logo_info, extracted_logos / Path(logo_info.filename).name)

        # 3. Restauration transactionnelle via l'API SQLite native vers la base active
        src_conn = sqlite3.connect(str(extracted_db), timeout=15)
        dst_conn = sqlite3.connect(str(paths.db_path), timeout=15)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        # 4. Restaurer les logos éventuels
        extracted_logos = tmp_dir / "logos"
        if extracted_logos.is_dir():
            paths.logos_dir.mkdir(parents=True, exist_ok=True)
            for item in extracted_logos.iterdir():
                if item.is_file():
                    shutil.copy2(item, paths.logos_dir / item.name)
        if library_infos:
            with zipfile.ZipFile(archive_path, "r") as zf:
                _restore_pedagogical_library_files(zf, library_infos, paths)

    # 5. Contrôle d'intégrité APRÈS restauration (§14 CdC)
    post_ok, post_msg = run_sqlite_integrity_check(paths.db_path)
    if not post_ok:
        raise BackupError(f"Alerte critique : échec du contrôle post-restauration ({post_msg}).")

    record_audit_log(
        "BACKUP_RESTORE",
        f"Restauration complète effectuée depuis l'archive {source_filename}",
        details={"archive": source_filename, "manifest": pre_check.manifest},
        commit=True,
    )
    return pre_check


def maybe_trigger_automatic_backup(paths: RuntimePaths, app_version: str = "1.0.0") -> Path | None:
    """Déclenche une sauvegarde automatique périodique si l'échéance configurée est atteinte."""
    if db.engine.dialect.name not in {"sqlite", "postgresql"}:
        return None
    if db.engine.dialect.name == "sqlite" and not paths.db_path.is_file():
        return None
    settings = db.session.get(EstablishmentSettings, 1)
    if settings is None or not settings.auto_backup_enabled:
        return None

    now = utcnow_naive()
    interval = timedelta(hours=max(1, settings.auto_backup_interval_hours or 24))
    if settings.last_auto_backup_at and (now - settings.last_auto_backup_at) < interval:
        return None

    archive = create_safe_backup(
        paths,
        app_version=app_version,
        trigger_type="AUTO",
        created_by="planificateur",
        notes="Sauvegarde automatique périodique",
        record_in_db=True,
    )
    settings.last_auto_backup_at = now
    db.session.commit()
    return archive
