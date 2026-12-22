"""Signed allowlist used to migrate authentic licenses off the exposed legacy RSA key.

The allowlist contains only serials and SHA-256 token digests; it never stores license tokens or
school records. It is signed by the replacement publisher key and can be transferred offline.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading

from yelen_notes.paths import RuntimePaths

LEGACY_ALLOWLIST_SCHEMA = "YELEN-LICENSE-LEGACY-ALLOWLIST-V1"
LEGACY_ALLOWLIST_FILENAME = "legacy_license_allowlist.json"
MAX_ALLOWLIST_BYTES = 16 * 1024 * 1024
MAX_ALLOWLIST_ENTRIES = 200_000
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[int, int, str, frozenset[tuple[str, str]]]] = {}


def _canonical_json(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _allowlist_path(paths: RuntimePaths) -> Path:
    return paths.data_dir / "license" / LEGACY_ALLOWLIST_FILENAME


def _validate_entries(entries: object) -> frozenset[tuple[str, str]]:
    if not isinstance(entries, list) or len(entries) > MAX_ALLOWLIST_ENTRIES:
        raise ValueError("Liste de migration de licences invalide ou trop volumineuse.")
    accepted: set[tuple[str, str]] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Entrée de migration de licence invalide.")
        serial = entry.get("serial")
        digest = entry.get("token_sha256")
        if not isinstance(serial, str) or not serial or len(serial) > 128:
            raise ValueError("Numéro de série de migration invalide.")
        if not isinstance(digest, str) or not _HASH_RE.fullmatch(digest):
            raise ValueError("Empreinte de jeton de migration invalide.")
        pair = (serial, digest)
        if pair in accepted:
            raise ValueError("Entrée de migration de licence dupliquée.")
        accepted.add(pair)
    return frozenset(accepted)


def verify_legacy_license_allowlist(paths: RuntimePaths, raw: bytes | str | dict) -> tuple[dict, frozenset[tuple[str, str]]]:
    """Verify a migration manifest with the currently provisioned publisher public key."""
    from yelen_notes.services.license_service import (
        _b64url_decode,
        _rsa_verify_sha256,
        load_publisher_public_key,
    )

    if isinstance(raw, dict):
        envelope = raw
    else:
        encoded = raw.encode("utf-8") if isinstance(raw, str) else raw
        if len(encoded) > MAX_ALLOWLIST_BYTES:
            raise ValueError("Le fichier de migration dépasse la taille autorisée.")
        envelope = json.loads(encoded.decode("utf-8"))
    if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
        raise ValueError("Fichier de migration de licences mal formé.")
    payload = envelope["payload"]
    if payload.get("schema") != LEGACY_ALLOWLIST_SCHEMA:
        raise ValueError("Version de migration de licences non reconnue.")
    public_n, public_e, key_id = load_publisher_public_key(paths)
    if payload.get("issuer_key_id") != key_id:
        raise ValueError("Le fichier de migration n'a pas été émis par la clé publique installée.")
    signature_text = envelope.get("signature")
    if not isinstance(signature_text, str):
        raise ValueError("Signature de migration absente.")
    try:
        signature = _b64url_decode(signature_text)
    except Exception as exc:
        raise ValueError("Signature de migration illisible.") from exc
    if not _rsa_verify_sha256(_canonical_json(payload), signature, public_n, public_e):
        raise ValueError("Signature du fichier de migration invalide.")
    generated_at = payload.get("generated_at")
    if not isinstance(generated_at, str):
        raise ValueError("Date du fichier de migration invalide.")
    try:
        datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Date du fichier de migration invalide.") from exc
    entries = _validate_entries(payload.get("entries"))
    return payload, entries


def build_legacy_license_allowlist(
    legacy_tokens: list[tuple[str, str]],
    private_key: tuple[int, int, int, str],
    public_key_id: str,
) -> bytes:
    """Build a signed manifest with an uninstalled replacement key pair (rotation utility)."""
    from yelen_notes.services.license_service import _b64url_encode, _rsa_sign_sha256

    n, _e, d, private_key_id = private_key
    if private_key_id != public_key_id:
        raise ValueError("La clé privée et la clé publique de migration ne correspondent pas.")
    entries = [
        {"serial": str(serial), "token_sha256": hashlib.sha256(token.encode("utf-8")).hexdigest()}
        for serial, token in legacy_tokens
    ]
    entries.sort(key=lambda item: (item["serial"], item["token_sha256"]))
    _validate_entries(entries)
    payload = {
        "schema": LEGACY_ALLOWLIST_SCHEMA,
        "issuer_key_id": public_key_id,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entries": entries,
    }
    signature = _rsa_sign_sha256(_canonical_json(payload), n, d)
    envelope = {"payload": payload, "signature": _b64url_encode(signature)}
    encoded = (json.dumps(envelope, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_ALLOWLIST_BYTES:
        raise ValueError("La liste de migration dépasse la taille autorisée.")
    return encoded


def create_legacy_license_allowlist(paths: RuntimePaths, legacy_tokens: list[tuple[str, str]]) -> bytes:
    """Sign existing license-token hashes with the currently installed replacement key."""
    from yelen_notes.services.license_service import (
        load_deployment_private_key_for_signing,
        load_publisher_public_key,
    )

    private = load_deployment_private_key_for_signing(paths)
    _public_n, _public_e, public_key_id = load_publisher_public_key(paths)
    return build_legacy_license_allowlist(legacy_tokens, private, public_key_id)


def import_legacy_license_allowlist(paths: RuntimePaths, raw: bytes | str) -> int:
    """Verify and atomically install the signed allowlist on a migrated client."""
    _payload, entries = verify_legacy_license_allowlist(paths, raw)
    destination = _allowlist_path(paths)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        encoded = raw if isinstance(raw, bytes) else raw.encode("utf-8")
        if len(encoded) > MAX_ALLOWLIST_BYTES:
            raise ValueError("Le fichier de migration dépasse la taille autorisée.")
        temporary.write_bytes(encoded)
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    with _CACHE_LOCK:
        _CACHE.pop(str(destination), None)
    return len(entries)


def legacy_license_is_allowlisted(paths: RuntimePaths, serial: str, token: str) -> bool:
    """Return true only for an exact legacy token named in a valid replacement-key manifest."""
    path = _allowlist_path(paths)
    try:
        stat = path.stat()
    except OSError:
        return False
    cache_key = str(path)
    from yelen_notes.services.license_service import load_publisher_public_key

    _n, _e, current_key_id = load_publisher_public_key(paths)
    cache_record = _CACHE.get(cache_key)
    if cache_record and cache_record[:3] == (stat.st_mtime_ns, stat.st_size, current_key_id):
        entries = cache_record[3]
    else:
        try:
            _payload, entries = verify_legacy_license_allowlist(paths, path.read_bytes())
        except (OSError, ValueError, TypeError, KeyError):
            return False
        with _CACHE_LOCK:
            _CACHE[cache_key] = (stat.st_mtime_ns, stat.st_size, current_key_id, entries)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return (serial, digest) in entries


def reset_legacy_license_allowlist_cache() -> None:
    """Clear the verification cache for tests."""
    with _CACHE_LOCK:
        _CACHE.clear()
