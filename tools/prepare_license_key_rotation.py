#!/usr/bin/env python3
"""Prepare a replacement RSA key and an allowlist of existing licenses, without changing the app.

Run locally on the trusted Super Admin computer with its existing license database. Output includes
one private key file; choose a protected, encrypted disk outside the Git checkout.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric import rsa
from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.models import IssuedLicense
from yelen_notes.paths import build_runtime_paths
from yelen_notes.services.license_legacy_migration import build_legacy_license_allowlist
from yelen_notes.services.license_service import (
    DEFAULT_PUBLISHER_E,
    DEFAULT_PUBLISHER_N_HEX,
    DEPLOYMENT_KEY_FILENAME,
    PUBLISHER_PUB_FILENAME,
    _b64url_decode,
    _rsa_verify_sha256,
    extract_token_from_input,
)


def _write_new(path: Path, content: bytes, mode: int) -> None:
    with path.open("xb") as target:
        target.write(content)
        target.flush()
        os.fsync(target.fileno())
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _read_and_check_legacy_record(record) -> tuple[str, str]:
    """Return serial/token only if the database row matches a signature from the old public key."""
    token = extract_token_from_input(str(record.license_token or ""))
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "YNL1":
        raise ValueError("Un format de licence enregistré n'est pas pris en charge.")
    try:
        payload_bytes = _b64url_decode(parts[1])
        signature = _b64url_decode(parts[2])
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise ValueError("Une licence du registre est illisible.") from exc
    if not isinstance(payload, dict) or payload.get("schema") != "YELEN-LICENSE-V1":
        raise ValueError("Une licence du registre a un schéma inconnu.")
    legacy_key_id = payload.get("key_id")
    if legacy_key_id != "YELEN-PUB-2026":
        raise ValueError("Le registre contient une licence émise avec une ancienne clé différente; migration manuelle requise.")
    if not _rsa_verify_sha256(payload_bytes, signature, int(DEFAULT_PUBLISHER_N_HEX, 16), DEFAULT_PUBLISHER_E):
        raise ValueError("Le registre contient une licence qui ne correspond pas à la clé publique historique.")
    serial = str(payload.get("serial") or "")
    fingerprint = str(payload.get("machine_fingerprint") or "").upper()
    if serial != str(record.license_serial or "") or fingerprint != str(record.machine_fingerprint or "").upper():
        raise ValueError("Les informations d'une licence ne correspondent pas à son registre.")
    return serial, token


def prepare(data_dir: Path, output_dir: Path) -> tuple[str, int]:
    data_dir = data_dir.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    if not data_dir.is_dir():
        raise ValueError("Le répertoire de données de l'installation Super Admin est introuvable.")
    if output_dir == ROOT or ROOT in output_dir.parents:
        raise ValueError("La sortie contenant la clé privée doit rester hors du dépôt Git.")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError("Le répertoire de sortie doit être vide; aucun fichier ne sera écrasé.")

    paths = build_runtime_paths(data_dir_override=data_dir)
    app = create_app(runtime_paths=paths, server_mode="monoposte", auto_init_db=False)
    with app.app_context():
        records = IssuedLicense.query.order_by(IssuedLicense.license_serial.asc(), IssuedLicense.id.asc()).all()
        legacy_tokens: dict[tuple[str, str], tuple[str, str]] = {}
        for record in records:
            serial, token = _read_and_check_legacy_record(record)
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
            legacy_tokens[(serial, digest)] = (serial, token)
        if records and not legacy_tokens:
            raise ValueError("Aucune licence vérifiable n'a été trouvée dans le registre.")

    key = rsa.generate_private_key(public_exponent=DEFAULT_PUBLISHER_E, key_size=2048)
    numbers = key.private_numbers()
    public_numbers = numbers.public_numbers
    key_id = f"YELEN-PUB-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2).upper()}"
    private_tuple = (public_numbers.n, public_numbers.e, numbers.d, key_id)
    public_doc = {
        "schema": "YELEN-PUBLISHER-PUB-V1",
        "key_id": key_id,
        "e": public_numbers.e,
        "n_hex": format(public_numbers.n, "x"),
    }
    private_doc = {
        "schema": "YELEN-DEPLOYMENT-EDITION-V1",
        "edition": "SUPER_ADMIN_DEPLOYMENT",
        "key_id": key_id,
        "e": public_numbers.e,
        "n_hex": format(public_numbers.n, "x"),
        "d_hex": format(numbers.d, "x"),
    }
    manifest = build_legacy_license_allowlist(list(legacy_tokens.values()), private_tuple, key_id)

    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(output_dir, 0o700)
    except OSError:
        pass
    _write_new(output_dir / DEPLOYMENT_KEY_FILENAME, (json.dumps(private_doc, indent=2) + "\n").encode(), 0o600)
    _write_new(output_dir / PUBLISHER_PUB_FILENAME, (json.dumps(public_doc, indent=2) + "\n").encode(), 0o644)
    _write_new(output_dir / "legacy_license_allowlist.json", manifest, 0o600)
    readme = (
        "ROTATION DE CLÉ — FICHIERS PRÉPARÉS, NON ACTIVÉS\n\n"
        f"Nouvel identifiant public : {key_id}\n"
        f"Licences historiques inscrites : {len(legacy_tokens)}\n\n"
        "Ne publiez jamais yelen_deployment_edition.json. Conservez-le sur un volume chiffré "
        "avec accès limité. La clé n'a pas été installée et aucune licence n'a été modifiée.\n"
        "Le fichier legacy_license_allowlist.json ne contient que les numéros de série et les "
        "empreintes SHA-256 des jetons enregistrés; il est signé par la nouvelle clé.\n"
        "La clé publique doit être distribuée dans une mise à jour officielle signée avant "
        "d'importer l'allowlist sur les postes clients. Testez d'abord sur des copies.\n"
    )
    _write_new(output_dir / "LISEZ-MOI_ROTATION.txt", readme.encode("utf-8"), 0o600)
    return key_id, len(legacy_tokens)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path, help="Répertoire de données actif du Super Admin")
    parser.add_argument("--output-dir", required=True, type=Path, help="Dossier vide, chiffré et hors du dépôt Git")
    args = parser.parse_args()
    try:
        key_id, count = prepare(args.data_dir, args.output_dir)
    except Exception as exc:
        parser.error(str(exc))
    print("Préparation terminée sans modifier l'installation ni le registre.")
    print(f"Nouvel identifiant public : {key_id}")
    print(f"Licences inscrites dans l'allowlist signée : {count}")
    print(f"Fichiers créés dans : {args.output_dir.expanduser().resolve()}")
    print("IMPORTANT : gardez la clé privée hors de Git, des postes clients et des sauvegardes non chiffrées.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
