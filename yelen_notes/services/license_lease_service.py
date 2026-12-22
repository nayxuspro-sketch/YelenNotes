"""Baux de licence signés pour les clients configurés avec une autorité HTTPS.

Opt-in : sans URL d'autorité, le chemin historique reste utilisé. Les réponses sont signées avec
la clé privée de licence du Super Admin et peuvent être mises en cache jusqu'à 30 jours hors ligne.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
import secrets
import threading
import time as monotonic_time
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from yelen_notes.paths import RuntimePaths

LEASE_SCHEMA = "YELEN-LICENSE-LEASE-V1"
LEASE_REQUEST_SCHEMA = "YELEN-LICENSE-LEASE-REQUEST-V1"
LEASE_MAX_DAYS = 30
LEASE_MAX_CLOCK_SKEW = timedelta(minutes=5)
_NETWORK_CACHE_SECONDS = 15 * 60
_MAX_PROTOCOL_FILE_BYTES = 64 * 1024
_CACHE_LOCK = threading.Lock()
_NETWORK_CACHE: dict[str, tuple[float, dict]] = {}


def _remember_network_result(cache_key: str, now_mono: float, result: dict, payload: dict | None = None) -> None:
    deadline = now_mono + _NETWORK_CACHE_SECONDS
    if payload is not None:
        valid_until = _parse_utc(payload.get("valid_until"))
        if valid_until is not None:
            deadline = min(deadline, now_mono + max(0.0, (valid_until - _utc_now()).total_seconds()))
        result["payload"] = payload
    with _CACHE_LOCK:
        _NETWORK_CACHE[cache_key] = (deadline, result)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _canonical_json(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _cache_path(paths: RuntimePaths):
    return paths.data_dir / "license" / "license_lease.json"


def _safe_authority_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
        # Reject embedded credentials and URL query/fragment data so the license token is only
        # posted to the explicitly configured authority endpoint.
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            return False
        _ = parsed.port  # Force validation of malformed ports.
    except (AttributeError, ValueError):
        return False
    if parsed.scheme == "https":
        return True
    return parsed.scheme == "http" and parsed.hostname.lower() in {"127.0.0.1", "localhost", "::1"}


def _sign_lease(paths: RuntimePaths, payload: dict) -> dict:
    from yelen_notes.services.license_service import (
        _b64url_encode,
        _rsa_sign_sha256,
        load_deployment_private_key_for_signing,
    )

    try:
        private = load_deployment_private_key_for_signing(paths)
    except ValueError as exc:
        raise ValueError("Autorité de licences indisponible ou clé bloquée pour rotation.") from exc
    n, _e, d, key_id = private
    signed_payload = {**payload, "key_id": key_id}
    signature = _rsa_sign_sha256(_canonical_json(signed_payload), n, d)
    return {"payload": signed_payload, "signature": _b64url_encode(signature)}


def issue_license_lease(
    paths: RuntimePaths,
    license_token: str,
    nonce: str,
    *,
    lease_days: int = LEASE_MAX_DAYS,
    negative_lease_hours: int = 6,
) -> dict:
    """Émet un bail signé à partir du registre local des licences du Super Admin."""
    from yelen_notes.extensions import db
    from yelen_notes.models import IssuedLicense
    from yelen_notes.services.license_service import verify_license_token_signature

    token, lic = verify_license_token_signature(paths, license_token)
    lease_days = max(1, min(LEASE_MAX_DAYS, int(lease_days)))
    negative_lease_hours = max(1, min(6, int(negative_lease_hours)))
    nonce = str(nonce or "")
    if not nonce or len(nonce) > 128 or any(ord(char) < 0x21 or ord(char) > 0x7E for char in nonce):
        raise ValueError("Défi de renouvellement invalide.")
    serial = str(lic.get("serial") or "")
    rec = IssuedLicense.query.filter_by(license_serial=serial).first()
    if (
        rec is None
        or rec.license_token != token
        or str(rec.machine_fingerprint or "").upper() != str(lic.get("machine_fingerprint") or "").upper()
    ):
        status = "UNKNOWN"
    elif rec.is_revoked:
        status = "REVOKED"
    elif rec.expires_at and _utc_now().date() > rec.expires_at:
        status = "EXPIRED"
    else:
        status = "VALID"

    now = _utc_now()
    valid_until = now + timedelta(days=lease_days)
    expiry = lic.get("expires_at")
    if status == "VALID" and expiry:
        try:
            signed_expiry = date.fromisoformat(str(expiry))
            valid_until = min(valid_until, datetime.combine(signed_expiry + timedelta(days=1), time.min, tzinfo=timezone.utc))
        except ValueError:
            status = "INVALID"
    if status != "VALID":
        # A negative status is short-lived; clients should refresh it whenever online.
        valid_until = now + timedelta(hours=negative_lease_hours)

    license_rights = lic.get("rights") if isinstance(lic.get("rights"), dict) else {}
    payload = {
        "schema": LEASE_SCHEMA,
        "serial": serial,
        "machine_fingerprint": str(lic.get("machine_fingerprint") or ""),
        "nonce": nonce,
        "status": status,
        "issued_at": now.isoformat(timespec="seconds"),
        "valid_until": valid_until.isoformat(timespec="seconds"),
        "sequence": int(now.timestamp()),
        # Update entitlement is signed independently in the license. Legacy tokens without
        # an explicit update entitlement remain valid for use but do not gain updates in lease mode.
        "rights": {
            "use": status == "VALID",
            "updates": status == "VALID" and license_rights.get("updates") is True,
        },
    }
    return _sign_lease(paths, payload)


def verify_license_lease(
    paths: RuntimePaths,
    envelope: dict,
    *,
    serial: str,
    fingerprint: str,
    nonce: str | None = None,
    now: datetime | None = None,
) -> dict:
    from yelen_notes.services.license_service import _b64url_decode, _rsa_verify_sha256, load_publisher_public_key

    if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
        raise ValueError("Réponse de licence mal formée.")
    payload = envelope["payload"]
    try:
        signature = _b64url_decode(str(envelope["signature"]))
    except Exception as exc:
        raise ValueError("Signature du bail illisible.") from exc
    public_n, public_e, key_id = load_publisher_public_key(paths)
    if not _rsa_verify_sha256(_canonical_json(payload), signature, public_n, public_e):
        raise ValueError("Signature du bail invalide.")
    if payload.get("schema") != LEASE_SCHEMA or payload.get("serial") != serial:
        raise ValueError("Le bail ne correspond pas à cette licence.")
    if str(payload.get("machine_fingerprint", "")).upper() != fingerprint.upper():
        raise ValueError("Le bail est lié à un autre ordinateur.")
    if nonce is not None and payload.get("nonce") != nonce:
        raise ValueError("Le défi du bail ne correspond pas à la demande.")
    if payload.get("key_id") != key_id:
        raise ValueError("Le bail a été signé avec une clé inattendue.")
    status = payload.get("status")
    if status not in {"VALID", "REVOKED", "EXPIRED", "UNKNOWN", "INVALID"}:
        raise ValueError("Statut de bail inconnu.")
    sequence = payload.get("sequence")
    if type(sequence) is not int or sequence < 0:
        raise ValueError("Numéro de séquence du bail invalide.")
    rights = payload.get("rights")
    if (
        not isinstance(rights, dict)
        or not isinstance(rights.get("use"), bool)
        or not isinstance(rights.get("updates"), bool)
        or rights["use"] != (status == "VALID")
    ):
        raise ValueError("Droits du bail invalides.")
    issued_at = _parse_utc(payload.get("issued_at"))
    valid_until = _parse_utc(payload.get("valid_until"))
    current = _as_utc(now or _utc_now())
    if issued_at is None or valid_until is None or valid_until <= issued_at:
        raise ValueError("Dates du bail invalides.")
    if issued_at > current + LEASE_MAX_CLOCK_SKEW:
        raise ValueError("Le bail semble avoir été émis dans le futur.")
    if valid_until <= current:
        raise ValueError("Le bail signé a expiré.")
    max_duration = timedelta(days=LEASE_MAX_DAYS) if status == "VALID" else timedelta(hours=6)
    if valid_until - issued_at > max_duration:
        raise ValueError("La durée du bail dépasse la limite autorisée.")
    return payload


def _read_cached_lease(paths: RuntimePaths, serial: str, fingerprint: str) -> dict | None:
    try:
        envelope = json.loads(_cache_path(paths).read_text(encoding="utf-8"))
        payload = verify_license_lease(paths, envelope, serial=serial, fingerprint=fingerprint)
        if payload["status"] == "VALID" and _parse_utc(payload["valid_until"]) > _utc_now():
            return payload
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None


def _cached_lease_sequence(paths: RuntimePaths, serial: str, fingerprint: str) -> int | None:
    """Read the highest locally stored signed sequence, including an expired lease.

    This is rollback detection on the client, not tamper-proof monotonic storage: an administrator
    able to restore the complete data directory can restore an older baseline as well.
    """
    try:
        envelope = json.loads(_cache_path(paths).read_text(encoding="utf-8"))
        payload = envelope.get("payload") if isinstance(envelope, dict) else None
        issued_at = _parse_utc(payload.get("issued_at")) if isinstance(payload, dict) else None
        if issued_at is None:
            return None
        verified = verify_license_lease(
            paths,
            envelope,
            serial=serial,
            fingerprint=fingerprint,
            now=issued_at,
        )
        return int(verified["sequence"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def _reject_sequence_rollback(paths: RuntimePaths, payload: dict) -> None:
    previous = _cached_lease_sequence(
        paths,
        str(payload.get("serial") or ""),
        str(payload.get("machine_fingerprint") or ""),
    )
    if previous is not None and int(payload["sequence"]) < previous:
        raise ValueError("Le bail reçu est plus ancien que le dernier bail signé enregistré sur ce poste.")


def _write_cached_lease(paths: RuntimePaths, envelope: dict) -> None:
    _write_json_atomically(_cache_path(paths), envelope)


def _read_protocol_json(raw: bytes | str | dict) -> dict:
    if isinstance(raw, dict):
        value = raw
    else:
        encoded = raw.encode("utf-8") if isinstance(raw, str) else raw
        if len(encoded) > _MAX_PROTOCOL_FILE_BYTES:
            raise ValueError("Le fichier de bail dépasse la taille autorisée.")
        value = json.loads(encoded.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Le fichier de bail doit contenir un objet JSON.")
    return value


def _pending_request_path(paths: RuntimePaths):
    return paths.data_dir / "license" / "pending_lease_request.json"


def create_lease_request(paths: RuntimePaths, license_token: str) -> bytes:
    """Crée le fichier à transmettre à l'autorité depuis un poste isolé."""
    from yelen_notes.services.license_service import extract_token_from_input, verify_license_token_signature

    token = extract_token_from_input(license_token)
    _token, lic = verify_license_token_signature(paths, token)
    request_doc = {
        "schema": LEASE_REQUEST_SCHEMA,
        "serial": str(lic.get("serial") or ""),
        "machine_fingerprint": str(lic.get("machine_fingerprint") or "").upper(),
        "nonce": secrets.token_urlsafe(32),
        "license_token": token,
    }
    if not request_doc["serial"] or not request_doc["machine_fingerprint"]:
        raise ValueError("La licence ne contient pas les identifiants requis pour le bail.")
    _write_json_atomically(_pending_request_path(paths), request_doc)
    return (json.dumps(request_doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def export_lease_response(
    paths: RuntimePaths,
    raw_request: bytes | str | dict,
    *,
    lease_days: int = LEASE_MAX_DAYS,
    negative_lease_hours: int = 6,
) -> bytes:
    """Émet la réponse .json côté autorité à partir du fichier de demande signé/noncé."""
    request_doc = _read_protocol_json(raw_request)
    if request_doc.get("schema") != LEASE_REQUEST_SCHEMA:
        raise ValueError("Format de demande de bail non reconnu.")
    from yelen_notes.services.license_service import verify_license_token_signature

    token = str(request_doc.get("license_token") or "")
    _token, lic = verify_license_token_signature(paths, token)
    if (
        request_doc.get("serial") != lic.get("serial")
        or str(request_doc.get("machine_fingerprint") or "").upper()
        != str(lic.get("machine_fingerprint") or "").upper()
    ):
        raise ValueError("La demande ne correspond pas à la licence signée.")
    envelope = issue_license_lease(
        paths,
        token,
        str(request_doc.get("nonce") or ""),
        lease_days=lease_days,
        negative_lease_hours=negative_lease_hours,
    )
    return (json.dumps(envelope, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def import_lease_response(paths: RuntimePaths, raw_response: bytes | str | dict, raw_request: bytes | str | dict | None = None) -> dict:
    """Vérifie et installe une réponse .json en la liant au défi local non consommé."""
    pending_path = _pending_request_path(paths)
    try:
        pending = _read_protocol_json(pending_path.read_bytes())
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("Aucune demande de bail locale en attente; générez d'abord un fichier de demande.") from exc
    if raw_request is not None:
        supplied = _read_protocol_json(raw_request)
        if supplied != pending:
            raise ValueError("La demande fournie ne correspond pas au défi créé sur ce poste.")
    if pending.get("schema") != LEASE_REQUEST_SCHEMA:
        raise ValueError("La demande locale de bail est invalide.")
    envelope = _read_protocol_json(raw_response)
    payload = verify_license_lease(
        paths,
        envelope,
        serial=str(pending.get("serial") or ""),
        fingerprint=str(pending.get("machine_fingerprint") or ""),
        nonce=str(pending.get("nonce") or ""),
    )
    if payload.get("status") == "VALID":
        _reject_sequence_rollback(paths, payload)
        _write_cached_lease(paths, envelope)
    pending_path.unlink(missing_ok=True)
    return payload


def _write_json_atomically(path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{secrets.token_hex(4)}.tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _cached_offline_result(paths: RuntimePaths, serial: str, fingerprint: str, lic_payload: dict) -> tuple[str, str, bool] | None:
    payload = _read_cached_lease(paths, serial, fingerprint)
    if payload is None:
        return None
    from yelen_notes.services.license_clock_guard import license_clock_is_trusted

    if not license_clock_is_trusted(
        paths,
        serial=serial,
        machine_fingerprint=fingerprint,
        issued_at=str(lic_payload.get("issued_at") or ""),
    ):
        return "CLOCK_ROLLBACK", "L'horloge locale semble avoir reculé; rétablissez la date correcte.", False
    return "VALID", "Autorité momentanément indisponible; bail signé encore valable hors ligne.", False


def evaluate_authority_lease(paths: RuntimePaths, authority_url: str, license_token: str, lic_payload: dict) -> tuple[str, str, bool]:
    """Returns (status, message, from_network); fail-closed only when authority mode is opted in."""
    from yelen_notes.services.license_service import extract_token_from_input

    authority_url = str(authority_url or "").strip()
    token = extract_token_from_input(license_token)
    serial = str(lic_payload.get("serial") or "")
    fingerprint = str(lic_payload.get("machine_fingerprint") or "")
    if not serial or not fingerprint:
        return "AUTHORITY_CONFIG_INVALID", "La licence ne contient pas les identifiants requis pour le bail.", False
    if not authority_url:
        cached = _cached_offline_result(paths, serial, fingerprint, lic_payload)
        return cached or (
            "AUTHORITY_UNAVAILABLE",
            "Aucun bail signé valide n'est importé. Connectez-vous à l'autorité ou importez une réponse signée.",
            False,
        )
    if not _safe_authority_url(authority_url):
        cached = _cached_offline_result(paths, serial, fingerprint, lic_payload)
        return cached or (
            "AUTHORITY_CONFIG_INVALID",
            "L'URL de l'autorité de licences doit utiliser HTTPS.",
            False,
        )
    cache_key = hashlib.sha256(f"{authority_url}|{token}".encode()).hexdigest()
    now_mono = monotonic_time.monotonic()
    with _CACHE_LOCK:
        cached = _NETWORK_CACHE.get(cache_key)
        if cached and now_mono < cached[0]:
            cached_result = cached[1]
            cached_payload = cached_result.get("payload")
            if cached_result["status"] != "VALID" or (
                isinstance(cached_payload, dict)
                and (_parse_utc(cached_payload.get("valid_until")) or datetime.min.replace(tzinfo=timezone.utc)) > _utc_now()
            ):
                if cached_result["status"] == "VALID" and isinstance(cached_payload, dict):
                    from yelen_notes.services.license_clock_guard import license_clock_is_trusted

                    if not license_clock_is_trusted(
                        paths,
                        serial=serial,
                        machine_fingerprint=fingerprint,
                        issued_at=str(lic_payload.get("issued_at") or ""),
                    ):
                        return "CLOCK_ROLLBACK", "L'horloge locale semble avoir reculé; rétablissez la date correcte.", False
                return cached_result["status"], cached_result["reason"], cached_result["from_network"]

    nonce = secrets.token_urlsafe(32)
    body = json.dumps({"license_token": token, "nonce": nonce}).encode("utf-8")
    req = Request(authority_url.rstrip("/") + "/licence/api/lease", data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with build_opener(_NoRedirect()).open(req, timeout=4) as response:
            if response.status != 200:
                raise URLError(f"HTTP {response.status}")
            response_bytes = response.read(_MAX_PROTOCOL_FILE_BYTES + 1)
            if len(response_bytes) > _MAX_PROTOCOL_FILE_BYTES:
                raise ValueError("La réponse de l'autorité dépasse la taille autorisée.")
            envelope = _read_protocol_json(response_bytes)
        payload = verify_license_lease(paths, envelope, serial=serial, fingerprint=fingerprint, nonce=nonce)
        from yelen_notes.services.license_clock_guard import license_clock_is_trusted

        if not license_clock_is_trusted(
            paths,
            serial=serial,
            machine_fingerprint=fingerprint,
            issued_at=str(lic_payload.get("issued_at") or ""),
            now=_parse_utc(payload.get("issued_at")),
        ):
            return "CLOCK_ROLLBACK", "L'horloge locale est incohérente avec le bail signé; corrigez-la puis réessayez.", True
        if payload.get("status") == "VALID":
            _reject_sequence_rollback(paths, payload)
        _write_cached_lease(paths, envelope)
        result = {"status": payload["status"], "reason": "Statut confirmé par l'autorité de licences.", "from_network": True}
        _remember_network_result(cache_key, now_mono, result, payload)
        return result["status"], result["reason"], True
    except Exception:
        offline_result = _cached_offline_result(paths, serial, fingerprint, lic_payload)
        if offline_result is not None:
            status, reason, from_network = offline_result
            if status == "VALID":
                payload = _read_cached_lease(paths, serial, fingerprint)
                _remember_network_result(
                    cache_key,
                    now_mono,
                    {"status": status, "reason": reason, "from_network": from_network},
                    payload,
                )
            return offline_result
        return "AUTHORITY_UNAVAILABLE", "Aucun bail signé valide n'est disponible. Connectez-vous à l'autorité ou contactez le Super Admin.", False
