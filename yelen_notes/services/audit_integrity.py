"""Export d'audit chaîné et authentifié pour archivage hors de la base active."""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable

AUDIT_EXPORT_SCHEMA = "OVICLOUD-AUDIT-CHAIN-V1"
_GENESIS = "0" * 64
_ENTRY_FIELDS = (
    "id",
    "created_at",
    "establishment_id",
    "user_id",
    "username",
    "roles",
    "module",
    "action",
    "status",
    "target_type",
    "target_id",
    "ip_address",
    "summary",
)


class AuditIntegrityError(ValueError):
    """Export d'audit incomplet, altéré ou non authentifié."""


def _key_bytes(key: bytes | str) -> bytes:
    raw = key.encode("utf-8") if isinstance(key, str) else key
    if not isinstance(raw, bytes) or len(raw) < 32:
        raise AuditIntegrityError("La clé de vérification de l'audit doit contenir au moins 32 octets.")
    return raw


def derive_audit_export_key(application_secret: bytes | str) -> bytes:
    """Dérive une clé HMAC distincte par domaine depuis le secret aléatoire de l'application."""
    secret = _key_bytes(application_secret)
    return hmac.new(secret, b"OVICLOUD-AUDIT-EXPORT-HMAC-SHA256-V1", hashlib.sha256).digest()


def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _timestamp(value: datetime | date | str | None) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value


def _record_payload(entry: Any) -> dict[str, Any]:
    return {
        "id": int(entry.id),
        "created_at": _timestamp(entry.created_at),
        "establishment_id": entry.establishment_id,
        "user_id": entry.user_id,
        "username": entry.username_snapshot,
        "roles": entry.role_snapshot,
        "module": entry.module,
        "action": entry.action,
        "status": entry.status,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "ip_address": entry.ip_address,
        "summary": entry.summary,
    }


def _entry_mac(key: bytes, previous: str, record: dict[str, Any]) -> str:
    message = b"entry\0" + bytes.fromhex(previous) + _canonical(record)
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _footer_mac(key: bytes, footer: dict[str, Any]) -> str:
    return hmac.new(key, b"footer\0" + _canonical(footer), hashlib.sha256).hexdigest()


def build_audit_chain_export(entries: Iterable[Any], key: bytes | str) -> bytes:
    """Construit un JSONL ascendant, chaîné et signé par HMAC-SHA-256."""
    secret = _key_bytes(key)
    records = sorted((_record_payload(item) for item in entries), key=lambda item: item["id"])
    lines = [{"type": "header", "schema": AUDIT_EXPORT_SCHEMA, "algorithm": "HMAC-SHA-256"}]
    previous = _GENESIS
    last_id = 0
    for record in records:
        if record["id"] <= last_id:
            raise AuditIntegrityError("Identifiants d'audit dupliqués ou non croissants.")
        digest = _entry_mac(secret, previous, record)
        lines.append(
            {"type": "entry", "previous_hmac": previous, "record": record, "hmac": digest}
        )
        previous = digest
        last_id = record["id"]

    footer = {"type": "footer", "count": len(records), "head_hmac": previous}
    lines.append({**footer, "hmac": _footer_mac(secret, footer)})
    return b"\n".join(_canonical(line) for line in lines) + b"\n"


def write_verified_audit_archive(
    payload: bytes, key: bytes | str, destination: str | Path
) -> Path:
    """Écrit un export vérifié sans écraser un fichier d'archive préexistant."""
    target = Path(destination)
    if target.suffix.lower() != ".jsonl" or not target.parent.is_dir():
        raise AuditIntegrityError("La destination doit être un fichier .jsonl dans un dossier existant.")
    verify_audit_chain_export(payload, key)
    temporary_path: Path | None = None
    published = False
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=target.parent, prefix=".audit-archive-", suffix=".tmp", delete=False
        ) as archive_file:
            temporary_path = Path(archive_file.name)
            archive_file.write(payload)
            archive_file.flush()
            os.fsync(archive_file.fileno())
        verify_audit_chain_export(temporary_path.read_bytes(), key)
        try:
            os.link(temporary_path, target)
            published = True
        except FileExistsError as exc:
            raise AuditIntegrityError("L'archive existe déjà; aucun écrasement n'est autorisé.") from exc
        verify_audit_chain_export(target.read_bytes(), key)
    except Exception:
        if published:
            target.unlink(missing_ok=True)
        raise
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return target


def verify_audit_chain_export(payload: bytes, key: bytes | str) -> int:
    """Vérifie le chaînage, les identifiants, le compte final et le HMAC de clôture."""
    secret = _key_bytes(key)
    try:
        lines = [json.loads(line) for line in payload.splitlines()]
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditIntegrityError("Export d'audit JSONL illisible.") from exc
    if len(lines) < 2 or lines[0] != {
        "type": "header",
        "schema": AUDIT_EXPORT_SCHEMA,
        "algorithm": "HMAC-SHA-256",
    }:
        raise AuditIntegrityError("En-tête de l'export d'audit absent ou non reconnu.")

    footer_line = lines[-1]
    footer_fields = {"type", "count", "head_hmac", "hmac"}
    if not isinstance(footer_line, dict) or set(footer_line) != footer_fields:
        raise AuditIntegrityError("Clôture de l'export d'audit absente ou mal formée.")
    footer = {key_name: footer_line[key_name] for key_name in ("type", "count", "head_hmac")}
    if footer["type"] != "footer" or type(footer["count"]) is not int:
        raise AuditIntegrityError("Métadonnées de clôture invalides.")
    if not hmac.compare_digest(str(footer_line["hmac"]), _footer_mac(secret, footer)):
        raise AuditIntegrityError("Authentification HMAC de la clôture invalide.")

    previous = _GENESIS
    last_id = 0
    count = 0
    for line in lines[1:-1]:
        if not isinstance(line, dict) or set(line) != {"type", "previous_hmac", "record", "hmac"}:
            raise AuditIntegrityError("Entrée de l'export d'audit mal formée.")
        record = line["record"]
        if (
            line["type"] != "entry"
            or not isinstance(record, dict)
            or set(record) != set(_ENTRY_FIELDS)
            or type(record.get("id")) is not int
            or record["id"] <= last_id
            or line["previous_hmac"] != previous
        ):
            raise AuditIntegrityError("Ordre, champs ou chaînage des entrées d'audit invalide.")
        expected = _entry_mac(secret, previous, record)
        if not hmac.compare_digest(str(line["hmac"]), expected):
            raise AuditIntegrityError("HMAC invalide : une entrée d'audit a été altérée.")
        previous = expected
        last_id = record["id"]
        count += 1

    if footer["count"] != count or footer["head_hmac"] != previous:
        raise AuditIntegrityError("Compte ou empreinte finale de l'export d'audit incohérent.")
    return count
