#!/usr/bin/env python3
"""Provisionne une clé Ed25519 de mise à jour depuis Windows, sans dépendre du dépôt source."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import os
from pathlib import Path
import subprocess
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def _key_id(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return "OVC-UPD-" + hashlib.sha256(raw).hexdigest().upper()


def _write_exclusive(path: Path, content: bytes, *, private: bool) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, 0o600 if private else 0o644)
    with os.fdopen(descriptor, "wb") as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())


def _restrict_private_acl(path: Path) -> None:
    domain = os.environ.get("USERDOMAIN", "")
    username = os.environ.get("USERNAME", "")
    if not username:
        raise RuntimeError("Impossible d’identifier le compte Windows courant pour protéger la clé privée.")
    account = f"{domain}\\{username}" if domain else username
    result = subprocess.run(
        [
            "icacls.exe",
            str(path),
            "/inheritance:r",
            "/grant:r",
            f"{account}:(F)",
            "*S-1-5-32-544:(F)",  # Administrateurs locaux
            "*S-1-5-18:(F)",  # SYSTEM
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"icacls n’a pas pu protéger la clé privée : {result.stderr.strip()}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-out", required=True, type=Path, help="Clé privée chiffrée, sur support protégé hors ligne")
    parser.add_argument("--public-out", required=True, type=Path, help="Clé publique dans config\\ovicloud_update_pub.pem")
    args = parser.parse_args(argv)

    if os.name != "nt":
        parser.error("Cet outil est prévu pour Windows et applique des ACL NTFS à la clé privée.")
    private_out = args.private_out.expanduser().resolve()
    public_out = args.public_out.expanduser().resolve()
    if private_out == public_out:
        parser.error("Les chemins de sortie privée et publique doivent être différents.")
    try:
        repo_root = Path(__file__).resolve().parents[1]
        if (repo_root / ".git").exists() and private_out.is_relative_to(repo_root):
            parser.error("La clé privée ne doit jamais être placée dans le dépôt Git.")
    except (OSError, ValueError):
        pass
    if private_out.exists() or public_out.exists():
        parser.error("Un fichier de sortie existe déjà; aucun fichier ne sera écrasé.")

    passphrase = getpass.getpass("Phrase secrète de chiffrement (au moins 16 caractères) : ")
    confirmation = getpass.getpass("Confirmez la phrase secrète : ")
    if len(passphrase) < 16 or passphrase != confirmation:
        parser.error("Phrase secrète trop courte ou confirmation différente.")

    private_out.parent.mkdir(parents=True, exist_ok=True)
    public_out.parent.mkdir(parents=True, exist_ok=True)
    private_created = False
    public_created = False
    try:
        key = Ed25519PrivateKey.generate()
        private_pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.BestAvailableEncryption(passphrase.encode("utf-8")),
        )
        public_pem = key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        _write_exclusive(private_out, private_pem, private=True)
        private_created = True
        _restrict_private_acl(private_out)
        _write_exclusive(public_out, public_pem, private=False)
        public_created = True

        # Vérification locale de cohérence des deux fichiers après écriture.
        loaded_private = serialization.load_pem_private_key(
            private_out.read_bytes(), password=passphrase.encode("utf-8")
        )
        loaded_public = serialization.load_pem_public_key(public_out.read_bytes())
        if not isinstance(loaded_private, Ed25519PrivateKey) or not isinstance(loaded_public, Ed25519PublicKey):
            raise RuntimeError("Le format Ed25519 des fichiers de sortie est invalide.")
        if loaded_private.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ) != loaded_public.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ):
            raise RuntimeError("La paire de clés écrite ne correspond pas.")
    except Exception as exc:
        if public_created:
            public_out.unlink(missing_ok=True)
        if private_created:
            private_out.unlink(missing_ok=True)
        parser.error(f"Échec du provisionnement; fichiers partiels supprimés : {exc}")

    print(f"Clé publique provisionnée : {public_out}")
    print(f"Identifiant à vérifier hors bande : {_key_id(key.public_key())}")
    print(f"Clé privée chiffrée : {private_out}")
    print("Conservez la clé privée et sa phrase secrète séparément; ne les envoyez jamais dans le dépôt ni par courriel.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
