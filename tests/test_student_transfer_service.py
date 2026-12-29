from __future__ import annotations

import base64
import hashlib
import json
import uuid
from datetime import date, datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    CycleDirector,
    EducationalCycle,
    Student,
    User,
)
from yelen_notes.services.student_transfer_service import (
    StudentTransferError,
    create_transfer_package,
    import_transfer_payload,
    TRANSFER_SCHEMA,
    _b64encode,
    _canonical,
    _validate_payload,
    inspect_transfer_package,
    transfer_key_fingerprint,
)


PASSPHRASE = "Transfert scolaire 2026!"


def _payload() -> dict:
    return {
        "schema": TRANSFER_SCHEMA,
        "transfer_id": str(uuid.uuid4()),
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "authorization": {"family_or_authority_confirmed": True},
        "source_establishment": {"code": "ETAB-SOURCE", "name": "École source"},
        "student": {
            "source_code": "SRC-0001",
            "last_name": "OUEDRAOGO",
            "first_names": "Aminata",
            "sex": "F",
            "birth_date": date(2015, 4, 3).isoformat(),
        },
        "school_history": [
            {
                "school_year": "2025-2026",
                "cycle": "Cycle personnalisé",
                "level": "Niveau 4",
                "class": "Groupe B",
                "annual_decision": "ADMIS",
                "results": [
                    {"period": "Année validée", "subject": "Mathématiques", "status": "NUMERIQUE", "value": "15.5", "max_score": "20"}
                ],
            }
        ],
    }


def _signed_encrypted_package(payload: dict) -> tuple[bytes, str]:
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    fingerprint = hashlib.sha256(public_bytes).hexdigest().upper()
    salt = b"s" * 16
    nonce = b"n" * 12
    header = {
        "schema": TRANSFER_SCHEMA,
        "cipher": "AES-256-GCM",
        "kdf": "SCRYPT-16384-8-1",
        "salt": _b64encode(salt),
        "nonce": _b64encode(nonce),
        "source_public_key": _b64encode(public_bytes),
        "source_fingerprint": fingerprint,
        "source_code": payload["source_establishment"]["code"],
        "source_name": payload["source_establishment"]["name"],
        "transfer_id": payload["transfer_id"],
    }
    key = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(PASSPHRASE.encode())
    ciphertext = AESGCM(key).encrypt(nonce, _canonical(payload), _canonical(header))
    ciphertext_b64 = _b64encode(ciphertext)
    signed_part = {"header": header, "ciphertext": ciphertext_b64}
    signature = private_key.sign(_canonical(signed_part))
    return _canonical({**signed_part, "signature": _b64encode(signature)}), fingerprint


def test_transfer_package_checks_fingerprint_signature_and_decrypts():
    raw, fingerprint = _signed_encrypted_package(_payload())

    payload, info = inspect_transfer_package(
        raw,
        passphrase=PASSPHRASE,
        expected_fingerprint=fingerprint.lower(),
    )

    assert payload["student"]["source_code"] == "SRC-0001"
    assert payload["school_history"][0]["cycle"] == "Cycle personnalisé"
    assert info["fingerprint"] == fingerprint
    assert len(info["raw_sha256"]) == 64

    with pytest.raises(StudentTransferError, match="empreinte"):
        inspect_transfer_package(raw, passphrase=PASSPHRASE, expected_fingerprint="A" * 64)


def test_transfer_package_rejects_tampering_and_sensitive_fields():
    raw, fingerprint = _signed_encrypted_package(_payload())
    package = json.loads(raw)
    package["ciphertext"] = _b64encode(b"altered ciphertext")
    with pytest.raises(StudentTransferError, match="signature"):
        inspect_transfer_package(
            _canonical(package),
            passphrase=PASSPHRASE,
            expected_fingerprint=fingerprint,
        )

    unsafe = _payload()
    unsafe["student"]["emergency_contact_phone"] = "+22600000000"
    with pytest.raises(StudentTransferError, match="données exclues"):
        _validate_payload(unsafe)


def test_transfer_payload_rejects_unvalidated_results():
    unsafe = _payload()
    unsafe["school_history"][0]["results"][0]["value"] = "25"
    with pytest.raises(StudentTransferError, match="barème"):
        _validate_payload(unsafe)


def test_transfer_package_can_create_a_local_student_and_read_only_history(app, configured_school):
    from types import SimpleNamespace

    with app.app_context():
        source_student = SimpleNamespace(
            establishment_id=2,
            unique_code="SRC-100",
            last_name="OUEDRAOGO",
            first_names="Aminata",
            sex="F",
            birth_date=date(2015, 4, 3),
            enrollments=[],
        )
        source_enrollment = SimpleNamespace(is_active=True, student=source_student)
        source_establishment = SimpleNamespace(id=2, code="ETAB-SOURCE", name="École source")
        paths = app.config["RUNTIME_PATHS"]
        raw, transfer_id, fingerprint = create_transfer_package(
            enrollment=source_enrollment,
            establishment=source_establishment,
            paths=paths,
            passphrase=PASSPHRASE,
        )
        assert transfer_key_fingerprint(paths, source_establishment.id) == fingerprint
        payload, package_info = inspect_transfer_package(
            raw,
            passphrase=PASSPHRASE,
            expected_fingerprint=fingerprint,
        )

        target_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        actor = db.session.get(User, configured_school["admin_id"])
        from yelen_notes.services.student_status_service import ensure_default_student_statuses

        status_id = ensure_default_student_statuses(1)[0].id
        with pytest.raises(StudentTransferError, match="au moins un statut"):
            import_transfer_payload(
                payload=payload,
                package_info=package_info,
                target_class=target_class,
                actor=actor,
                destination_establishment_id=1,
                status_ids=[],
            )
        student, enrollment, record = import_transfer_payload(
            payload=payload,
            package_info=package_info,
            target_class=target_class,
            actor=actor,
            destination_establishment_id=1,
            status_ids=[str(status_id)],
        )
        db.session.commit()

        assert record.transfer_id == transfer_id
        assert student.unique_code != source_student.unique_code
        assert enrollment.student_id == student.id
        assert record.history_json == "[]"
        assert record.family_authorization_confirmed is True


def test_transfer_routes_are_registered_and_pages_render(client, configured_school):
    token = extract_csrf_token(client.get("/connexion").data)
    logged_in = client.post(
        "/connexion",
        data={"csrf_token": token, "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )
    assert logged_in.status_code == 200

    export_page = client.get("/eleves/transfert-hors-ligne/exporter")
    import_page = client.get("/eleves/transfert-hors-ligne/importer")
    assert export_page.status_code == 200
    assert import_page.status_code == 200
    assert "Passeport scolaire" in export_page.get_data(as_text=True)
    import_html = import_page.get_data(as_text=True)
    assert "vérifier et prévisualiser" in import_html.lower()


def test_cycle_responsible_can_transfer_only_its_cycle(app, client, configured_school):
    with app.app_context():
        primary_cycle = EducationalCycle(establishment_id=1, name="Primaire", is_active=True)
        secondary_cycle = EducationalCycle(
            establishment_id=1,
            name="Post-primaire et Secondaire",
            is_active=True,
        )
        db.session.add_all([primary_cycle, secondary_cycle])
        db.session.flush()

        primary_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        primary_class.cycle_name = primary_cycle.name
        primary_class.cycle_id = primary_cycle.id
        secondary_class = AcademicClass(
            establishment_id=1,
            school_year_id=configured_school["year_id"],
            name="6e A",
            cycle_name=secondary_cycle.name,
            cycle_id=secondary_cycle.id,
            director_name="Direction Test",
            director_title="Le Directeur",
            titulaire_name="",
        )
        db.session.add(secondary_class)
        db.session.flush()

        primary_student = Student(
            unique_code="CYCLE-PRIMARY-001",
            last_name="SAWADOGO",
            first_names="Awa Primaire",
            sex="F",
            birth_date=date(2015, 1, 1),
        )
        secondary_student = Student(
            unique_code="CYCLE-SECONDARY-001",
            last_name="TRAORE",
            first_names="Moussa Secondaire",
            sex="M",
            birth_date=date(2010, 2, 2),
        )
        db.session.add_all([primary_student, secondary_student])
        db.session.flush()
        primary_enrollment = ClassEnrollment(
            student_id=primary_student.id,
            class_id=primary_class.id,
            roll_number=101,
        )
        secondary_enrollment = ClassEnrollment(
            student_id=secondary_student.id,
            class_id=secondary_class.id,
            roll_number=102,
        )
        db.session.add_all([primary_enrollment, secondary_enrollment])
        db.session.add(
            CycleDirector(
                cycle_id=primary_cycle.id,
                title="Le Directeur",
                full_name="Directeur Primaire",
                user_id=configured_school["admin_id"],
            )
        )
        db.session.commit()
        secondary_enrollment_id = secondary_enrollment.id
        primary_class_id = primary_class.id
        secondary_class_id = secondary_class.id

    login_token = extract_csrf_token(client.get("/connexion").data)
    login_response = client.post(
        "/connexion",
        data={"csrf_token": login_token, "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )
    assert login_response.status_code == 200

    export_page = client.get("/eleves/transfert-hors-ligne/exporter")
    export_html = export_page.get_data(as_text=True)
    assert export_page.status_code == 200
    assert "Primaire" in export_html
    assert "Awa Primaire" in export_html
    assert "Moussa Secondaire" not in export_html
    export_response = client.post(
        "/eleves/transfert-hors-ligne/exporter",
        data={
            "csrf_token": extract_csrf_token(export_page.data),
            "enrollment_id": str(secondary_enrollment_id),
            "family_authorization": "1",
            "passphrase": PASSPHRASE,
            "passphrase_confirmation": PASSPHRASE,
        },
    )
    assert export_response.status_code == 403

    import_page = client.get("/eleves/transfert-hors-ligne/importer")
    import_html = import_page.get_data(as_text=True)
    assert import_page.status_code == 200
    assert f'value="{primary_class_id}"' in import_html
    assert "6e A" not in import_html

    raw, fingerprint = _signed_encrypted_package(_payload())
    import_response = client.post(
        "/eleves/transfert-hors-ligne/importer",
        data={
            "csrf_token": extract_csrf_token(import_page.data),
            "action": "confirm",
            "package_b64": base64.urlsafe_b64encode(raw).decode("ascii"),
            "expected_fingerprint": fingerprint,
            "passphrase": PASSPHRASE,
            "target_class_id": str(secondary_class_id),
            "confirm_review": "1",
        },
    )
    assert import_response.status_code == 403
