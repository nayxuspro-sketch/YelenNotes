from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from yelen_notes.extensions import db
from yelen_notes.services.backup_service import (
    test_restore_archive_isolated as run_isolated_restore_test,
    verify_backup_archive,
)
from yelen_notes.services.pg_backup_service import (
    PostgreSQLBackupError,
    _decode,
    _encode,
    inspect_postgresql_snapshot,
    write_postgresql_snapshot,
)


def test_postgresql_backup_value_codec_preserves_supported_types():
    values = {
        "when": datetime(2026, 11, 25, 12, 30, tzinfo=timezone.utc),
        "date": date(2026, 11, 25),
        "time": time(12, 30),
        "amount": Decimal("1234.5600"),
        "blob": b"\x00\xff Yelen",
        "uuid": UUID("12345678-1234-5678-1234-567812345678"),
        "json": {"items": [1, True, None, {"__yelen_type__": "date", "value": "user data"}]},
    }
    restored = _decode(_encode(values))
    assert restored == values


def _write_empty_snapshot(path: Path, *, bad_count: bool = False) -> str:
    tables = [table.name for table in db.metadata.sorted_tables]
    counts = {name: 0 for name in tables}
    if bad_count:
        counts[tables[0]] = 1
    header = {
        "format": "YELEN-POSTGRESQL-JSONL-V1",
        "tables": tables,
        "counts": counts,
        "alembic_versions": ["r8b9c0d1e2f3"],
    }
    path.write_text(json.dumps(header) + "\n", encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_postgresql_snapshot_archive_is_verified_without_a_running_server(app, tmp_path):
    with app.app_context():
        snapshot = tmp_path / "postgresql.jsonl"
        digest = _write_empty_snapshot(snapshot)
        counts, total = inspect_postgresql_snapshot(snapshot)
        assert total == 0
        assert all(value == 0 for value in counts.values())

        manifest = {"database_engine": "postgresql", "db_sha256": digest}
        archive = tmp_path / "pg-backup.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(snapshot, "database/postgresql.jsonl")
            bundle.writestr("manifest.json", json.dumps(manifest))
        result = verify_backup_archive(archive)
        assert result.is_valid is True
        assert result.manifest["database_engine"] == "postgresql"

        # For PostgreSQL we deliberately report inspection, not a real restore into a disposable server.
        isolated_result = run_isolated_restore_test(archive)
        assert isolated_result.is_valid is True
        assert isolated_result.operation == "snapshot_inspection"
        assert "aucune restauration PostgreSQL réelle" in isolated_result.message


def test_postgresql_snapshot_rejects_inconsistent_row_counts(app, tmp_path):
    with app.app_context():
        snapshot = tmp_path / "inconsistent.jsonl"
        _write_empty_snapshot(snapshot, bad_count=True)
        import pytest

        with pytest.raises(PostgreSQLBackupError, match="comptages"):
            inspect_postgresql_snapshot(snapshot)


def test_postgresql_snapshot_writer_streams_current_application_rows(app, tmp_path):
    class _ConnectionProxy:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            self.connection.close()

        def execution_options(self, **_options):
            # SQLite is used here only as a local serialization test fixture.
            return self.connection

    class _EngineProxy:
        def __init__(self, engine):
            self.engine = engine

        def connect(self):
            return _ConnectionProxy(self.engine.connect())

    with app.app_context():
        output = tmp_path / "snapshot.jsonl"
        counts, digest = write_postgresql_snapshot(_EngineProxy(db.engine), output)
        parsed_counts, total = inspect_postgresql_snapshot(output)
        assert counts == parsed_counts
        assert sum(counts.values()) == total
        assert digest == hashlib.sha256(output.read_bytes()).hexdigest()
