"""Tests des signatures QR hors ligne des bulletins scolaires."""

from io import BytesIO
from pathlib import Path

import fitz
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import ROLE_SUPER_ADMIN, User
from yelen_notes.services import bulletin_signature_service
from yelen_notes.security import ensure_user_role_synced
from yelen_notes.services.bulletin_signature_service import (
    BulletinSignatureError,
    bulletin_public_key_id,
    export_bulletin_public_key,
    load_or_create_bulletin_signing_key,
    sign_bulletin_pdf,
    verify_bulletin_pdf,
)


def _sample_pdf(page_count=2):
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    for index in range(page_count):
        pdf.setFont("Helvetica", 14)
        pdf.drawString(45, 780, f"BULLETIN SCOLAIRE — élève {index + 1}")
        pdf.drawString(45, 744, f"Moyenne générale : {12 + index},5 / 20")
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def _public_pem(key):
    return key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def test_bulletin_signing_key_is_created_once_and_public_key_export_is_stable(app):
    paths = app.config["RUNTIME_PATHS"]
    private_key = load_or_create_bulletin_signing_key(paths)
    second_load = load_or_create_bulletin_signing_key(paths)
    public_pem, key_id = export_bulletin_public_key(paths)

    assert bulletin_public_key_id(private_key.public_key()) == key_id
    assert bulletin_public_key_id(second_load.public_key()) == key_id
    assert serialization.load_pem_public_key(public_pem) == private_key.public_key()
    assert (paths.data_dir / "keys" / "ovicloud_bulletin_signing_private.pem").is_file()


def test_existing_signing_key_load_does_not_reapply_windows_acl(app, monkeypatch):
    paths = app.config["RUNTIME_PATHS"]
    original = load_or_create_bulletin_signing_key(paths)

    def unexpected_acl_reset(_directory):
        raise AssertionError("ACL ne doit pas être réappliquée à chaque lecture")

    monkeypatch.setattr(bulletin_signature_service, "_lock_key_directory", unexpected_acl_reset)
    loaded = load_or_create_bulletin_signing_key(paths)
    assert loaded.public_key() == original.public_key()


def test_unreadable_local_key_reports_recovery_guidance(tmp_path, monkeypatch):
    key_path = tmp_path / "ovicloud_bulletin_signing_private.pem"
    key_path.write_bytes(b"not-a-private-key")
    monkeypatch.setattr(bulletin_signature_service, "_decode_private_key", lambda stored: stored)

    with pytest.raises(BulletinSignatureError, match="endommagé|format est invalide"):
        bulletin_signature_service._load_private_key(key_path)


def test_key_access_error_includes_path_and_os_diagnostic(tmp_path, monkeypatch):
    key_path = tmp_path / "ovicloud_bulletin_signing_private.pem"

    def deny_read(_path):
        raise PermissionError(13, "Permission denied", str(key_path))

    monkeypatch.setattr(Path, "read_bytes", deny_read)
    with pytest.raises(BulletinSignatureError, match="ovicloud_bulletin_signing_private.pem.*Permission denied"):
        bulletin_signature_service._load_private_key(key_path)


def test_dpapi_failure_is_not_hidden_as_generic_key_parse_error(tmp_path, monkeypatch):
    key_path = tmp_path / "ovicloud_bulletin_signing_private.pem"
    key_path.write_bytes(b"OVC-BULLETIN-DPAPI1\\nencrypted")

    def fail_to_decrypt(_stored):
        raise BulletinSignatureError("Windows DPAPI a refusé la clé locale (erreur 13).")

    monkeypatch.setattr(bulletin_signature_service, "_decode_private_key", fail_to_decrypt)
    with pytest.raises(BulletinSignatureError, match="Impossible de déchiffrer.*DPAPI.*13"):
        bulletin_signature_service._load_private_key(key_path)


def test_signed_multi_page_bulletin_verifies_locally_and_binds_each_page():
    private_key = Ed25519PrivateKey.generate()
    public_pem = _public_pem(private_key)
    signed = sign_bulletin_pdf(
        _sample_pdf(2),
        private_key=private_key,
        issuer_name="École de test",
        document_type="annual",
    )

    result = verify_bulletin_pdf(signed, trusted_public_key_pem=public_pem)
    assert result == {
        "valid": True,
        "key_id": bulletin_public_key_id(private_key.public_key()),
        "issuer": ["École de test"],
        "bulletin_count": 1,
        "page_count": 2,
    }

    modified = fitz.open(stream=signed, filetype="pdf")
    modified[0].insert_text((50, 400), "MODIFICATION NON AUTORISÉE", fontsize=16, color=(1, 0, 0))
    altered = modified.tobytes()
    modified.close()
    with pytest.raises(BulletinSignatureError, match="contenu visuel|texte modifié"):
        verify_bulletin_pdf(altered, trusted_public_key_pem=public_pem)


def test_bulletin_verifier_requires_trusted_key_and_complete_pages():
    signer = Ed25519PrivateKey.generate()
    signed = sign_bulletin_pdf(
        _sample_pdf(2),
        private_key=signer,
        issuer_name="École de test",
        document_type="periodic",
    )
    other_key = Ed25519PrivateKey.generate()
    with pytest.raises(BulletinSignatureError, match="clé non approuvée"):
        verify_bulletin_pdf(signed, trusted_public_key_pem=_public_pem(other_key))

    shortened = fitz.open(stream=signed, filetype="pdf")
    shortened.delete_page(1)
    incomplete = shortened.tobytes()
    shortened.close()
    with pytest.raises(BulletinSignatureError, match="incomplet"):
        verify_bulletin_pdf(incomplete, trusted_public_key_pem=_public_pem(signer))


def test_modified_qr_signature_is_rejected():
    private_key = Ed25519PrivateKey.generate()
    signed = sign_bulletin_pdf(
        _sample_pdf(1),
        private_key=private_key,
        issuer_name="École de test",
        document_type="periodic",
    )
    doc = fitz.open(stream=signed, filetype="pdf")
    page = doc[0]
    images = page.get_images(full=True)
    assert images
    page.delete_image(images[0][0])
    altered = doc.tobytes()
    doc.close()
    with pytest.raises(BulletinSignatureError, match="QR de signature"):
        verify_bulletin_pdf(altered, trusted_public_key_pem=_public_pem(private_key))


def test_super_admin_exports_trusted_key_and_verifies_pdf_in_local_interface(app):
    with app.app_context():
        super_admin = User(
            username="bulletin_signature_admin",
            full_name="Super Admin Signature",
            role=ROLE_SUPER_ADMIN,
            is_active=True,
        )
        super_admin.set_password("BulletinSignaturePass2026!")
        db.session.add(super_admin)
        db.session.flush()
        ensure_user_role_synced(super_admin)
        db.session.commit()
        signing_key = load_or_create_bulletin_signing_key(app.config["RUNTIME_PATHS"])

    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    assert client.post(
        "/connexion",
        data={
            "csrf_token": csrf,
            "username": "bulletin_signature_admin",
            "password": "BulletinSignaturePass2026!",
        },
        follow_redirects=True,
    ).status_code == 200

    key_response = client.get("/administration/bulletins/cle-publique")
    assert key_response.status_code == 200
    assert key_response.mimetype == "application/x-pem-file"
    trusted_pem = key_response.data

    signed_pdf = sign_bulletin_pdf(
        _sample_pdf(1),
        private_key=signing_key,
        issuer_name="École de test",
        document_type="periodic",
    )
    verifier_page = client.get("/administration/bulletins/verifier")
    csrf = extract_csrf_token(verifier_page.data)
    verification_response = client.post(
        "/administration/bulletins/verifier",
        data={
            "csrf_token": csrf,
            "bulletin_pdf": (BytesIO(signed_pdf), "bulletin.pdf"),
            "trusted_public_key": (BytesIO(trusted_pem), "school-key.pem"),
        },
        content_type="multipart/form-data",
    )
    assert verification_response.status_code == 200
    assert "Signature valide" in verification_response.get_data(as_text=True)
    assert "OVC-BUL-" in verification_response.get_data(as_text=True)


def test_bulletin_page_reordering_is_detected():
    signer = Ed25519PrivateKey.generate()
    signed = sign_bulletin_pdf(
        _sample_pdf(2),
        private_key=signer,
        issuer_name="École de test",
        document_type="annual",
    )
    reordered = fitz.open(stream=signed, filetype="pdf")
    reordered.move_page(1, 0)
    altered = reordered.tobytes()
    reordered.close()
    with pytest.raises(BulletinSignatureError, match="Ordre des pages modifié"):
        verify_bulletin_pdf(altered, trusted_public_key_pem=_public_pem(signer))
