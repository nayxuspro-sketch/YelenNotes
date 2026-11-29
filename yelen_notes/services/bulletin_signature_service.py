"""Signature Ed25519 et vérification hors ligne des pages de bulletin OviCloud Notes."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import unicodedata
import uuid
import zlib
from typing import Any

import fitz
from PIL import Image, ImageDraw
import qrcode
from qrcode.constants import ERROR_CORRECT_M
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
import zxingcpp

from yelen_notes.paths import RuntimePaths

BULLETIN_SIGNATURE_SCHEMA = "OVICLOUD-BULLETIN-PAGE-V1"
BULLETIN_SIGNING_KEY_NAME = "ovicloud_bulletin_signing_private.pem"
MAX_VERIFIABLE_BULLETIN_BYTES = 64 * 1024 * 1024
MAX_VERIFIABLE_BULLETIN_PAGES = 300
QR_PAGE_SCALE = 2
QR_SCAN_SCALE = 3
QR_SIZE_MM = 35
QR_RIGHT_MARGIN_MM = 9
QR_BOTTOM_MARGIN_MM = 11
MAX_QR_DECOMPRESSED_BYTES = 16 * 1024


class BulletinSignatureError(ValueError):
    """Erreur de signature, de clé locale ou de vérification d'un bulletin."""


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def bulletin_public_key_id(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return "OVC-BUL-" + hashlib.sha256(raw).hexdigest().upper()


def _lock_key_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        whoami = shutil_which("whoami.exe") or shutil_which("whoami")
        icacls = shutil_which("icacls.exe") or shutil_which("icacls")
        if not whoami or not icacls:
            raise BulletinSignatureError("Impossible de sécuriser la clé : whoami/icacls est introuvable.")
        identity = subprocess.run([whoami], capture_output=True, text=True, timeout=8, check=False)
        account = identity.stdout.strip()
        if identity.returncode != 0 or not account:
            raise BulletinSignatureError("Impossible d'identifier le compte Windows qui émet les bulletins.")
        secured = subprocess.run(
            [
                icacls,
                str(directory),
                "/inheritance:r",
                "/grant:r",
                f"{account}:(OI)(CI)F",
                "*S-1-5-18:(OI)(CI)F",  # SYSTEM
                "*S-1-5-32-544:(OI)(CI)F",  # Administrateurs
                "/T",
                "/C",
            ],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        if secured.returncode != 0:
            diagnostic = (secured.stderr or secured.stdout or "").strip()
            if diagnostic:
                diagnostic = " ".join(diagnostic.split())[:500]
                raise BulletinSignatureError(
                    "Windows n'a pas pu restreindre les droits du dossier de clé privée "
                    f"({directory}) : {diagnostic}"
                )
            raise BulletinSignatureError(
                f"Windows n'a pas pu restreindre les droits du dossier de clé privée ({directory}, "
                f"code icacls {secured.returncode})."
            )
    else:
        directory.chmod(0o700)


def shutil_which(command: str) -> str | None:
    # Import local : la recherche des exécutables n'est nécessaire qu'au provisioning Windows.
    import shutil

    return shutil.which(command)


def _private_key_path(paths: RuntimePaths) -> Path:
    return paths.data_dir / "keys" / BULLETIN_SIGNING_KEY_NAME


_DPAPI_MARKER = b"OVC-BULLETIN-DPAPI1\n"
_DPAPI_ENTROPY = b"OviCloud Notes bulletin signing key v1"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_transform(data: bytes, *, protect: bool) -> bytes:
    if os.name != "nt":
        return data
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    input_buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    input_blob = _DataBlob(len(data), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    entropy_buffer = (ctypes.c_ubyte * len(_DPAPI_ENTROPY)).from_buffer_copy(_DPAPI_ENTROPY)
    entropy_blob = _DataBlob(len(_DPAPI_ENTROPY), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output_blob = _DataBlob()
    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.POINTER(_DataBlob),
            wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
        function.restype = wintypes.BOOL
        succeeded = function(
            ctypes.byref(input_blob), "OviCloud Notes bulletin signing key",
            ctypes.byref(entropy_blob), None, None, 0, ctypes.byref(output_blob),
        )
        description = None
    else:
        function = crypt32.CryptUnprotectData
        description = wintypes.LPWSTR()
        function.argtypes = [
            ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_DataBlob),
            wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
        function.restype = wintypes.BOOL
        succeeded = function(
            ctypes.byref(input_blob), ctypes.byref(description), ctypes.byref(entropy_blob),
            None, None, 0, ctypes.byref(output_blob),
        )
    if not succeeded:
        raise BulletinSignatureError(f"Windows DPAPI a refusé la clé locale (erreur {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL
        kernel32.LocalFree(output_blob.pbData)
        if description and description.value:
            kernel32.LocalFree(ctypes.cast(description, wintypes.HLOCAL))


def _encode_private_key(pem: bytes) -> bytes:
    return _DPAPI_MARKER + _dpapi_transform(pem, protect=True) if os.name == "nt" else pem


def _decode_private_key(stored: bytes) -> bytes:
    if stored.startswith(_DPAPI_MARKER):
        return _dpapi_transform(stored[len(_DPAPI_MARKER):], protect=False)
    if os.name == "nt":
        raise BulletinSignatureError("Clé de signature non protégée détectée; migration locale requise.")
    return stored


def _load_private_key(path: Path) -> Ed25519PrivateKey:
    try:
        stored_key = path.read_bytes()
    except OSError as exc:
        system_detail = f"code Windows {exc.winerror}" if getattr(exc, "winerror", None) else (exc.strerror or str(exc))
        raise BulletinSignatureError(
            f"Le fichier de clé locale est inaccessible ({path}; {system_detail}). "
            "Vérifiez le compte Windows et les droits du dossier de données; ne supprimez pas la clé."
        ) from exc

    try:
        pem = _decode_private_key(stored_key)
    except BulletinSignatureError as exc:
        # Do not hide DPAPI failures or migration errors behind a generic PEM parsing message.
        raise BulletinSignatureError(f"Impossible de déchiffrer la clé locale : {exc}") from exc

    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError) as exc:
        raise BulletinSignatureError(
            "Le fichier de clé locale est endommagé ou son format est invalide. "
            "Ne le supprimez pas : restaurez une sauvegarde de la clé avant toute réémission."
        ) from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise BulletinSignatureError("La clé locale des bulletins n'est pas une clé Ed25519 valide.")
    return key


_KEY_CREATION_LOCK = threading.Lock()


def load_or_create_bulletin_signing_key(paths: RuntimePaths) -> Ed25519PrivateKey:
    """Charge la clé propre à l'installation ou la crée une seule fois avec ACL locales restrictives."""
    with _KEY_CREATION_LOCK:
        key_path = _private_key_path(paths)
        # La sécurisation Windows est nécessaire au provisionnement, pas à chaque lecture.
        # Rejouer icacls sur une clé existante peut échouer après un changement de compte
        # et bloquer inutilement l'émission alors que la clé est déjà correctement protégée.
        if key_path.is_file():
            return _load_private_key(key_path)

        _lock_key_directory(key_path.parent)
        if key_path.is_file():
            return _load_private_key(key_path)

        key = Ed25519PrivateKey.generate()
        pem = _encode_private_key(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        try:
            descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return _load_private_key(key_path)
        try:
            with os.fdopen(descriptor, "wb") as private_file:
                private_file.write(pem)
                private_file.flush()
                os.fsync(private_file.fileno())
            if os.name != "nt":
                key_path.chmod(0o600)
        except Exception:
            key_path.unlink(missing_ok=True)
            raise
        return key


def export_bulletin_public_key(paths: RuntimePaths) -> tuple[bytes, str]:
    key = load_or_create_bulletin_signing_key(paths)
    public_key = key.public_key()
    return (
        public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ),
        bulletin_public_key_id(public_key),
    )


def _normalized_text(page: fitz.Page) -> str:
    extracted = unicodedata.normalize("NFC", page.get_text("text", sort=True) or "")
    return re.sub(r"\s+", " ", extracted).strip()


def _qr_rectangle(page: fitz.Page) -> fitz.Rect:
    mm = 72 / 25.4
    size = QR_SIZE_MM * mm
    margin_right = QR_RIGHT_MARGIN_MM * mm
    margin_bottom = QR_BOTTOM_MARGIN_MM * mm
    return fitz.Rect(
        page.rect.width - margin_right - size,
        page.rect.height - margin_bottom - size,
        page.rect.width - margin_right,
        page.rect.height - margin_bottom,
    )


def _page_fingerprint(page: fitz.Page, *, mask_qr_area: bool) -> tuple[str, str]:
    pixmap = page.get_pixmap(
        matrix=fitz.Matrix(QR_PAGE_SCALE, QR_PAGE_SCALE),
        colorspace=fitz.csRGB,
        alpha=False,
        annots=False,
    )
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    if mask_qr_area:
        rect = _qr_rectangle(page)
        mask = tuple(
            max(0, min(edge, round(coord * QR_PAGE_SCALE)))
            for coord, edge in (
                (rect.x0, pixmap.width),
                (rect.y0, pixmap.height),
                (rect.x1, pixmap.width),
                (rect.y1, pixmap.height),
            )
        )
        ImageDraw.Draw(image).rectangle(mask, fill="white")
    render_hash = hashlib.sha256(image.tobytes()).hexdigest()
    text_hash = hashlib.sha256(_normalized_text(page).encode("utf-8")).hexdigest()
    return render_hash, text_hash


def _make_qr_png(token: str) -> bytes:
    qr = qrcode.QRCode(version=None, error_correction=ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(token.encode("ascii"))
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white").get_image().convert("RGB")
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def sign_bulletin_pdf(
    pdf_bytes: bytes,
    *,
    private_key: Ed25519PrivateKey,
    issuer_name: str,
    document_type: str,
) -> bytes:
    """Signe le rendu et le texte de chaque page; place un QR signé sur chaque page."""
    if not pdf_bytes or len(pdf_bytes) > MAX_VERIFIABLE_BULLETIN_BYTES:
        raise BulletinSignatureError("Le PDF de bulletin est vide ou dépasse 64 Mio.")
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, ValueError) as exc:
        raise BulletinSignatureError("Le PDF de bulletin est illisible.") from exc
    with document:
        if document.is_encrypted or not document.page_count:
            raise BulletinSignatureError("Le PDF est protégé ou ne contient aucune page.")
        if document.page_count > MAX_VERIFIABLE_BULLETIN_PAGES:
            raise BulletinSignatureError("Le lot dépasse la limite de 300 pages par génération.")
        public_key = private_key.public_key()
        key_id = bulletin_public_key_id(public_key)
        document_id = uuid.uuid4().hex
        issued_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        total_pages = document.page_count
        for page_number, page in enumerate(document, start=1):
            # Ajout d'un libellé repérable et signé dans la marge réservée.
            page.insert_text(
                fitz.Point(page.rect.width - 70 * 72 / 25.4, page.rect.height - 49 * 72 / 25.4),
                "Vérification hors ligne",
                fontsize=7,
                fontname="helv",
                color=(0.18, 0.24, 0.32),
                overlay=True,
            )
            render_hash, text_hash = _page_fingerprint(page, mask_qr_area=True)
            manifest = {
                "schema": BULLETIN_SIGNATURE_SCHEMA,
                "key_id": key_id,
                "issuer": str(issuer_name or "Établissement")[:160],
                "document_type": str(document_type)[:24],
                "document_id": document_id,
                "issued_at": issued_at,
                "page_number": page_number,
                "page_count": total_pages,
                "page_render_sha256": render_hash,
                "page_text_sha256": text_hash,
            }
            canonical = canonical_json_bytes(manifest)
            signature = private_key.sign(canonical)
            compressed = zlib.compress(canonical + signature, level=9)
            token = "OVCB1:" + base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")
            page.insert_image(_qr_rectangle(page), stream=_make_qr_png(token), keep_proportion=True, overlay=True)
        return document.tobytes(garbage=4, deflate=True)


def _decode_page_qr(page: fitz.Page) -> str:
    pixmap = page.get_pixmap(matrix=fitz.Matrix(QR_SCAN_SCALE, QR_SCAN_SCALE), alpha=False, annots=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    rect = _qr_rectangle(page)
    crop = image.crop(
        (
            round(rect.x0 * QR_SCAN_SCALE),
            round(rect.y0 * QR_SCAN_SCALE),
            round(rect.x1 * QR_SCAN_SCALE),
            round(rect.y1 * QR_SCAN_SCALE),
        )
    )
    barcodes = [item for item in zxingcpp.read_barcodes(crop, formats=zxingcpp.BarcodeFormat.QRCode) if item.text]
    if len(barcodes) != 1:
        raise BulletinSignatureError(f"Page {page.number + 1} : un et un seul QR de signature est requis.")
    return barcodes[0].text


def _b64url_decode(value: Any, *, field: str) -> bytes:
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise BulletinSignatureError(f"QR invalide : champ {field} absent ou trop long.")
    try:
        padded = value + "=" * (-len(value) % 4)
        return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
    except (ValueError, UnicodeError) as exc:
        raise BulletinSignatureError(f"QR invalide : encodage {field} mal formé.") from exc


def verify_bulletin_pdf(
    pdf_bytes: bytes,
    *,
    trusted_public_key_pem: bytes,
) -> dict[str, Any]:
    """Vérifie hors ligne la confiance, les signatures, le rendu, le texte et les pages manquantes."""
    if not pdf_bytes or len(pdf_bytes) > MAX_VERIFIABLE_BULLETIN_BYTES:
        raise BulletinSignatureError("Le PDF est vide ou dépasse la limite de 64 Mio.")
    if not trusted_public_key_pem or len(trusted_public_key_pem) > 16 * 1024:
        raise BulletinSignatureError("Clé publique absente ou dépassant 16 Kio.")
    try:
        public_key = serialization.load_pem_public_key(trusted_public_key_pem)
    except (ValueError, TypeError) as exc:
        raise BulletinSignatureError("Clé publique de confiance illisible.") from exc
    if not isinstance(public_key, Ed25519PublicKey):
        raise BulletinSignatureError("La clé de confiance doit être Ed25519.")
    trusted_key_id = bulletin_public_key_id(public_key)
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, ValueError) as exc:
        raise BulletinSignatureError("Le fichier n'est pas un PDF lisible.") from exc

    groups: dict[str, dict[str, Any]] = {}
    with document:
        if document.is_encrypted or not document.page_count:
            raise BulletinSignatureError("Le PDF est protégé ou ne contient aucune page.")
        if document.page_count > MAX_VERIFIABLE_BULLETIN_PAGES:
            raise BulletinSignatureError("Vérification limitée à 300 pages par fichier.")
        for page in document:
            page_number = page.number + 1
            token = _decode_page_qr(page)
            if not token.startswith("OVCB1:"):
                raise BulletinSignatureError(f"Page {page_number} : format QR non reconnu.")
            compressed_envelope = _b64url_decode(token[6:], field="enveloppe")
            try:
                decompressor = zlib.decompressobj()
                signed_bytes = decompressor.decompress(compressed_envelope, MAX_QR_DECOMPRESSED_BYTES + 1)
                if (
                    len(signed_bytes) > MAX_QR_DECOMPRESSED_BYTES
                    or decompressor.unconsumed_tail
                    or decompressor.unused_data
                    or not decompressor.eof
                    or len(signed_bytes) < 65
                ):
                    raise ValueError("taille enveloppe")
                canonical, signature = signed_bytes[:-64], signed_bytes[-64:]
                manifest = json.loads(canonical.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, zlib.error) as exc:
                raise BulletinSignatureError(f"Page {page_number} : contenu du QR invalide.") from exc
            if not isinstance(manifest, dict) or canonical_json_bytes(manifest) != canonical:
                raise BulletinSignatureError(f"Page {page_number} : manifeste non canonique ou invalide.")
            required = {
                "schema", "key_id", "issuer", "document_type", "document_id", "issued_at",
                "page_number", "page_count", "page_render_sha256", "page_text_sha256",
            }
            if set(manifest) != required or manifest.get("schema") != BULLETIN_SIGNATURE_SCHEMA:
                raise BulletinSignatureError(f"Page {page_number} : schéma de signature non reconnu.")
            if manifest.get("key_id") != trusted_key_id:
                raise BulletinSignatureError(
                    f"Page {page_number} : clé non approuvée ({manifest.get('key_id')})."
                )
            if len(signature) != 64:
                raise BulletinSignatureError(f"Page {page_number} : signature mal formée.")
            try:
                public_key.verify(signature, canonical)
            except InvalidSignature as exc:
                raise BulletinSignatureError(f"Page {page_number} : signature Ed25519 invalide.") from exc

            render_hash, text_hash = _page_fingerprint(page, mask_qr_area=True)
            if manifest.get("page_render_sha256") != render_hash:
                raise BulletinSignatureError(f"Page {page_number} : contenu visuel modifié depuis la signature.")
            if manifest.get("page_text_sha256") != text_hash:
                raise BulletinSignatureError(f"Page {page_number} : texte modifié depuis la signature.")

            document_id = manifest.get("document_id")
            signed_page_number = manifest.get("page_number")
            signed_page_count = manifest.get("page_count")
            if (
                not isinstance(document_id, str)
                or not re.fullmatch(r"[0-9a-f]{32}", document_id)
                or type(signed_page_number) is not int
                or type(signed_page_count) is not int
                or signed_page_count < 1
                or signed_page_count > MAX_VERIFIABLE_BULLETIN_PAGES
                or not 1 <= signed_page_number <= signed_page_count
            ):
                raise BulletinSignatureError(f"Page {page_number} : index ou identifiant de bulletin invalide.")
            group = groups.setdefault(
                document_id,
                {"page_count": signed_page_count, "pages": set(), "positions": [], "issuer": manifest.get("issuer")},
            )
            if group["page_count"] != signed_page_count or group["issuer"] != manifest.get("issuer"):
                raise BulletinSignatureError(f"Page {page_number} : métadonnées incohérentes entre pages.")
            if signed_page_number in group["pages"]:
                raise BulletinSignatureError(f"Page {page_number} : page dupliquée dans un bulletin.")
            group["pages"].add(signed_page_number)
            group["positions"].append((page_number, signed_page_number))

    for group in groups.values():
        if group["pages"] != set(range(1, group["page_count"] + 1)):
            raise BulletinSignatureError("Bulletin incomplet : une ou plusieurs pages signées sont absentes.")
        physical_positions = [item[0] for item in group["positions"]]
        signed_order = [item[1] for item in group["positions"]]
        if (
            physical_positions != list(range(physical_positions[0], physical_positions[0] + group["page_count"]))
            or signed_order != list(range(1, group["page_count"] + 1))
        ):
            raise BulletinSignatureError("Ordre des pages modifié dans un bulletin.")
    return {
        "valid": True,
        "key_id": trusted_key_id,
        "issuer": sorted({str(group["issuer"]) for group in groups.values()}),
        "bulletin_count": len(groups),
        "page_count": sum(group["page_count"] for group in groups.values()),
    }
