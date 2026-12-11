"""Stockage hors ligne et paquets d'échange de la bibliothèque pédagogique."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any
from uuid import uuid4
import zipfile

from werkzeug.utils import secure_filename

from yelen_notes.paths import RuntimePaths

LIBRARY_PACKAGE_MANIFEST = "ovicloud_pedagogical_library.json"
LIBRARY_PACKAGE_SCHEMA = "OVICLOUD-PEDAGOGICAL-LIBRARY-V1"
MAX_RESOURCE_BYTES = 25 * 1024 * 1024
MAX_LIBRARY_PACKAGE_BYTES = 64 * 1024 * 1024
MAX_LIBRARY_PACKAGE_EXPANDED_BYTES = 256 * 1024 * 1024
MAX_LIBRARY_PACKAGE_RESOURCES = 200

# Formats usuels, téléchargés en pièce jointe et jamais exécutés/affichés en ligne.
ALLOWED_LIBRARY_FILE_TYPES: dict[str, tuple[str, str]] = {
    ".pdf": ("application/pdf", "PDF"),
    ".png": ("image/png", "Image PNG"),
    ".jpg": ("image/jpeg", "Image JPEG"),
    ".jpeg": ("image/jpeg", "Image JPEG"),
    ".mp3": ("audio/mpeg", "Audio MP3"),
    ".wav": ("audio/wav", "Audio WAV"),
    ".ogg": ("audio/ogg", "Audio OGG"),
}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PACKAGE_PATH_RE = re.compile(r"^files/[0-9]{4}\.(?:pdf|png|jpe?g|mp3|wav|ogg)$")


class PedagogicalLibraryError(ValueError):
    """Fichier ou paquet de bibliothèque invalide."""


def library_storage_dir(paths: RuntimePaths, establishment_id: int) -> Path:
    """Retourne l'espace de fichiers privé à l'établissement, hors du dépôt/programme."""
    return paths.documents_dir / "bibliotheque_pedagogique" / str(int(establishment_id))


def _safe_original_filename(raw_name: str, extension: str) -> str:
    leaf_name = (raw_name or "").replace("\\", "/").split("/")[-1].strip()
    safe_name = secure_filename(leaf_name)[:255]
    if not safe_name:
        safe_name = f"document{extension}"
    if Path(safe_name).suffix.casefold() != extension:
        safe_name = f"{Path(safe_name).stem[:240]}{extension}"
    return safe_name


def _normalise_text(value: Any, label: str, limit: int, *, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise PedagogicalLibraryError(f"Le champ « {label} » est obligatoire.")
    if len(text) > limit:
        raise PedagogicalLibraryError(f"Le champ « {label} » dépasse {limit} caractères.")
    return text


def _validate_file_signature(extension: str, content: bytes) -> None:
    """Vérifie les en-têtes les plus fiables sans décompresser ni exécuter le document."""
    checks = {
        ".pdf": lambda data: data.startswith(b"%PDF-"),
        ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
        ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
        ".wav": lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE",
        ".ogg": lambda data: data.startswith(b"OggS"),
        ".mp3": lambda data: data.startswith(b"ID3") or (
            len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        ),
    }
    if not checks[extension](content):
        raise PedagogicalLibraryError("Le contenu du fichier ne correspond pas à son extension.")


def validate_resource_metadata(
    *, title: Any, description: Any, educational_level: Any, subject: Any, notion: Any
) -> dict[str, str]:
    return {
        "title": _normalise_text(title, "Titre", 160, required=True),
        "description": _normalise_text(description, "Description", 500),
        "educational_level": _normalise_text(educational_level, "Niveau", 80, required=True),
        "subject": _normalise_text(subject, "Matière", 100, required=True),
        "notion": _normalise_text(notion, "Notion", 160),
    }


def store_uploaded_file(upload, paths: RuntimePaths, establishment_id: int) -> dict[str, Any]:
    """Valide et stocke un fichier sous une clé aléatoire qui ne dépend jamais du nom fourni."""
    raw_name = (getattr(upload, "filename", "") or "").strip()
    extension = Path(raw_name.replace("\\", "/").split("/")[-1]).suffix.casefold()
    if extension not in ALLOWED_LIBRARY_FILE_TYPES:
        allowed = ", ".join(ALLOWED_LIBRARY_FILE_TYPES)
        raise PedagogicalLibraryError(f"Format non accepté. Formats autorisés : {allowed}.")

    content = upload.stream.read(MAX_RESOURCE_BYTES + 1)
    if not content:
        raise PedagogicalLibraryError("Le fichier est vide.")
    if len(content) > MAX_RESOURCE_BYTES:
        raise PedagogicalLibraryError("Chaque fichier doit faire au plus 25 Mio.")
    _validate_file_signature(extension, content)

    storage_key = f"{uuid4().hex}{extension}"
    directory = library_storage_dir(paths, establishment_id)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / storage_key
    try:
        with destination.open("xb") as output:
            output.write(content)
    except OSError as exc:
        raise PedagogicalLibraryError("Impossible d’enregistrer le fichier pédagogique.") from exc

    media_type, type_label = ALLOWED_LIBRARY_FILE_TYPES[extension]
    return {
        "storage_key": storage_key,
        "original_filename": _safe_original_filename(raw_name, extension),
        "file_extension": extension,
        "media_type": media_type,
        "file_type_label": type_label,
        "file_size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def resource_file_path(paths: RuntimePaths, establishment_id: int, storage_key: str) -> Path:
    """Résout uniquement une clé aléatoire conforme; aucun chemin utilisateur n'est accepté."""
    if not re.fullmatch(r"[0-9a-f]{32}\.(?:pdf|png|jpe?g|mp3|wav|ogg)", storage_key or ""):
        raise PedagogicalLibraryError("Clé de fichier pédagogique invalide.")
    base = library_storage_dir(paths, establishment_id).resolve()
    target = (base / storage_key).resolve()
    if target.parent != base:
        raise PedagogicalLibraryError("Chemin de fichier pédagogique refusé.")
    return target


def create_library_package(resources: list[Any], paths: RuntimePaths, establishment_id: int) -> bytes:
    """Construit un ZIP portable de fichiers et métadonnées, sans identité locale d'utilisateur."""
    if len(resources) > MAX_LIBRARY_PACKAGE_RESOURCES:
        raise PedagogicalLibraryError("Export limité à 200 ressources par paquet.")
    manifest_items = []
    files: list[tuple[str, bytes]] = []
    total_size = 0
    for number, resource in enumerate(resources, start=1):
        extension = (resource.file_extension or "").casefold()
        if extension not in ALLOWED_LIBRARY_FILE_TYPES:
            raise PedagogicalLibraryError("Une ressource contient un format non exportable.")
        path = resource_file_path(paths, establishment_id, resource.storage_key)
        if not path.is_file():
            raise PedagogicalLibraryError(f"Le fichier de « {resource.title} » est introuvable.")
        content = path.read_bytes()
        if len(content) != resource.file_size or hashlib.sha256(content).hexdigest() != resource.sha256:
            raise PedagogicalLibraryError(f"Le fichier de « {resource.title} » a été modifié ou est incomplet.")
        package_path = f"files/{number:04d}{extension}"
        files.append((package_path, content))
        total_size += len(content)
        manifest_items.append({
            "package_path": package_path,
            "title": resource.title,
            "description": resource.description or "",
            "educational_level": resource.educational_level,
            "subject": resource.subject,
            "notion": resource.notion or "",
            "original_filename": resource.original_filename,
            "file_extension": extension,
            "media_type": resource.media_type,
            "file_size": len(content),
            "sha256": resource.sha256,
        })
    if total_size > MAX_LIBRARY_PACKAGE_EXPANDED_BYTES:
        raise PedagogicalLibraryError("Le paquet exporté dépasse la limite de taille autorisée.")

    manifest = json.dumps(
        {"schema": LIBRARY_PACKAGE_SCHEMA, "resources": manifest_items},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(manifest) > 2 * 1024 * 1024:
        raise PedagogicalLibraryError("Le manifeste du paquet est trop volumineux.")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr(LIBRARY_PACKAGE_MANIFEST, manifest)
        for package_path, content in files:
            archive.writestr(package_path, content)
    result = output.getvalue()
    if len(result) > MAX_LIBRARY_PACKAGE_BYTES:
        raise PedagogicalLibraryError("Le paquet exporté dépasse 64 Mio.")
    return result


def read_library_package(package_bytes: bytes) -> list[dict[str, Any]]:
    """Vérifie intégralement un paquet d'échange avant toute écriture en base ou sur disque."""
    if not package_bytes or len(package_bytes) > MAX_LIBRARY_PACKAGE_BYTES:
        raise PedagogicalLibraryError("Le paquet est vide ou dépasse 64 Mio.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(package_bytes), "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise PedagogicalLibraryError("Le fichier sélectionné n'est pas un paquet ZIP valide.") from exc

    try:
        with archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)) or LIBRARY_PACKAGE_MANIFEST not in names:
                raise PedagogicalLibraryError("Le paquet contient un manifeste absent ou des noms de fichiers répétés.")
            if any(info.is_dir() for info in infos):
                raise PedagogicalLibraryError("Le paquet ne doit pas contenir de dossiers ZIP.")
            if any(info.flag_bits & 0x1 for info in infos):
                raise PedagogicalLibraryError("Les ZIP chiffrés ne sont pas acceptés.")
            if any(info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for info in infos):
                raise PedagogicalLibraryError("Méthode de compression non prise en charge.")
            if any(stat.S_ISLNK(info.external_attr >> 16) for info in infos):
                raise PedagogicalLibraryError("Les liens symboliques sont interdits dans le paquet.")
            if any("\\" in info.filename or ".." in PurePosixPath(info.filename).parts for info in infos):
                raise PedagogicalLibraryError("Chemin suspect refusé dans le paquet.")
            if sum(info.file_size for info in infos) > MAX_LIBRARY_PACKAGE_EXPANDED_BYTES:
                raise PedagogicalLibraryError("Le contenu décompressé dépasse 256 Mio.")
            manifest_info = next(info for info in infos if info.filename == LIBRARY_PACKAGE_MANIFEST)
            if manifest_info.file_size > 2 * 1024 * 1024:
                raise PedagogicalLibraryError("Le manifeste du paquet dépasse 2 Mio.")
            manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
            if not isinstance(manifest, dict) or set(manifest) != {"schema", "resources"}:
                raise PedagogicalLibraryError("Structure du manifeste invalide.")
            if manifest.get("schema") != LIBRARY_PACKAGE_SCHEMA:
                raise PedagogicalLibraryError("Version de paquet pédagogique non reconnue.")
            items = manifest.get("resources")
            if not isinstance(items, list) or not items or len(items) > MAX_LIBRARY_PACKAGE_RESOURCES:
                raise PedagogicalLibraryError("Le paquet doit contenir de 1 à 200 ressources.")
            if len(infos) != len(items) + 1:
                raise PedagogicalLibraryError("Le paquet contient des fichiers absents ou inattendus.")

            validated = []
            expected_paths = {LIBRARY_PACKAGE_MANIFEST}
            for item in items:
                required = {
                    "package_path", "title", "description", "educational_level", "subject", "notion",
                    "original_filename", "file_extension", "media_type", "file_size", "sha256",
                }
                if not isinstance(item, dict) or set(item) != required:
                    raise PedagogicalLibraryError("Métadonnées de ressource incomplètes ou inattendues.")
                package_path = item.get("package_path")
                if not isinstance(package_path, str) or not _PACKAGE_PATH_RE.fullmatch(package_path):
                    raise PedagogicalLibraryError("Chemin de ressource invalide dans le manifeste.")
                if package_path in expected_paths:
                    raise PedagogicalLibraryError("Le manifeste référence deux fois le même fichier.")
                expected_paths.add(package_path)
                extension = str(item.get("file_extension") or "").casefold()
                if extension not in ALLOWED_LIBRARY_FILE_TYPES or not package_path.endswith(extension):
                    raise PedagogicalLibraryError("Format de fichier interdit dans le manifeste.")
                media_type = ALLOWED_LIBRARY_FILE_TYPES[extension][0]
                if item.get("media_type") != media_type:
                    raise PedagogicalLibraryError("Type MIME incohérent dans le manifeste.")
                size = item.get("file_size")
                if type(size) is not int or size < 1 or size > MAX_RESOURCE_BYTES:
                    raise PedagogicalLibraryError("Taille de ressource invalide.")
                digest = item.get("sha256")
                if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
                    raise PedagogicalLibraryError("Empreinte SHA-256 invalide.")
                original_filename = item.get("original_filename")
                if not isinstance(original_filename, str) or Path(original_filename).name != original_filename:
                    raise PedagogicalLibraryError("Nom de fichier invalide dans le manifeste.")
                normalized = validate_resource_metadata(
                    title=item.get("title"),
                    description=item.get("description"),
                    educational_level=item.get("educational_level"),
                    subject=item.get("subject"),
                    notion=item.get("notion"),
                )
                info = archive.getinfo(package_path)
                if info.file_size != size:
                    raise PedagogicalLibraryError("La taille du fichier ne correspond pas au manifeste.")
                if info.compress_size == 0 or info.file_size / max(info.compress_size, 1) > 250:
                    raise PedagogicalLibraryError("Ratio de compression suspect refusé.")
                content = archive.read(info)
                if hashlib.sha256(content).hexdigest() != digest:
                    raise PedagogicalLibraryError("L'empreinte du fichier ne correspond pas au manifeste.")
                _validate_file_signature(extension, content)
                validated.append({
                    **normalized,
                    "original_filename": _safe_original_filename(original_filename, extension),
                    "file_extension": extension,
                    "media_type": media_type,
                    "file_size": size,
                    "sha256": digest,
                    "content": content,
                })
            if set(names) != expected_paths:
                raise PedagogicalLibraryError("Le paquet contient des entrées non référencées par le manifeste.")
            return validated
    except PedagogicalLibraryError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
        raise PedagogicalLibraryError("Le paquet est endommagé ou illisible.") from exc
