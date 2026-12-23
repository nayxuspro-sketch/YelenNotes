"""Tests de sécurité des sauvegardes chiffrées et de leur restauration HTTP."""

from __future__ import annotations

from datetime import date
import io

import pytest

from tests.conftest import extract_csrf_token
from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.models import BackupRecord, Student
from yelen_notes.paths import build_runtime_paths
from yelen_notes.services.backup_encryption import (
    BackupEncryptionError,
    decrypt_backup_stream,
    encrypt_backup_stream,
)
from yelen_notes.services.backup_service import (
    create_safe_backup,
    restore_from_backup_archive,
    verify_backup_archive,
)


def _login_as_super_admin(client) -> None:
    page = client.get("/connexion")
    client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": "admin",
            "password": "AdminPass2026!",
        },
        follow_redirects=True,
    )


def test_encrypted_backup_stream_round_trip_and_large_chunks():
    plaintext = (b"OviCloud Notes backup test payload\x00\xff" * 40_000) + b"last bytes"
    encrypted = io.BytesIO()
    count = encrypt_backup_stream(io.BytesIO(plaintext), encrypted, "Une phrase de passe solide 2026")

    ciphertext = encrypted.getvalue()
    assert count == len(plaintext)
    assert ciphertext.startswith(b"OVICLOUD-BACKUP\x01")
    assert b"OviCloud Notes backup test payload" not in ciphertext

    decrypted = io.BytesIO()
    decrypted_count = decrypt_backup_stream(
        io.BytesIO(ciphertext), decrypted, "Une phrase de passe solide 2026"
    )
    assert decrypted_count == len(plaintext)
    assert decrypted.getvalue() == plaintext


def test_encrypted_backup_rejects_wrong_passphrase_tampering_and_truncation():
    encrypted = io.BytesIO()
    encrypt_backup_stream(io.BytesIO(b"sauvegarde" * 20_000), encrypted, "Phrase secrète forte 2026")
    ciphertext = encrypted.getvalue()

    failed_output = io.BytesIO(b"keep-this-prefix")
    failed_output.seek(0, io.SEEK_END)
    with pytest.raises(BackupEncryptionError, match="Phrase secrète incorrecte"):
        decrypt_backup_stream(
            io.BytesIO(ciphertext), failed_output, "Autre phrase secrète forte 2026"
        )
    assert failed_output.getvalue() == b"keep-this-prefix"

    altered = bytearray(ciphertext)
    altered[60] ^= 0x01
    with pytest.raises(BackupEncryptionError, match="Phrase secrète incorrecte"):
        decrypt_backup_stream(io.BytesIO(altered), io.BytesIO(), "Phrase secrète forte 2026")

    with pytest.raises(BackupEncryptionError, match="tronquée"):
        decrypt_backup_stream(io.BytesIO(ciphertext[:-9]), io.BytesIO(), "Phrase secrète forte 2026")

    with pytest.raises(BackupEncryptionError, match="données finales inattendues"):
        decrypt_backup_stream(
            io.BytesIO(ciphertext + b"trailing"), io.BytesIO(), "Phrase secrète forte 2026"
        )


def test_encrypted_backup_requires_long_passphrase():
    with pytest.raises(BackupEncryptionError, match="au moins 16 caractères"):
        encrypt_backup_stream(io.BytesIO(b"data"), io.BytesIO(), "short")


def test_admin_exports_and_restores_authenticated_encrypted_backup(app, configured_school, tmp_path):
    paths = app.config["RUNTIME_PATHS"]
    with app.app_context():
        student = Student(
            unique_code="ENC-2026-0001",
            last_name="SAWADOGO",
            first_names="Awa",
            sex="F",
            birth_date=date(2015, 4, 12),
        )
        db.session.add(student)
        db.session.commit()
        student_id = student.id
        archive = create_safe_backup(
            paths,
            app_version=app.config["APP_VERSION"],
            trigger_type="MANUAL",
            created_by="admin",
            notes="Test export chiffré",
        )
        record = BackupRecord.query.filter_by(filename=archive.name).one()
        record_id = record.id
        db.session.delete(student)
        db.session.commit()
        assert db.session.get(Student, student_id) is None

    client = app.test_client()
    _login_as_super_admin(client)
    page = client.get("/administration/sauvegardes")
    assert page.status_code == 200
    csrf_token = extract_csrf_token(page.data)
    drill_response = client.post(
        f"/administration/sauvegardes/{record_id}/test-restauration",
        data={"csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert drill_response.status_code == 200
    assert "Test de restauration isolé réussi" in drill_response.data.decode("utf-8")
    with app.app_context():
        assert db.session.get(Student, student_id) is None

    passphrase = "Phrase de sauvegarde robuste 2026"
    export_response = client.post(
        f"/administration/sauvegardes/{record_id}/telecharger",
        data={
            "csrf_token": csrf_token,
            "backup_encryption_passphrase": passphrase,
            "backup_encryption_confirmation": passphrase,
        },
    )
    assert export_response.status_code == 200
    assert export_response.headers["Content-Disposition"].endswith(".ovb")

    encrypted_path = tmp_path / "school-backup.ovb"
    encrypted_path.write_bytes(export_response.data)
    with app.app_context():
        assert verify_backup_archive(encrypted_path).is_valid is False

    restore_response = client.post(
        "/administration/sauvegardes/restaurer",
        data={
            "csrf_token": csrf_token,
            "confirm_word": "RESTAURER",
            "backup_decryption_passphrase": passphrase,
            "backup_zip": (io.BytesIO(export_response.data), "school-backup.ovb"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert restore_response.status_code == 302
    with app.app_context():
        assert db.session.get(Student, student_id) is not None


def test_encrypted_backup_moves_and_restores_on_independent_installation(app, configured_school, tmp_path):
    source_paths = app.config["RUNTIME_PATHS"]
    with app.app_context():
        student = Student(
            unique_code="PORTABLE-2026-0001",
            last_name="DIALLO",
            first_names="Moussa",
            sex="M",
            birth_date=date(2016, 7, 9),
        )
        db.session.add(student)
        db.session.commit()
        student_code = student.unique_code
        archive = create_safe_backup(
            source_paths,
            app_version=app.config["APP_VERSION"],
            trigger_type="MANUAL",
            created_by="admin",
        )
        app_version = app.config["APP_VERSION"]

    encrypted = io.BytesIO()
    with archive.open("rb") as source:
        encrypt_backup_stream(source, encrypted, "Phrase de transport robuste 2026")

    # Simule le déplacement du seul fichier chiffré vers une installation indépendante.
    moved_file = tmp_path / "transfert.ovb"
    moved_file.write_bytes(encrypted.getvalue())
    target_paths = build_runtime_paths(data_dir_override=tmp_path / "autre-installation")
    target_app = create_app(runtime_paths=target_paths, auto_init_db=True)
    restored_archive = tmp_path / "restauration.zip"

    with target_app.app_context():
        with moved_file.open("rb") as source, restored_archive.open("wb") as destination:
            decrypt_backup_stream(source, destination, "Phrase de transport robuste 2026")
        result = restore_from_backup_archive(
            restored_archive,
            target_paths,
            app_version=app_version,
            restored_by="admin-cible",
        )
        assert result.is_valid
        restored_student = Student.query.filter_by(unique_code=student_code).one_or_none()
        assert restored_student is not None
        assert restored_student.last_name == "DIALLO"


def test_encrypted_upload_rejects_wrong_passphrase_without_restoring(app, configured_school):
    paths = app.config["RUNTIME_PATHS"]
    with app.app_context():
        backup = create_safe_backup(
            paths,
            app_version=app.config["APP_VERSION"],
            trigger_type="MANUAL",
            created_by="admin",
        )
        before_db = paths.db_path.read_bytes()
        before_pre_restore = sorted(paths.backups_dir.glob("yelen_notes_backup_pre_restore_*.zip"))
    encrypted = io.BytesIO()
    with backup.open("rb") as source:
        encrypt_backup_stream(source, encrypted, "Phrase de sauvegarde robuste 2026")

    client = app.test_client()
    _login_as_super_admin(client)
    page = client.get("/administration/sauvegardes")
    restore_response = client.post(
        "/administration/sauvegardes/restaurer",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "confirm_word": "RESTAURER",
            "backup_decryption_passphrase": "Phrase incorrecte mais suffisamment longue",
            "backup_zip": (io.BytesIO(encrypted.getvalue()), "wrong-pass.ovb"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "Phrase secrète incorrecte" in restore_response.data.decode("utf-8")
    with app.app_context():
        assert paths.db_path.read_bytes() == before_db
        assert sorted(paths.backups_dir.glob("yelen_notes_backup_pre_restore_*.zip")) == before_pre_restore
