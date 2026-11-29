#!/usr/bin/env python3
"""Génère une clé de publication Ed25519; la clé privée doit rester hors du dépôt."""

from __future__ import annotations

import argparse
from getpass import getpass
import os
from pathlib import Path
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from yelen_notes.services.update_signature import private_key_pem, public_key_id, public_key_pem


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-out", required=True, type=Path, help="Chemin sécurisé HORS du dépôt Git")
    parser.add_argument(
        "--public-out",
        type=Path,
        default=ROOT / "config" / "ovicloud_update_pub.pem",
        help="Chemin du fichier public à intégrer à la release",
    )
    parser.add_argument("--force", action="store_true", help="Remplacer les fichiers de sortie existants")
    args = parser.parse_args()

    private_out = args.private_out.expanduser().resolve()
    public_out = args.public_out.expanduser().resolve()
    if private_out.is_relative_to(ROOT):
        parser.error("La clé privée doit être enregistrée hors du dépôt (choisir un coffre ou support hors ligne).")
    if not args.force and (private_out.exists() or public_out.exists()):
        parser.error("Un fichier de sortie existe déjà; utilisez --force uniquement après sauvegarde contrôlée.")
    if private_out == public_out:
        parser.error("Les chemins de sortie privée et publique doivent être différents.")

    passphrase = getpass("Phrase secrète de chiffrement de la clé privée : ")
    if len(passphrase) < 16:
        parser.error("Utilisez une phrase secrète d'au moins 16 caractères.")
    confirmation = getpass("Confirmez la phrase secrète : ")
    if passphrase != confirmation:
        parser.error("Les phrases secrètes ne correspondent pas.")

    key = Ed25519PrivateKey.generate()
    private_out.parent.mkdir(parents=True, exist_ok=True)
    public_out.parent.mkdir(parents=True, exist_ok=True)
    private_flags = os.O_WRONLY | os.O_CREAT
    if args.force:
        if private_out.exists():
            try:
                private_out.chmod(0o600)
            except OSError:
                pass
        private_flags |= os.O_TRUNC
    else:
        private_flags |= os.O_EXCL
    private_fd = os.open(private_out, private_flags, 0o600)
    with os.fdopen(private_fd, "wb") as private_file:
        private_file.write(private_key_pem(key, passphrase.encode("utf-8")))
    public_out.write_bytes(public_key_pem(key.public_key()))
    print(f"Clé privée chiffrée enregistrée hors du dépôt : {private_out}")
    print(f"Clé publique : {public_out}")
    print(f"Identifiant de clé : {public_key_id(key.public_key())}")
    print("Conservez une copie de récupération de la clé privée et de sa phrase secrète séparément.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
