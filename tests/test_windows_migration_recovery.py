"""Tests du chemin de migrations PyInstaller et du retour sûr à la révision v1.5.0."""

import sqlite3

import pytest

from yelen_notes.paths import get_migrations_dir
from tools.repair_v150_database_compatibility import (
    NEW_REVISION,
    PREVIOUS_REVISION,
    repair_database,
)


def _make_database(path, revision=NEW_REVISION):
    connection = sqlite3.connect(path)
    connection.executescript(
        "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);"
        "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, auth_version INTEGER NOT NULL);"
    )
    connection.execute("INSERT INTO alembic_version(version_num) VALUES (?)", (revision,))
    connection.execute("INSERT INTO users(id, username, auth_version) VALUES (1, 'admin', 7)")
    connection.commit()
    connection.close()


def test_migration_directory_resolves_pyinstaller_internal_layout(tmp_path):
    program_root = tmp_path / "YELEN-NOTES"
    internal_migrations = program_root / "_internal" / "migrations"
    internal_migrations.mkdir(parents=True)
    (internal_migrations / "env.py").write_text("# migration env", encoding="utf-8")

    assert get_migrations_dir(program_root) == internal_migrations


def test_recovery_preserves_auth_version_and_creates_verified_backup(tmp_path):
    database = tmp_path / "database" / "ecole.db"
    database.parent.mkdir()
    _make_database(database)

    backup = repair_database(database)

    assert backup.is_file()
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (PREVIOUS_REVISION,)
        assert connection.execute("SELECT auth_version FROM users WHERE id = 1").fetchone() == (7,)
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (NEW_REVISION,)
        assert connection.execute("SELECT auth_version FROM users WHERE id = 1").fetchone() == (7,)


def test_recovery_refuses_any_unrecognized_revision_without_mutating_database(tmp_path):
    database = tmp_path / "database" / "ecole.db"
    database.parent.mkdir()
    _make_database(database, revision="unknown")

    with pytest.raises(ValueError, match="Révision Alembic inattendue"):
        repair_database(database)

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("unknown",)
