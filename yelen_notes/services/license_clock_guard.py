"""Détection best-effort d'un recul important de l'horloge locale des licences expirables.

Ce contrôle limite le contournement accidentel ou trivial par retour de l'horloge. Il ne remplace
pas une autorité de temps distante : un administrateur local capable de modifier les fichiers
peut restaurer l'état. Les licences perpétuelles et les installations sans état antérieur restent
compatibles; une nouvelle licence signée réinitialise le point de référence.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import threading

from yelen_notes.paths import RuntimePaths

CLOCK_ROLLBACK_TOLERANCE = timedelta(hours=24)
_CLOCK_STATE_REFRESH_INTERVAL = timedelta(hours=6)
_CLOCK_STATE_SCHEMA = "YELEN-LICENSE-CLOCK-V1"
_CLOCK_STATE_FILENAME = "license_clock_state.json"
_CLOCK_STATE_LOCK = threading.Lock()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _as_utc(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def _license_key(serial: str, machine_fingerprint: str) -> str:
    identity = f"{serial.strip()}|{machine_fingerprint.strip().upper()}".encode("utf-8")
    return hashlib.sha256(identity).hexdigest()


def _state_path(paths: RuntimePaths) -> Path:
    return paths.data_dir / "license" / _CLOCK_STATE_FILENAME


def _write_state(path: Path, license_key: str, seen_at: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": _CLOCK_STATE_SCHEMA,
        "license_key": license_key,
        "last_seen_utc": _as_utc(seen_at).isoformat(timespec="seconds"),
    }
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temporary.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def license_clock_is_trusted(
    paths: RuntimePaths,
    *,
    serial: str,
    machine_fingerprint: str,
    issued_at: str | None,
    now: datetime | None = None,
) -> bool:
    """Return False when the local clock moved back by more than 24 hours.

    The first evaluation establishes a baseline. Small corrections are tolerated. A new signed
    license serial establishes a fresh baseline, providing a support path if the old reference was
    created while the computer clock was incorrectly set. File I/O failures fail open so a
    permissions/anti-virus issue cannot unexpectedly disable an otherwise valid school install.
    """
    current = _as_utc(now or datetime.now(timezone.utc))
    issued = _parse_utc(issued_at)
    if issued is not None and current + CLOCK_ROLLBACK_TOLERANCE < issued:
        return False

    key = _license_key(serial, machine_fingerprint)
    path = _state_path(paths)
    with _CLOCK_STATE_LOCK:
        try:
            state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError, TypeError):
            state = {}

        same_license = (
            isinstance(state, dict)
            and state.get("schema") == _CLOCK_STATE_SCHEMA
            and state.get("license_key") == key
        )
        last_seen = _parse_utc(state.get("last_seen_utc")) if same_license else None
        if last_seen is not None and current + CLOCK_ROLLBACK_TOLERANCE < last_seen:
            return False

        # Do not rewrite on every request; the high-water mark is refreshed at most every six hours.
        if last_seen is None or current - last_seen >= _CLOCK_STATE_REFRESH_INTERVAL:
            try:
                _write_state(path, key, max(current, last_seen) if last_seen else current)
            except OSError:
                # Best-effort defense only; preserve access if storage is temporarily unavailable.
                pass
    return True
