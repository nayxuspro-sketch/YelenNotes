#!/usr/bin/env python3
"""Signe hors ligne un ZIP de release OviCloud Notes pour l'installation via l'updater."""

from __future__ import annotations

import argparse
from getpass import getpass
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from yelen_notes.services.update_service import inspect_signable_update_zip
from yelen_notes.services.update_signature import (
    create_signed_update_bundle,
    load_private_key,
    load_public_key,
    public_key_id,
)


PASSPHRASE_ENV = "OVICLOUD_UPDATE_KEY_PASSPHRASE"


def _read_passphrase() -> bytes:
    """Lit la phrase secrète depuis l'environnement CI ou la demande localement."""
    passphrase = os.environ.pop(PASSPHRASE_ENV, None)
    if passphrase is None:
        passphrase = getpass("Phrase secrète de la clé privée : ")
    if not passphrase:
        raise ValueError("La phrase secrète de la clé privée est vide.")
    return passphrase.encode("utf-8")


def _validate_signing_key(private_key, public_key_path: Path | None = None) -> None:
    """Refuse de signer avec une clé qui n'est pas celle provisionnée chez les clients."""
    trusted_path = public_key_path or ROOT / "config" / "ovicloud_update_pub.pem"
    if not trusted_path.is_file():
        raise ValueError("Clé publique de confiance introuvable dans config/ovicloud_update_pub.pem.")
    trusted_key = load_public_key(trusted_path.read_bytes())
    if public_key_id(private_key.public_key()) != public_key_id(trusted_key):
        raise ValueError("La clé privée ne correspond pas à la clé publique de confiance des clients.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_zip", type=Path, help="ZIP source complet ou distribution Windows ONEDIR")
    parser.add_argument("signed_bundle", type=Path, help="ZIP signé à joindre à la release GitHub")
    parser.add_argument("--private-key", required=True, type=Path, help="Clé Ed25519 chiffrée hors dépôt")
    parser.add_argument("--force", action="store_true", help="Remplacer atomiquement un paquet signé existant")
    args = parser.parse_args()

    package_path = args.package_zip.expanduser().resolve()
    output_path = args.signed_bundle.expanduser().resolve()
    key_path = args.private_key.expanduser().resolve()
    if key_path.is_relative_to(ROOT):
        parser.error("La clé privée doit rester hors du dépôt Git.")
    if not package_path.is_file() or not key_path.is_file():
        parser.error("Le ZIP ou le fichier de clé privée est introuvable.")
    if package_path == output_path or key_path == output_path:
        parser.error("Le fichier signé doit avoir un chemin distinct du ZIP et de la clé privée.")
    if output_path.exists() and not args.force:
        parser.error("Le paquet signé existe déjà; choisissez un autre chemin ou utilisez --force explicitement.")

    try:
        payload = package_path.read_bytes()
        version, _prefix = inspect_signable_update_zip(payload)
        private_key = load_private_key(key_path.read_bytes(), _read_passphrase())
        _validate_signing_key(private_key)
        signed = create_signed_update_bundle(payload, version=version, private_key=private_key)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if args.force:
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=output_path.parent, prefix=f".{output_path.name}.", suffix=".tmp", delete=False
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(signed)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, output_path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    else:
        with output_path.open("xb") as output_file:
            output_file.write(signed)
    print(f"Paquet signé pour OviCloud Notes v{version} : {output_path}")
    print(f"Identifiant de clé : {public_key_id(private_key.public_key())}")
    print("Publiez uniquement ce ZIP signé comme asset de la release; ne publiez jamais la clé privée.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
