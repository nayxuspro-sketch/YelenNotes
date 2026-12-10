"""Signature Ed25519 détachée des paquets de mise à jour OviCloud Notes."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
import zlib
from typing import Any

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

UPDATE_MANIFEST_NAME = "ovicloud_update_manifest.json"
UPDATE_SIGNATURE_NAME = "ovicloud_update_signature.bin"
UPDATE_PAYLOAD_NAME = "ovicloud_update_payload.zip"
UPDATE_BUNDLE_SCHEMA = "OVICLOUD-UPDATE-BUNDLE-V1"
MAX_SIGNED_PAYLOAD_BYTES = 256 * 1024 * 1024


class UpdateSignatureError(ValueError):
    """Paquet de mise à jour non authentifié ou mal formé."""


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    return json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def public_key_id(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return "OVC-UPD-" + hashlib.sha256(raw).hexdigest().upper()


def load_public_key(pem_bytes: bytes) -> Ed25519PublicKey:
    try:
        key = serialization.load_pem_public_key(pem_bytes)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise UpdateSignatureError("Clé publique de mise à jour illisible.") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise UpdateSignatureError("La clé publique de mise à jour doit être Ed25519.")
    return key


def create_signed_update_bundle(
    payload_zip: bytes,
    *,
    version: str,
    private_key: Ed25519PrivateKey,
) -> bytes:
    """Emballe un ZIP applicatif dans une enveloppe signée Ed25519."""
    if not payload_zip or len(payload_zip) > MAX_SIGNED_PAYLOAD_BYTES:
        raise UpdateSignatureError("Le paquet applicatif est vide ou dépasse 256 Mio.")
    pub = private_key.public_key()
    manifest = {
        "schema": UPDATE_BUNDLE_SCHEMA,
        "key_id": public_key_id(pub),
        "version": str(version).strip(),
        "payload_file": UPDATE_PAYLOAD_NAME,
        "payload_size": len(payload_zip),
        "payload_sha256": hashlib.sha256(payload_zip).hexdigest(),
    }
    manifest_bytes = canonical_manifest_bytes(manifest)
    signature = private_key.sign(manifest_bytes)

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as bundle:
        bundle.writestr(UPDATE_MANIFEST_NAME, manifest_bytes, compress_type=zipfile.ZIP_DEFLATED)
        bundle.writestr(UPDATE_SIGNATURE_NAME, signature, compress_type=zipfile.ZIP_STORED)
        bundle.writestr(UPDATE_PAYLOAD_NAME, payload_zip, compress_type=zipfile.ZIP_STORED)
    return output.getvalue()


def verify_signed_update_bundle(
    bundle_bytes: bytes,
    *,
    public_key: Ed25519PublicKey,
) -> tuple[bytes, str]:
    """Vérifie l'enveloppe et le digest avant de retourner le ZIP applicatif signé."""
    if not bundle_bytes or len(bundle_bytes) > MAX_SIGNED_PAYLOAD_BYTES + 1024 * 1024:
        raise UpdateSignatureError("Enveloppe signée vide ou trop volumineuse.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(bundle_bytes), "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateSignatureError("L'enveloppe de mise à jour n'est pas un ZIP valide.") from exc

    expected_names = {UPDATE_MANIFEST_NAME, UPDATE_SIGNATURE_NAME, UPDATE_PAYLOAD_NAME}
    try:
        with archive:
            infos = archive.infolist()
            names = [item.filename for item in infos]
            if len(names) != len(expected_names) or set(names) != expected_names:
                raise UpdateSignatureError("Enveloppe rejetée : manifeste, signature ou paquet manquant/inattendu.")
            if any(item.is_dir() for item in infos):
                raise UpdateSignatureError("Enveloppe rejetée : membre ZIP inattendu.")
            if any(item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for item in infos):
                raise UpdateSignatureError("Enveloppe rejetée : méthode de compression non prise en charge.")
            if sum(item.file_size for item in infos) > MAX_SIGNED_PAYLOAD_BYTES + 64 * 1024:
                raise UpdateSignatureError("Enveloppe rejetée : taille décompressée excessive.")
            damaged = archive.testzip()
            if damaged:
                raise UpdateSignatureError("Enveloppe rejetée : membre ZIP corrompu.")
            manifest_raw = archive.read(UPDATE_MANIFEST_NAME)
            signature = archive.read(UPDATE_SIGNATURE_NAME)
            payload = archive.read(UPDATE_PAYLOAD_NAME)
            if len(manifest_raw) > 16 * 1024 or len(signature) != 64:
                raise UpdateSignatureError("Manifeste trop grand ou signature mal formée.")
            manifest = json.loads(manifest_raw.decode("utf-8"))
    except UpdateSignatureError:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, zlib.error, NotImplementedError) as exc:
        raise UpdateSignatureError("Enveloppe ZIP corrompue ou illisible.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
        raise UpdateSignatureError("Manifeste ou signature illisible.") from exc

    if not isinstance(manifest, dict) or manifest.get("schema") != UPDATE_BUNDLE_SCHEMA:
        raise UpdateSignatureError("Version de manifeste de mise à jour non reconnue.")
    if manifest_raw != canonical_manifest_bytes(manifest):
        raise UpdateSignatureError("Manifeste non canonique : enveloppe rejetée.")
    if set(manifest) != {"schema", "key_id", "version", "payload_file", "payload_size", "payload_sha256"}:
        raise UpdateSignatureError("Manifeste de mise à jour incomplet ou inattendu.")
    if manifest.get("payload_file") != UPDATE_PAYLOAD_NAME:
        raise UpdateSignatureError("Nom de paquet inattendu dans le manifeste.")
    version_value = manifest.get("version")
    key_id_value = manifest.get("key_id")
    expected_size = manifest.get("payload_size")
    expected_hash = manifest.get("payload_sha256")
    if (
        not isinstance(version_value, str)
        or not version_value.strip()
        or not isinstance(key_id_value, str)
        or key_id_value != public_key_id(public_key)
    ):
        raise UpdateSignatureError("Version ou identifiant de clé du manifeste invalide.")
    if type(expected_size) is not int or not isinstance(expected_hash, str):
        raise UpdateSignatureError("Taille ou empreinte invalide dans le manifeste.")
    version = version_value.strip()
    if expected_size != len(payload) or expected_size > MAX_SIGNED_PAYLOAD_BYTES:
        raise UpdateSignatureError("La taille du paquet ne correspond pas au manifeste.")
    if not re_full_sha256(expected_hash) or hashlib.sha256(payload).hexdigest() != expected_hash:
        raise UpdateSignatureError("L'empreinte SHA-256 du paquet ne correspond pas au manifeste.")
    try:
        public_key.verify(signature, canonical_manifest_bytes(manifest))
    except InvalidSignature as exc:
        raise UpdateSignatureError("Signature Ed25519 invalide : paquet non authentifié.") from exc
    return payload, version


def re_full_sha256(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value.lower())


def load_private_key(pem_bytes: bytes, password: bytes | None = None) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(pem_bytes, password=password)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise UpdateSignatureError("Clé privée de publication illisible ou mot de passe incorrect.") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise UpdateSignatureError("La clé privée de publication doit être Ed25519.")
    return key


def public_key_pem(key: Ed25519PublicKey) -> bytes:
    return key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def private_key_pem(key: Ed25519PrivateKey, password: bytes) -> bytes:
    if not password:
        raise UpdateSignatureError("Un mot de passe est requis pour chiffrer la clé privée.")
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(password),
    )
