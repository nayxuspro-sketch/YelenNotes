"""Configuration protégée et migration contrôlée des moteurs SQL."""
from __future__ import annotations

import base64
import ipaddress
import json
import os
import socket
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import MetaData, create_engine, inspect, select, text
from sqlalchemy.engine import URL

from yelen_notes.extensions import db


CONFIG_FILENAME = "database-engine.json"


class DatabaseEngineError(RuntimeError):
    """Configuration ou migration de moteur SQL impossible."""


def _cipher(secret_key: str | bytes) -> Fernet:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"YelenNotes database settings v1", info=b"db-config").derive(
        secret_key.encode("utf-8") if isinstance(secret_key, str) else secret_key
    )
    return Fernet(base64.urlsafe_b64encode(key))


def _settings_path(data_dir: Path) -> Path:
    return Path(data_dir) / CONFIG_FILENAME


def load_database_settings(data_dir: Path, secret_key: str | bytes) -> dict[str, Any]:
    path = _settings_path(data_dir)
    if not path.exists():
        return {"engine": "sqlite"}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        engine = payload.get("engine", "sqlite")
        if engine == "sqlite":
            return {"engine": "sqlite"}
        if engine != "postgresql" or not payload.get("encrypted"):
            raise DatabaseEngineError("Configuration PostgreSQL invalide. La base SQLite reste inchangée.")
        data = json.loads(_cipher(secret_key).decrypt(payload["encrypted"].encode()).decode("utf-8"))
        data["engine"] = "postgresql"
        return data
    except (OSError, ValueError, KeyError, InvalidToken) as exc:
        raise DatabaseEngineError("Impossible de déchiffrer la configuration PostgreSQL. Vérifiez la clé secrète de l’installation.") from exc


def save_postgresql_settings(data_dir: Path, secret_key: str | bytes, values: dict[str, Any]) -> None:
    path = _settings_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    encrypted = _cipher(secret_key).encrypt(json.dumps(values, ensure_ascii=False).encode("utf-8")).decode("ascii")
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"engine": "postgresql", "encrypted": encrypted}), encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(path)


def postgres_url(values: dict[str, Any]) -> URL:
    host = str(values["host"]).strip()
    local_host = host.casefold() == "localhost"
    try:
        local_host = local_host or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    query = {"connect_timeout": "5", "application_name": "YelenNotes"}
    if not local_host:
        # Never send PostgreSQL credentials over a cleartext remote TCP connection.
        query["sslmode"] = "require"
    return URL.create(
        "postgresql+psycopg",
        username=values["username"],
        password=values["password"],
        host=host,
        port=int(values.get("port", 5432)),
        database=values["database"],
        query=query,
    )


def check_postgresql(values: dict[str, Any]) -> str:
    try:
        host = str(values["host"]).strip()
        port = int(values.get("port", 5432))
        if not host or not 1 <= port <= 65535:
            raise DatabaseEngineError("Hôte ou port PostgreSQL invalide.")
        with socket.create_connection((host, port), timeout=4):
            pass
        engine = create_engine(postgres_url(values), pool_pre_ping=True)
        try:
            with engine.connect() as connection:
                version = connection.execute(text("SELECT version()" )).scalar_one()
                return str(version).split(",", 1)[0]
        finally:
            engine.dispose()
    except DatabaseEngineError:
        raise
    except Exception as exc:
        # Exception strings from DBAPIs can include the connection URL/password.
        raise DatabaseEngineError(f"Connexion PostgreSQL impossible ({type(exc).__name__}). Vérifiez le service, l'hôte, le port, la base et les identifiants.") from exc


def migrate_sqlite_to_postgresql(values: dict[str, Any]) -> dict[str, int]:
    """Copie atomiquement les tables SQLAlchemy vers une base PostgreSQL vide, sans toucher SQLite."""
    source_engine = db.engine
    if source_engine.dialect.name != "sqlite":
        raise DatabaseEngineError("La migration guidée est uniquement disponible depuis SQLite.")

    target = create_engine(postgres_url(values), pool_pre_ping=True)
    target_created = False
    try:
        with target.connect() as conn:
            inspector = inspect(conn)
            existing_tables = set(inspector.get_table_names())
            if existing_tables:
                raise DatabaseEngineError("La base PostgreSQL cible n'est pas vide. Aucune donnée n'a été modifiée.")

        metadata: MetaData = db.metadata
        all_source_tables = set(inspect(source_engine).get_table_names())
        if "alembic_version" not in all_source_tables:
            raise DatabaseEngineError("La base SQLite ne contient pas de version Alembic vérifiable; migration refusée.")
        with source_engine.connect() as source:
            alembic_versions = [row[0] for row in source.execute(text("SELECT version_num FROM alembic_version")).all()]
        if not alembic_versions:
            raise DatabaseEngineError("Aucune version de schéma enregistrée dans SQLite; migration refusée.")
        source_tables = all_source_tables - {"alembic_version"}
        known_tables = set(metadata.tables)
        unexpected = source_tables - known_tables
        if unexpected:
            raise DatabaseEngineError("Tables SQLite non reconnues : " + ", ".join(sorted(unexpected)))

        target_created = True
        metadata.create_all(target)
        with target.begin() as destination:
            destination.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            destination.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:version)"),
                [{"version": version} for version in alembic_versions],
            )
        counts: dict[str, int] = {}
        with source_engine.connect() as source, target.begin() as destination:
            for table in metadata.sorted_tables:
                if table.name not in source_tables:
                    continue
                result = source.execute(select(table)).mappings()
                copied = 0
                while batch := result.fetchmany(500):
                    # SQLAlchemy's model types handle SQLite boolean/int conversions.
                    destination.execute(table.insert(), [dict(row) for row in batch])
                    copied += len(batch)
                counts[table.name] = copied
            # Restore generated integer IDs to avoid collisions on subsequent inserts.
            for table in metadata.sorted_tables:
                if table.name not in counts:
                    continue
                pk = list(table.primary_key.columns)
                if len(pk) == 1 and getattr(pk[0].type, "python_type", None) is int:
                    sequence = destination.execute(
                        text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                        {"table_name": table.name, "column_name": pk[0].name},
                    ).scalar_one_or_none()
                    if sequence:
                        quoted_table = '"' + table.name.replace('"', '""') + '"'
                        quoted_column = '"' + pk[0].name.replace('"', '""') + '"'
                        destination.execute(
                            text(
                                "SELECT setval(CAST(:sequence AS regclass), "
                                f"COALESCE((SELECT MAX({quoted_column}) FROM {quoted_table}), 1), "
                                f"EXISTS (SELECT 1 FROM {quoted_table}))"
                            ),
                            {"sequence": sequence},
                        )

        with target.connect() as conn:
            inspector = inspect(conn)
            for name, expected in counts.items():
                actual = conn.execute(text(f'SELECT count(*) FROM "{name.replace(chr(34), chr(34)*2)}"')).scalar_one()
                if actual != expected:
                    raise DatabaseEngineError(f"Validation échouée pour {name}: {actual}/{expected} lignes.")
            actual_fk_count = conn.execute(text(
                "SELECT COUNT(*) FROM information_schema.table_constraints "
                "WHERE constraint_type = 'FOREIGN KEY' AND table_schema = current_schema()"
            )).scalar_one()
            expected_fk_count = sum(len(table.foreign_key_constraints) for table in metadata.sorted_tables)
            if actual_fk_count != expected_fk_count:
                raise DatabaseEngineError(
                    f"Schéma PostgreSQL incomplet : {actual_fk_count}/{expected_fk_count} contraintes de clés étrangères."
                )
        return counts
    except DatabaseEngineError:
        if target_created:
            try:
                with target.begin() as cleanup:
                    cleanup.execute(text("DROP TABLE IF EXISTS alembic_version"))
                db.metadata.drop_all(target)
            except Exception:
                pass
        raise
    except Exception as exc:
        if target_created:
            try:
                with target.begin() as cleanup:
                    cleanup.execute(text("DROP TABLE IF EXISTS alembic_version"))
                db.metadata.drop_all(target)
            except Exception:
                pass
        raise DatabaseEngineError(f"Migration annulée ({type(exc).__name__}). SQLite reste intacte; la base cible peut être nettoyée manuellement.") from exc
    finally:
        target.dispose()
