"""Échange hors ligne, chiffré et signé, du dossier scolaire minimal d'un élève."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    Establishment,
    Grade,
    Student,
    StudentTransferRecord,
    STATUS_CLOTUREE,
    utcnow_naive,
)
from yelen_notes.services.student_service import generate_student_code, next_roll_number
from yelen_notes.services.student_status_service import (
    StudentStatusError,
    replace_enrollment_student_statuses,
    validate_student_status_ids,
)

TRANSFER_SCHEMA = "OVICLOUD-STUDENT-TRANSFER-V1"
TRANSFER_KEY_FILENAME = "student_transfer_signing_{establishment_id}.pem"
MAX_TRANSFER_PACKAGE_BYTES = 2 * 1024 * 1024
MAX_TRANSFER_HISTORY_YEARS = 40
MAX_TRANSFER_GRADE_ROWS = 5000
PASSPHRASE_MIN_LENGTH = 12
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_LOCK = threading.Lock()


class StudentTransferError(ValueError):
    """Erreur métier lors de la création, de la vérification ou de l'import d'un dossier."""


def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: Any, *, expected_length: int | None = None) -> bytes:
    if not isinstance(value, str) or len(value) > MAX_TRANSFER_PACKAGE_BYTES * 2:
        raise StudentTransferError("Le paquet de transfert contient un champ binaire invalide.")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:
        raise StudentTransferError("Le paquet de transfert est mal formé.") from exc
    if expected_length is not None and len(raw) != expected_length:
        raise StudentTransferError("La longueur d'une donnée cryptographique du paquet est invalide.")
    return raw


def _key_path(paths, establishment_id: int) -> Path:
    return paths.data_dir / "keys" / TRANSFER_KEY_FILENAME.format(establishment_id=int(establishment_id))


def _secure_key_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        whoami = shutil.which("whoami.exe") or shutil.which("whoami")
        icacls = shutil.which("icacls.exe") or shutil.which("icacls")
        if not whoami or not icacls:
            raise StudentTransferError("Impossible de sécuriser la clé de transfert : les outils Windows sont introuvables.")
        identity = subprocess.run([whoami], capture_output=True, text=True, timeout=8, check=False)
        account = identity.stdout.strip()
        if identity.returncode != 0 or not account:
            raise StudentTransferError("Impossible d'identifier le compte Windows propriétaire de la clé de transfert.")
        result = subprocess.run(
            [icacls, str(directory), "/inheritance:r", "/grant:r", f"{account}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        if result.returncode != 0:
            raise StudentTransferError("Windows n'a pas pu restreindre les accès au dossier de clés de transfert.")
    else:
        directory.chmod(0o700)


def _read_private_key(key_path: Path) -> Ed25519PrivateKey:
    try:
        pem = key_path.read_bytes()
    except OSError as exc:
        system_code = getattr(exc, "winerror", None) or exc.errno
        detail = f" (code système {system_code})" if system_code else ""
        raise StudentTransferError(
            f"La clé de signature des transferts est inaccessible{detail}; vérifiez les droits du dossier de données. Ne la supprimez pas."
        ) from exc
    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError) as exc:
        raise StudentTransferError(
            "Le fichier de clé de signature des transferts est endommagé ou dans un format invalide; ne le supprimez pas."
        ) from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise StudentTransferError("La clé de signature des transferts n'est pas une clé Ed25519 valide.")
    return key


def _load_or_create_private_key(paths, establishment_id: int) -> Ed25519PrivateKey:
    key_path = _key_path(paths, establishment_id)
    with _KEY_LOCK:
        # L'ACL est réglée au provisionnement uniquement. La rejouer à chaque lecture
        # peut révoquer les droits hérités du compte Windows de l'installation.
        if key_path.is_file():
            return _read_private_key(key_path)

        _secure_key_directory(key_path.parent)
        if key_path.is_file():
            return _read_private_key(key_path)

        private_key = Ed25519PrivateKey.generate()
        encoded = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        temporary = key_path.with_name(f"{key_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            if os.name != "nt":
                temporary.chmod(0o600)
            # Installe la clé sans remplacer une clé créée concurremment par un autre
            # processus. Windows rename échoue si la cible existe; POSIX utilise link.
            if os.name == "nt":
                os.rename(temporary, key_path)
            else:
                os.link(temporary, key_path)
                temporary.unlink()
        except FileExistsError:
            temporary.unlink(missing_ok=True)
            return _read_private_key(key_path)
        except OSError as exc:
            temporary.unlink(missing_ok=True)
            raise StudentTransferError("Impossible d'enregistrer la clé de signature des transferts.") from exc
        return private_key


def transfer_key_fingerprint(paths, establishment_id: int) -> str:
    private_key = _load_or_create_private_key(paths, establishment_id)
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return hashlib.sha256(public_bytes).hexdigest().upper()


def _make_school_history(student: Student, establishment_id: int) -> list[dict[str, Any]]:
    histories: list[dict[str, Any]] = []
    total_rows = 0
    enrollments = sorted(
        student.enrollments,
        key=lambda item: (item.school_year.start_date or date.min, item.school_year.label),
    )
    for enrollment in enrollments:
        academic_class = enrollment.academic_class
        year = enrollment.school_year
        class_establishment_id = academic_class.establishment_id or year.establishment_id or 1
        if class_establishment_id != establishment_id or year.status != STATUS_CLOTUREE:
            continue
        results = []
        for grade in sorted(enrollment.grades, key=lambda item: (item.period.display_order, item.subject.name.casefold())):
            period = grade.period
            if period.status != STATUS_CLOTUREE or grade.status not in ("NUMERIQUE", "ABSENT", "DISPENSE"):
                continue
            results.append(
                {
                    "period": period.name[:100],
                    "subject": grade.subject.name[:120],
                    "status": grade.status,
                    "value": str(grade.numeric_value) if grade.status == "NUMERIQUE" and grade.numeric_value is not None else None,
                    "max_score": str(grade.subject.max_score),
                }
            )
        total_rows += len(results)
        if total_rows > MAX_TRANSFER_GRADE_ROWS:
            raise StudentTransferError("Le parcours comporte trop de résultats pour un seul paquet de transfert.")
        histories.append(
            {
                "school_year": year.label[:32],
                "cycle": (academic_class.cycle_name or "Cycle non précisé")[:80],
                "level": (academic_class.level_label or "")[:80],
                "class": academic_class.name[:60],
                "annual_decision": (enrollment.annual_decision or "")[:40] or None,
                "results": results,
            }
        )
    if len(histories) > MAX_TRANSFER_HISTORY_YEARS:
        raise StudentTransferError("Le parcours de l'élève dépasse la limite d'années prise en charge.")
    return histories


def _validate_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != TRANSFER_SCHEMA:
        raise StudentTransferError("Version ou structure du dossier de transfert non prise en charge.")
    try:
        uuid.UUID(str(payload["transfer_id"]))
        datetime.fromisoformat(str(payload["issued_at"]).replace("Z", "+00:00"))
        student = payload["student"]
        source = payload["source_establishment"]
        histories = payload["school_history"]
        consent = payload["authorization"]
    except (KeyError, TypeError, ValueError) as exc:
        raise StudentTransferError("Le dossier de transfert est incomplet ou mal formé.") from exc
    if not isinstance(student, dict) or not isinstance(source, dict) or not isinstance(histories, list) or not isinstance(consent, dict):
        raise StudentTransferError("Le dossier de transfert contient des sections invalides.")
    required_identity = ("source_code", "last_name", "first_names", "sex", "birth_date")
    if any(not isinstance(student.get(key), str) or not student[key].strip() for key in required_identity):
        raise StudentTransferError("L'identité minimale de l'élève est incomplète.")
    if len(student["source_code"]) > 40 or len(student["last_name"]) > 100 or len(student["first_names"]) > 150:
        raise StudentTransferError("Une donnée d'identité dépasse la longueur autorisée.")
    if student["sex"] not in ("M", "F"):
        raise StudentTransferError("Le sexe transmis n'est pas valide.")
    try:
        birth_date = date.fromisoformat(student["birth_date"])
    except ValueError as exc:
        raise StudentTransferError("La date de naissance transmise n'est pas valide.") from exc
    if birth_date >= date.today():
        raise StudentTransferError("La date de naissance transmise doit être passée.")
    if student.get("birth_place") is not None and (not isinstance(student["birth_place"], str) or len(student["birth_place"]) > 120):
        raise StudentTransferError("Le lieu de naissance transmis n'est pas valide.")
    for key, limit in (("code", 50), ("name", 200)):
        if not isinstance(source.get(key), str) or not source[key].strip() or len(source[key]) > limit:
            raise StudentTransferError("L'identification de l'établissement source est invalide.")
    if consent.get("family_or_authority_confirmed") is not True:
        raise StudentTransferError("L'autorisation familiale ou administrative n'est pas attestée dans le paquet.")
    if len(histories) > MAX_TRANSFER_HISTORY_YEARS:
        raise StudentTransferError("Le dossier contient trop d'années scolaires.")
    total_rows = 0
    for history in histories:
        if not isinstance(history, dict):
            raise StudentTransferError("Une année du parcours scolaire est invalide.")
        for key, limit in (("school_year", 32), ("cycle", 80), ("level", 80), ("class", 60)):
            if not isinstance(history.get(key, ""), str) or len(history.get(key, "")) > limit:
                raise StudentTransferError("Un libellé de parcours scolaire est invalide.")
        results = history.get("results")
        if not isinstance(results, list):
            raise StudentTransferError("Les résultats d'une année sont invalides.")
        total_rows += len(results)
        if total_rows > MAX_TRANSFER_GRADE_ROWS:
            raise StudentTransferError("Le dossier contient trop de lignes de résultats.")
        for result in results:
            if not isinstance(result, dict) or result.get("status") not in ("NUMERIQUE", "ABSENT", "DISPENSE"):
                raise StudentTransferError("Un résultat transmis a un statut non valide.")
            if not isinstance(result.get("subject"), str) or not result["subject"] or len(result["subject"]) > 120:
                raise StudentTransferError("Une matière transmise n'est pas valide.")
            if not isinstance(result.get("period"), str) or not result["period"] or len(result["period"]) > 100:
                raise StudentTransferError("Une période transmise n'est pas valide.")
            try:
                maximum = Decimal(str(result["max_score"]))
                value = Decimal(str(result["value"])) if result.get("value") is not None else None
            except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
                raise StudentTransferError("Une valeur de résultat transmise n'est pas numérique.") from exc
            if not maximum.is_finite() or maximum <= 0:
                raise StudentTransferError("Le barème transmis est invalide.")
            if result["status"] == "NUMERIQUE":
                if value is None or not value.is_finite() or value < 0 or value > maximum:
                    raise StudentTransferError("Une note numérique est en dehors du barème transmis.")
            elif value is not None:
                raise StudentTransferError("Un résultat absent ou dispensé ne doit pas contenir de note.")
    # Keep the data model intentionally minimal: these keys must never be exported.
    forbidden_identity_fields = {"father_name", "mother_name", "emergency_contact_name", "emergency_contact_phone", "photo", "observations", "absences", "payments"}
    if forbidden_identity_fields.intersection(student):
        raise StudentTransferError("Le paquet contient des données exclues du passeport scolaire.")
    return payload


def create_transfer_package(*, enrollment: ClassEnrollment, establishment, paths, passphrase: str) -> tuple[bytes, str, str]:
    """Crée un paquet signé et chiffré; retourne le JSON, l'identifiant et l'empreinte source."""
    if not isinstance(passphrase, str) or len(passphrase) < PASSPHRASE_MIN_LENGTH:
        raise StudentTransferError(f"La phrase secrète doit contenir au moins {PASSPHRASE_MIN_LENGTH} caractères.")
    if not enrollment.is_active:
        raise StudentTransferError("Seule une inscription active peut servir à préparer un dossier de transfert.")
    student = enrollment.student
    source_id = int(student.establishment_id or enrollment.academic_class.establishment_id or 1)
    if source_id != int(establishment.id):
        raise StudentTransferError("L'élève n'appartient pas à l'établissement actuellement sélectionné.")
    transfer_id = str(uuid.uuid4())
    payload = {
        "schema": TRANSFER_SCHEMA,
        "transfer_id": transfer_id,
        "issued_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "authorization": {"family_or_authority_confirmed": True},
        "source_establishment": {"code": establishment.code, "name": establishment.name},
        "student": {
            "source_code": student.unique_code,
            "last_name": student.last_name,
            "first_names": student.first_names,
            "sex": student.sex,
            "birth_date": student.birth_date.isoformat(),
        },
        "school_history": _make_school_history(student, source_id),
    }
    _validate_payload(payload)
    plain = _canonical(payload)
    salt = os.urandom(16)
    nonce = os.urandom(12)
    signing_key = _load_or_create_private_key(paths, source_id)
    public_key = signing_key.public_key()
    public_bytes = public_key.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    fingerprint = hashlib.sha256(public_bytes).hexdigest().upper()
    header = {
        "schema": TRANSFER_SCHEMA,
        "cipher": "AES-256-GCM",
        "kdf": "SCRYPT-16384-8-1",
        "salt": _b64encode(salt),
        "nonce": _b64encode(nonce),
        "source_public_key": _b64encode(public_bytes),
        "source_fingerprint": fingerprint,
        "source_code": establishment.code,
        "source_name": establishment.name,
        "transfer_id": transfer_id,
    }
    key = Scrypt(salt=salt, length=32, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P).derive(passphrase.encode("utf-8"))
    ciphertext = AESGCM(key).encrypt(nonce, plain, _canonical(header))
    signed_part = {"header": header, "ciphertext": _b64encode(ciphertext)}
    signature = signing_key.sign(_canonical(signed_part))
    package = {**signed_part, "signature": _b64encode(signature)}
    raw = _canonical(package)
    if len(raw) > MAX_TRANSFER_PACKAGE_BYTES:
        raise StudentTransferError("Le paquet dépasse la taille maximale de transfert (2 Mio).")
    return raw, transfer_id, fingerprint


def inspect_transfer_package(raw: bytes, *, passphrase: str, expected_fingerprint: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Vérifie la signature, l'empreinte confirmée hors bande, puis déchiffre et valide le paquet."""
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_TRANSFER_PACKAGE_BYTES:
        raise StudentTransferError("Le fichier de transfert est vide ou dépasse 2 Mio.")
    if not isinstance(passphrase, str) or len(passphrase) < PASSPHRASE_MIN_LENGTH or len(passphrase) > 256:
        raise StudentTransferError("La phrase secrète est absente ou invalide.")
    expected = re.sub(r"[^0-9A-Fa-f]", "", str(expected_fingerprint or "")).upper()
    if not re.fullmatch(r"[0-9A-F]{64}", expected):
        raise StudentTransferError("Saisissez l'empreinte source complète de 64 caractères, obtenue séparément de l'école émettrice.")
    try:
        package = json.loads(raw.decode("utf-8"))
        header = package["header"]
        ciphertext = _b64decode(package["ciphertext"])
        signature = _b64decode(package["signature"], expected_length=64)
        public_bytes = _b64decode(header["source_public_key"], expected_length=32)
        salt = _b64decode(header["salt"], expected_length=16)
        nonce = _b64decode(header["nonce"], expected_length=12)
    except StudentTransferError:
        raise
    except Exception as exc:
        raise StudentTransferError("Le fichier n'est pas un paquet de transfert OviCloud valide.") from exc
    if not isinstance(header, dict) or header.get("schema") != TRANSFER_SCHEMA or header.get("cipher") != "AES-256-GCM" or header.get("kdf") != "SCRYPT-16384-8-1":
        raise StudentTransferError("Le format cryptographique du paquet n'est pas pris en charge.")
    fingerprint = hashlib.sha256(public_bytes).hexdigest().upper()
    if header.get("source_fingerprint") != fingerprint or fingerprint != expected:
        raise StudentTransferError("L'empreinte de la clé du paquet ne correspond pas à celle confirmée séparément.")
    try:
        public_key = Ed25519PublicKey.from_public_bytes(public_bytes)
        public_key.verify(signature, _canonical({"header": header, "ciphertext": package["ciphertext"]}))
    except Exception as exc:
        raise StudentTransferError("La signature est invalide : le paquet est altéré ou n'a pas été signé par la clé annoncée.") from exc
    key = Scrypt(salt=salt, length=32, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P).derive(passphrase.encode("utf-8"))
    try:
        plain = AESGCM(key).decrypt(nonce, ciphertext, _canonical(header))
        payload = json.loads(plain.decode("utf-8"))
    except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StudentTransferError("Déchiffrement impossible : phrase secrète incorrecte ou contenu endommagé.") from exc
    _validate_payload(payload)
    if payload["transfer_id"] != header.get("transfer_id"):
        raise StudentTransferError("L'identifiant du contenu ne correspond pas à l'enveloppe signée.")
    if payload["source_establishment"]["code"] != header.get("source_code") or payload["source_establishment"]["name"] != header.get("source_name"):
        raise StudentTransferError("L'établissement du contenu ne correspond pas à l'enveloppe signée.")
    return payload, {"fingerprint": fingerprint, "raw_sha256": hashlib.sha256(raw).hexdigest(), "source_code": header["source_code"], "source_name": header["source_name"]}


def import_transfer_payload(*, payload: dict[str, Any], package_info: dict[str, str], target_class: AcademicClass, actor, destination_establishment_id: int, status_ids: list[str]) -> tuple[Student, ClassEnrollment, StudentTransferRecord]:
    """Crée la fiche locale et une inscription; l'historique transféré est archivé en lecture seule."""
    _validate_payload(payload)
    if target_class.school_year.is_closed or not target_class.is_active:
        raise StudentTransferError("Choisissez une classe active appartenant à une année scolaire ouverte.")
    target_establishment = int(target_class.establishment_id or target_class.school_year.establishment_id or 1)
    if target_establishment != int(destination_establishment_id):
        raise StudentTransferError("La classe d'accueil n'appartient pas à l'établissement actuellement sélectionné.")
    destination = db.session.get(Establishment, destination_establishment_id)
    if destination and payload["source_establishment"]["code"].casefold() == destination.code.casefold():
        raise StudentTransferError("Le dossier doit provenir d'un autre établissement.")
    transfer_id = payload["transfer_id"]
    if StudentTransferRecord.query.filter_by(transfer_id=transfer_id).first() is not None:
        raise StudentTransferError("Ce dossier de transfert a déjà été importé dans cette installation.")
    if StudentTransferRecord.query.filter_by(package_sha256=package_info["raw_sha256"]).first() is not None:
        raise StudentTransferError("Ce fichier a déjà été importé dans cette installation.")

    identity = payload["student"]
    birth_date = date.fromisoformat(identity["birth_date"])
    if birth_date >= target_class.school_year.age_reference_date:
        raise StudentTransferError("La date de naissance transmise est postérieure à la référence de l'année d'accueil.")
    normalized_last = " ".join(identity["last_name"].split()).upper()
    normalized_first = " ".join(part[:1].upper() + part[1:] for part in identity["first_names"].split())
    duplicate = Student.query.filter(
        Student.establishment_id == destination_establishment_id,
        Student.last_name == normalized_last,
        Student.birth_date == birth_date,
        Student.sex == identity["sex"],
        # Exact full name and date are only a collision warning; never merge identities automatically.
        Student.first_names == normalized_first,
    ).first()
    if duplicate:
        raise StudentTransferError(
            f"Un dossier local correspond déjà exactement à cette identité (matricule {duplicate.unique_code}). "
            "Vérifiez manuellement s'il s'agit du même élève avant de poursuivre."
        )
    try:
        selected_statuses = validate_student_status_ids(
            status_ids,
            destination_establishment_id,
            require_at_least_one=True,
        )
    except StudentStatusError as exc:
        raise StudentTransferError(str(exc)) from exc

    student = Student(
        establishment_id=destination_establishment_id,
        unique_code=generate_student_code(),
        last_name=normalized_last,
        first_names=normalized_first,
        sex=identity["sex"],
        birth_date=birth_date,
        birth_place=identity.get("birth_place"),
    )
    enrollment = ClassEnrollment(
        student=student,
        academic_class=target_class,
        school_year=target_class.school_year,
        school_year_id=target_class.school_year_id,
        class_id=target_class.id,
        roll_number=next_roll_number(target_class.id),
        is_active=True,
    )
    record = StudentTransferRecord(
        transfer_id=transfer_id,
        package_sha256=package_info["raw_sha256"],
        student=student,
        enrollment=enrollment,
        source_establishment_code=payload["source_establishment"]["code"],
        source_establishment_name=payload["source_establishment"]["name"],
        source_key_fingerprint=package_info["fingerprint"],
        source_student_code=identity["source_code"],
        history_json=json.dumps(payload["school_history"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        family_authorization_confirmed=True,
        imported_by=actor,
        imported_at=utcnow_naive(),
    )
    db.session.add_all([student, enrollment, record])
    db.session.flush()
    replace_enrollment_student_statuses(enrollment.id, selected_statuses)
    return student, enrollment, record
