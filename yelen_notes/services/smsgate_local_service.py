"""Client strict du serveur local SMSGate; jamais de cloud ou de redirection HTTP."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class SmsGateError(ValueError):
    """Erreur sûre de configuration ou de communication avec SMSGate."""


class SmsGateRejected(SmsGateError):
    """SMSGate a explicitement refusé la requête avant acceptation."""


class SmsGateOutcomeUnknown(SmsGateError):
    """La requête a pu être acceptée, mais son résultat n'a pas pu être confirmé."""


@dataclass(frozen=True)
class SmsGateEndpoint:
    base_url: str
    username: str
    password: str


@dataclass(frozen=True)
class SmsGateSendResult:
    http_status: int
    message_id: str | None = None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_smsgate_base_url(value: str) -> str:
    """Accepte uniquement une IPv4 privée/lien-local et un endpoint HTTP local nu."""
    raw = (value or "").strip().rstrip("/")
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() != "http" or not parsed.hostname:
            raise ValueError
        if parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise ValueError
        address = ipaddress.ip_address(parsed.hostname)
        if not isinstance(address, ipaddress.IPv4Address):
            raise ValueError
        allowed = any(
            address in network
            for network in (
                ipaddress.ip_network("10.0.0.0/8"),
                ipaddress.ip_network("172.16.0.0/12"),
                ipaddress.ip_network("192.168.0.0/16"),
                ipaddress.ip_network("169.254.0.0/16"),
            )
        )
        if not allowed:
            raise ValueError
        port = parsed.port or 8080
        if not 1 <= port <= 65535:
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise SmsGateError(
            "Adresse SMSGate invalide : utilisez l'IPv4 privée affichée par le serveur local, "
            "par exemple http://192.168.42.129:8080. Les noms publics et redirections sont refusés."
        ) from exc
    return f"http://{address.compressed}:{port}"


def _credential_key(secret_key: str) -> bytes:
    if not secret_key or len(secret_key) < 32:
        raise SmsGateError("La clé secrète locale OviCloud est indisponible pour protéger les identifiants SMSGate.")
    return hashlib.sha256(b"OviCloud Notes SMSGate local credentials v1\0" + secret_key.encode("utf-8")).digest()


def encrypt_smsgate_password(password: str, secret_key: str) -> str:
    """Chiffre le mot de passe SMSGate avec AES-GCM et la clé locale de l'installation."""
    nonce = os.urandom(12)
    encrypted = AESGCM(_credential_key(secret_key)).encrypt(
        nonce,
        password.encode("utf-8"),
        b"OVICLOUD-SMSGATE-PASSWORD-V1",
    )
    return "v1:" + base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def decrypt_smsgate_password(ciphertext: str, secret_key: str) -> str:
    if not ciphertext.startswith("v1:"):
        raise SmsGateError("Format du secret SMSGate inconnu; ressaisissez les identifiants dans la configuration locale.")
    try:
        payload = base64.urlsafe_b64decode(ciphertext[3:].encode("ascii"))
        if len(payload) < 29:
            raise ValueError
        clear = AESGCM(_credential_key(secret_key)).decrypt(
            payload[:12],
            payload[12:],
            b"OVICLOUD-SMSGATE-PASSWORD-V1",
        )
        return clear.decode("utf-8")
    except Exception as exc:
        if isinstance(exc, SmsGateError):
            raise
        raise SmsGateError("Les identifiants SMSGate chiffrés sont illisibles; ressaisissez-les.") from exc


def _auth_header(endpoint: SmsGateEndpoint) -> str:
    token = base64.b64encode(f"{endpoint.username}:{endpoint.password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _request(endpoint: SmsGateEndpoint, path: str, *, method: str = "GET", body: bytes | None = None, timeout: float = 4.0):
    base = normalize_smsgate_base_url(endpoint.base_url)
    request = Request(
        base + path,
        data=body,
        method=method,
        headers={
            "Authorization": _auth_header(endpoint),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "OviCloud-Notes-SMSGate/1",
        },
    )
    try:
        opener = build_opener(_NoRedirect())
        with opener.open(request, timeout=timeout) as response:
            status = int(response.status)
            payload = response.read(8193)
            if len(payload) > 8192:
                raise SmsGateError("Réponse SMSGate trop volumineuse; requête interrompue.")
            return status, payload
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            raise SmsGateError("SMSGate a demandé une redirection; elle est refusée pour protéger les identifiants.") from exc
        if 400 <= exc.code < 500:
            raise SmsGateRejected(f"SMSGate a refusé la requête (HTTP {exc.code}); vérifiez les identifiants et l'API locale.") from exc
        raise SmsGateOutcomeUnknown(f"Résultat SMSGate incertain (HTTP {exc.code}); ne renvoyez pas avant vérification sur le téléphone.") from exc
    except SmsGateError:
        raise
    except (TimeoutError, URLError, OSError) as exc:
        raise SmsGateOutcomeUnknown(
            "Connexion interrompue : SMSGate a peut-être reçu le SMS. Vérifiez son historique avant toute nouvelle tentative."
        ) from exc


def check_smsgate_health(endpoint: SmsGateEndpoint) -> None:
    status, _payload = _request(endpoint, "/health", timeout=3.0)
    if not 200 <= status < 300:
        raise SmsGateError(f"SMSGate n'a pas confirmé sa disponibilité (HTTP {status}).")


def send_smsgate_sms(endpoint: SmsGateEndpoint, *, phone_number: str, message: str) -> SmsGateSendResult:
    """Soumet un seul SMS court à l'API locale; aucun retry automatique n'est effectué."""
    if not phone_number.startswith("+") or not 8 <= len(phone_number) <= 16 or not phone_number[1:].isdigit():
        raise SmsGateError("Le numéro destinataire n'est pas au format international.")
    if not message or len(message) > 160:
        raise SmsGateError("Le SMS doit contenir entre 1 et 160 caractères.")
    body = json.dumps(
        {"textMessage": {"text": message}, "phoneNumbers": [phone_number]},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    status, payload = _request(endpoint, "/message", method="POST", body=body, timeout=8.0)
    if not 200 <= status < 300:
        raise SmsGateOutcomeUnknown(
            f"Réponse inattendue de SMSGate (HTTP {status}); vérifiez l'historique avant toute nouvelle tentative."
        )
    message_id = None
    if payload:
        try:
            response_data = json.loads(payload.decode("utf-8"))
            candidate = response_data.get("id") if isinstance(response_data, dict) else None
            if isinstance(candidate, str) and len(candidate) <= 120:
                message_id = candidate
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
    return SmsGateSendResult(http_status=status, message_id=message_id)
