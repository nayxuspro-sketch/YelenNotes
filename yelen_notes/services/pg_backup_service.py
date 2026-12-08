"""Logische sauvegarde et restauration transactionnelles PostgreSQL via SQLAlchemy/psycopg."""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import MetaData, func, inspect, select, text
from sqlalchemy.engine import Engine

from yelen_notes.extensions import db


class PostgreSQLBackupError(RuntimeError):
    """Sauvegarde PostgreSQL invalide ou impossible."""


MAX_POSTGRES_SNAPSHOT_BYTES = 495 * 1024 * 1024


def _encode(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes | bytearray | memoryview):
        return {"__yelen_type__": "bytes", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, datetime):
        return {"__yelen_type__": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"__yelen_type__": "date", "value": value.isoformat()}
    if isinstance(value, time):
        return {"__yelen_type__": "time", "value": value.isoformat()}
    if isinstance(value, Decimal):
        return {"__yelen_type__": "decimal", "value": str(value)}
    if isinstance(value, UUID):
        return {"__yelen_type__": "uuid", "value": str(value)}
    if isinstance(value, dict):
        return {
            "__yelen_type__": "json_object",
            "value": [[str(key), _encode(item)] for key, item in value.items()],
        }
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    # SQLAlchemy Enum columns are returned as strings by the application's models.
    raise PostgreSQLBackupError(f"Type de donnée non pris en charge pour l'archive ({type(value).__name__}).")


def _decode(value: Any) -> Any:
    if isinstance(value, list):
        return [_decode(item) for item in value]
    if isinstance(value, dict):
        tag = value.get("__yelen_type__")
        raw = value.get("value")
        if tag == "bytes":
            return base64.b64decode(raw, validate=True)
        if tag == "datetime":
            return datetime.fromisoformat(raw)
        if tag == "date":
            return date.fromisoformat(raw)
        if tag == "time":
            return time.fromisoformat(raw)
        if tag == "decimal":
            return Decimal(raw)
        if tag == "uuid":
            return UUID(raw)
        if tag == "json_object":
            return {key: _decode(item) for key, item in raw}
        return {key: _decode(item) for key, item in value.items()}
    return value


def write_postgresql_snapshot(engine: Engine, destination: Path) -> tuple[dict[str, int], str]:
    """Écrit une photographie JSONL cohérente d'une transaction REPEATABLE READ."""
    metadata: MetaData = db.metadata
    tables = metadata.sorted_tables
    counts: dict[str, int] = {}
    written = 0

    def emit(output, document: dict[str, Any]) -> None:
        nonlocal written
        payload = (json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        written += len(payload)
        if written > MAX_POSTGRES_SNAPSHOT_BYTES:
            raise PostgreSQLBackupError("Sauvegarde PostgreSQL trop volumineuse (limite logique : 495 Mio, logos inclus dans le plafond d'archive 512 Mio).")
        output.write(payload)

    try:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                for table in tables:
                    counts[table.name] = int(connection.execute(select(func.count()).select_from(table)).scalar_one())
                with destination.open("wb") as output:
                    versions = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version")).all()]
                    if not versions:
                        raise PostgreSQLBackupError("Version Alembic absente; sauvegarde PostgreSQL refusée.")
                    header = {
                        "format": "YELEN-POSTGRESQL-JSONL-V1",
                        "tables": [table.name for table in tables],
                        "counts": counts,
                        "alembic_versions": versions,
                    }
                    emit(output, header)
                    for table in tables:
                        result = connection.execution_options(yield_per=500).execute(select(table)).mappings()
                        for row in result:
                            document = {"table": table.name, "row": {key: _encode(value) for key, value in row.items()}}
                            emit(output, document)
        return counts, _sha256(destination)
    except PostgreSQLBackupError:
        raise
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise PostgreSQLBackupError(f"Lecture PostgreSQL impossible ({type(exc).__name__}).") from exc


def inspect_postgresql_snapshot(source: Path, metadata: MetaData | None = None) -> tuple[dict[str, int], int]:
    """Valide strictement l'en-tête, les tables, les colonnes et le nombre de lignes de l'archive."""
    metadata = metadata or db.metadata
    expected_tables = [table.name for table in metadata.sorted_tables]
    counts: dict[str, int] | None = None
    seen_counts: dict[str, int] = {}
    rows = 0
    table_positions = {name: index for index, name in enumerate(expected_tables)}
    last_table_position = -1
    try:
        with source.open("r", encoding="utf-8") as file:
            first = file.readline()
            header = json.loads(first)
            if header.get("format") != "YELEN-POSTGRESQL-JSONL-V1" or header.get("tables") != expected_tables:
                raise PostgreSQLBackupError("Structure ou version de schéma de l'archive PostgreSQL incompatible.")
            counts = header.get("counts")
            alembic_versions = header.get("alembic_versions")
            if not isinstance(alembic_versions, list) or not alembic_versions or not all(isinstance(item, str) for item in alembic_versions):
                raise PostgreSQLBackupError("Révision Alembic manquante dans l'archive.")
            if not isinstance(counts, dict) or set(counts) != set(expected_tables):
                raise PostgreSQLBackupError("Comptages de tables manquants dans l'archive.")
            tables = {table.name: table for table in metadata.sorted_tables}
            for line_number, line in enumerate(file, 2):
                try:
                    document = json.loads(line)
                except ValueError as exc:
                    raise PostgreSQLBackupError(f"Ligne JSON invalide dans l'archive (ligne {line_number}).") from exc
                table_name = document.get("table")
                table = tables.get(table_name)
                row = document.get("row")
                if table is None or not isinstance(row, dict):
                    raise PostgreSQLBackupError(f"Enregistrement de table inconnu (ligne {line_number}).")
                position = table_positions[table_name]
                if position < last_table_position:
                    raise PostgreSQLBackupError("Ordre des tables invalide dans l'archive logique PostgreSQL.")
                last_table_position = position
                expected_columns = set(table.columns.keys())
                if set(row) != expected_columns:
                    raise PostgreSQLBackupError(f"Colonnes invalides pour la table {table_name}.")
                # Validate tagged types and base64 without connecting to PostgreSQL.
                for value in row.values():
                    _decode(value)
                seen_counts[table_name] = seen_counts.get(table_name, 0) + 1
                rows += 1
        assert counts is not None
        normalized = {name: int(count) for name, count in counts.items()}
        if any(count < 0 for count in normalized.values()) or normalized != {name: seen_counts.get(name, 0) for name in expected_tables}:
            raise PostgreSQLBackupError("Les comptages annoncés ne correspondent pas aux données de l'archive.")
        return normalized, rows
    except PostgreSQLBackupError:
        raise
    except Exception as exc:
        raise PostgreSQLBackupError("Données d'archive PostgreSQL illisibles ou incomplètes.") from exc


def restore_postgresql_snapshot(engine: Engine, source: Path, metadata: MetaData | None = None) -> dict[str, int]:
    """Remplace toutes les tables applicatives dans une transaction PostgreSQL unique."""
    metadata = metadata or db.metadata
    expected_counts, _ = inspect_postgresql_snapshot(source, metadata)
    tables = metadata.sorted_tables
    with source.open("r", encoding="utf-8") as snapshot_file:
        header = json.loads(next(snapshot_file))
    try:
        with engine.begin() as connection:
            actual_tables = set(inspect(connection).get_table_names())
            expected_tables = {table.name for table in tables} | {"alembic_version"}
            missing_tables = expected_tables - actual_tables
            unexpected_tables = actual_tables - expected_tables
            if missing_tables or unexpected_tables:
                raise PostgreSQLBackupError(
                    "Schéma PostgreSQL différent du schéma YelenNotes "
                    f"(manquantes={sorted(missing_tables)}, non prises en charge={sorted(unexpected_tables)})."
                )
            active_versions = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version")).all()]
            archive_versions = header.get("alembic_versions", [])
            if sorted(active_versions) != sorted(archive_versions):
                raise PostgreSQLBackupError(
                    "La révision Alembic de l'archive ne correspond pas à la base active; "
                    "restauration refusée pour éviter une incompatibilité de schéma."
                )
            connection.execute(text("SET CONSTRAINTS ALL DEFERRED"))
            preparer = connection.dialect.identifier_preparer
            quoted_tables = ", ".join(preparer.quote(table.name) for table in tables)
            if quoted_tables:
                connection.execute(text(f"TRUNCATE TABLE {quoted_tables} RESTART IDENTITY"))

            actual_counts = {table.name: 0 for table in tables}
            pending_table: str | None = None
            pending: list[dict[str, Any]] = []

            def flush() -> None:
                nonlocal pending
                if pending_table is not None and pending:
                    table = metadata.tables[pending_table]
                    connection.execute(table.insert(), pending)
                    actual_counts[pending_table] += len(pending)
                    pending = []

            with source.open("r", encoding="utf-8") as file:
                header = json.loads(next(file))
                for line in file:
                    document = json.loads(line)
                    name = document["table"]
                    if pending_table is not None and pending_table != name:
                        flush()
                    pending_table = name
                    pending.append({key: _decode(value) for key, value in document["row"].items()})
                    if len(pending) >= 500:
                        flush()
                flush()

            if actual_counts != expected_counts:
                raise PostgreSQLBackupError("Restauration incomplète : les comptages par table diffèrent.")
            versions = header.get("alembic_versions", [])
            connection.execute(text("DELETE FROM alembic_version"))
            connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:version)"),
                [{"version": version} for version in versions],
            )
            for table in tables:
                primary_key = list(table.primary_key.columns)
                if len(primary_key) != 1 or getattr(primary_key[0].type, "python_type", None) is not int:
                    continue
                sequence = connection.execute(
                    text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                    {"table_name": table.name, "column_name": primary_key[0].name},
                ).scalar_one_or_none()
                if sequence:
                    quoted_table = preparer.quote(table.name)
                    quoted_column = preparer.quote(primary_key[0].name)
                    connection.execute(
                        text(
                            "SELECT setval(CAST(:sequence AS regclass), "
                            f"COALESCE((SELECT MAX({quoted_column}) FROM {quoted_table}), 1), "
                            f"EXISTS (SELECT 1 FROM {quoted_table}))"
                        ),
                        {"sequence": sequence},
                    )
            invalid_constraints = connection.execute(text(
                "SELECT COUNT(*) FROM pg_constraint WHERE contype = 'f' AND NOT convalidated"
            )).scalar_one()
            if invalid_constraints:
                raise PostgreSQLBackupError("Une contrainte de clé étrangère est non validée après restauration.")
            connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        return actual_counts
    except PostgreSQLBackupError:
        raise
    except Exception as exc:
        raise PostgreSQLBackupError(f"Restauration PostgreSQL annulée et transaction annulée ({type(exc).__name__}).") from exc


def _sha256(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
