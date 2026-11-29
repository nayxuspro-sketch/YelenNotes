"""Safely roll back only the Alembic marker for the additive auth_version migration.

This restores compatibility with a v1.5.0 executable that cannot parse revision 4d5e6f7a8b9c.
The added users.auth_version column and all its values are deliberately preserved; the newer
migration is idempotent and will recognize the column if a later build is started again.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys

NEW_REVISION = "4d5e6f7a8b9c"
PREVIOUS_REVISION = "3c4d5e6f7a8b"


def repair_database(database_path: Path) -> Path:
    """Back up and reset the marker only when the database is exactly at the known revision."""
    database_path = database_path.expanduser().resolve(strict=True)
    if not database_path.is_file():
        raise ValueError(f"La base SQLite n'est pas un fichier : {database_path}")

    backup_dir = database_path.parent.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = backup_dir / f"{database_path.stem}_before_v150_compat_{stamp}{database_path.suffix}"

    source = sqlite3.connect(str(database_path), timeout=10)
    try:
        source.execute("PRAGMA busy_timeout = 10000")
        integrity = source.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError(f"La base SQLite n'est pas intègre; aucune modification : {integrity!r}")

        table_names = {
            row[0]
            for row in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "alembic_version" not in table_names or "users" not in table_names:
            raise ValueError("Schéma inattendu : table alembic_version ou users absente; aucune modification.")
        revision_rows = source.execute("SELECT version_num FROM alembic_version").fetchall()
        if revision_rows != [(NEW_REVISION,)]:
            raise ValueError(
                "Révision Alembic inattendue; aucune modification. "
                f"Attendu {NEW_REVISION}, trouvé {revision_rows!r}."
            )
        user_columns = {row[1] for row in source.execute("PRAGMA table_info(users)")}
        if "auth_version" not in user_columns:
            raise ValueError("Colonne users.auth_version absente; aucune modification.")

        # SQLite's backup API produces a transactionally consistent backup even if WAL is enabled.
        backup = sqlite3.connect(str(backup_path))
        try:
            source.backup(backup)
            backup_result = backup.execute("PRAGMA integrity_check").fetchone()
            if not backup_result or backup_result[0] != "ok":
                backup_path.unlink(missing_ok=True)
                raise ValueError("La sauvegarde de pré-récupération n'a pas passé integrity_check.")
        finally:
            backup.close()

        source.execute("BEGIN IMMEDIATE")
        updated = source.execute(
            "UPDATE alembic_version SET version_num = ? WHERE version_num = ?",
            (PREVIOUS_REVISION, NEW_REVISION),
        ).rowcount
        if updated != 1:
            source.rollback()
            raise ValueError("La révision a changé pendant l'opération; aucune modification conservée.")
        final_revision = source.execute("SELECT version_num FROM alembic_version").fetchall()
        final_integrity = source.execute("PRAGMA integrity_check").fetchone()
        if final_revision != [(PREVIOUS_REVISION,)] or not final_integrity or final_integrity[0] != "ok":
            source.rollback()
            raise RuntimeError("Vérification finale échouée; sauvegarde de pré-récupération conservée.")
        source.commit()
        return backup_path
    finally:
        source.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Rétablit la compatibilité du marqueur Alembic avec YelenNotes v1.5.0. "
            "La colonne auth_version et ses valeurs sont conservées."
        )
    )
    parser.add_argument("database", type=Path, help="Chemin complet vers database/ecole.db")
    args = parser.parse_args(argv)
    try:
        backup_path = repair_database(args.database)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        print(f"ÉCHEC SANS CORRECTION : {exc}", file=sys.stderr)
        return 2
    print(f"Compatibilité v1.5.0 rétablie; sauvegarde créée : {backup_path}")
    print(f"Révision Alembic ramenée à {PREVIOUS_REVISION}; users.auth_version et ses valeurs sont conservés.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
