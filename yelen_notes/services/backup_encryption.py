"""Chiffrement authentifié en flux des copies de sauvegarde destinées au transport."""

from __future__ import annotations

import os
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

BACKUP_ENCRYPTION_MAGIC = b"OVICLOUD-BACKUP\x01"
BACKUP_SALT_BYTES = 16
BACKUP_NONCE_PREFIX_BYTES = 8
BACKUP_TAG_BYTES = 16
BACKUP_CHUNK_BYTES = 1024 * 1024
MAX_BACKUP_PLAINTEXT_BYTES = 520 * 1024 * 1024
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1


class BackupEncryptionError(ValueError):
    """Erreur de format, de phrase secrète ou d'authentification d'une sauvegarde chiffrée."""


def _passphrase_bytes(passphrase: str) -> bytes:
    if not isinstance(passphrase, str) or len(passphrase) < 16:
        raise BackupEncryptionError("La phrase secrète doit contenir au moins 16 caractères.")
    encoded = passphrase.encode("utf-8")
    if len(encoded) > 1024:
        raise BackupEncryptionError("La phrase secrète est trop longue.")
    return encoded


def _derive_key(passphrase: bytes, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P).derive(passphrase)


def _read_exact(source: BinaryIO, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    while remaining:
        chunk = source.read(remaining)
        if not chunk:
            raise BackupEncryptionError("Archive chiffrée tronquée ou mal formée.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def encrypt_backup_stream(source: BinaryIO, destination: BinaryIO, passphrase: str) -> int:
    """Chiffre un flux par blocs AES-256-GCM et renvoie le nombre d'octets protégés."""
    passphrase_raw = _passphrase_bytes(passphrase)
    salt = os.urandom(BACKUP_SALT_BYTES)
    nonce_prefix = os.urandom(BACKUP_NONCE_PREFIX_BYTES)
    header = BACKUP_ENCRYPTION_MAGIC + salt + nonce_prefix
    cipher = AESGCM(_derive_key(passphrase_raw, salt))
    destination.write(header)

    counter = 0
    total = 0
    while True:
        plaintext = source.read(BACKUP_CHUNK_BYTES)
        if not plaintext:
            break
        if len(plaintext) > BACKUP_CHUNK_BYTES:
            raise BackupEncryptionError("Flux source invalide : bloc supérieur à la limite.")
        total += len(plaintext)
        if total > MAX_BACKUP_PLAINTEXT_BYTES:
            raise BackupEncryptionError("Archive de transport trop volumineuse pour le format chiffré (limite : 520 Mio).")
        if counter >= 2**32 - 1:
            raise BackupEncryptionError("Nombre maximal de blocs du format chiffré dépassé.")

        counter_bytes = counter.to_bytes(4, "big")
        nonce = nonce_prefix + counter_bytes
        aad = header + b"DATA" + counter_bytes + len(plaintext).to_bytes(4, "big")
        ciphertext = cipher.encrypt(nonce, plaintext, aad)
        destination.write(len(ciphertext).to_bytes(4, "big"))
        destination.write(ciphertext)
        counter += 1

    count_bytes = counter.to_bytes(4, "big")
    end_nonce = nonce_prefix + count_bytes
    end_tag = cipher.encrypt(end_nonce, b"", header + b"END" + count_bytes)
    destination.write((0).to_bytes(4, "big"))
    destination.write(count_bytes)
    destination.write(end_tag)
    return total


def decrypt_backup_stream(source: BinaryIO, destination: BinaryIO, passphrase: str) -> int:
    """Déchiffre/authentifie tous les blocs; efface la sortie partielle sur toute erreur."""
    try:
        start_position = destination.tell()
    except (AttributeError, OSError):
        start_position = None
    try:
        return _decrypt_backup_stream(source, destination, passphrase)
    except Exception:
        if start_position is not None:
            try:
                destination.seek(start_position)
                destination.truncate()
            except (AttributeError, OSError):
                pass
        raise


def _decrypt_backup_stream(source: BinaryIO, destination: BinaryIO, passphrase: str) -> int:
    passphrase_raw = _passphrase_bytes(passphrase)
    magic = _read_exact(source, len(BACKUP_ENCRYPTION_MAGIC))
    if magic != BACKUP_ENCRYPTION_MAGIC:
        raise BackupEncryptionError("Format de sauvegarde chiffrée non reconnu.")
    salt = _read_exact(source, BACKUP_SALT_BYTES)
    nonce_prefix = _read_exact(source, BACKUP_NONCE_PREFIX_BYTES)
    header = magic + salt + nonce_prefix
    cipher = AESGCM(_derive_key(passphrase_raw, salt))

    counter = 0
    total = 0
    while True:
        length = int.from_bytes(_read_exact(source, 4), "big")
        if length == 0:
            declared_count = int.from_bytes(_read_exact(source, 4), "big")
            end_tag = _read_exact(source, BACKUP_TAG_BYTES)
            if declared_count != counter or source.read(1):
                raise BackupEncryptionError("Archive chiffrée tronquée ou contenant des données finales inattendues.")
            count_bytes = counter.to_bytes(4, "big")
            try:
                cipher.decrypt(
                    nonce_prefix + count_bytes,
                    end_tag,
                    header + b"END" + count_bytes,
                )
            except InvalidTag as exc:
                raise BackupEncryptionError("Phrase secrète incorrecte ou archive chiffrée altérée.") from exc
            return total

        if length < BACKUP_TAG_BYTES + 1 or length > BACKUP_CHUNK_BYTES + BACKUP_TAG_BYTES:
            raise BackupEncryptionError("Taille de bloc invalide dans l'archive chiffrée.")
        if counter >= 2**32 - 1:
            raise BackupEncryptionError("Nombre maximal de blocs du format chiffré dépassé.")

        ciphertext = _read_exact(source, length)
        counter_bytes = counter.to_bytes(4, "big")
        plaintext_size = length - BACKUP_TAG_BYTES
        nonce = nonce_prefix + counter_bytes
        aad = header + b"DATA" + counter_bytes + plaintext_size.to_bytes(4, "big")
        try:
            plaintext = cipher.decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise BackupEncryptionError("Phrase secrète incorrecte ou archive chiffrée altérée.") from exc
        total += len(plaintext)
        if total > MAX_BACKUP_PLAINTEXT_BYTES:
            raise BackupEncryptionError("Archive de transport déchiffrée trop volumineuse (limite : 520 Mio).")
        destination.write(plaintext)
        counter += 1
