"""Tests for the opt-in signed license lease protocol."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from werkzeug.exceptions import Forbidden

from tools import prepare_license_key_rotation as key_rotation

from yelen_notes.extensions import db
from yelen_notes.models import IssuedLicense, LICENSE_MONOPOSTE
from yelen_notes.paths import build_runtime_paths
from yelen_notes.services import license_lease_service as leases
from yelen_notes.services.license_authority_rate_limit import reset_authority_rate_limit_state
from yelen_notes.services.license_service import (
    _b64url_encode,
    _load_valid_deployment_private_key,
    _rsa_sign_sha256,
    generate_signed_license,
    load_deployment_private_key_for_signing,
    LicenseError,
    regenerate_publisher_keypair,
    verify_license_token_signature,
)
from yelen_notes.services.license_legacy_migration import verify_legacy_license_allowlist


@pytest.fixture(scope="module")
def lease_paths(tmp_path_factory):
    root = tmp_path_factory.mktemp("lease-authority")
    paths = build_runtime_paths(data_dir_override=root / "data")
    paths = replace(paths, config_dir=root / "config")
    regenerate_publisher_keypair(paths)
    return paths


def _issue_registered_license(app, paths, *, expires_at=None, updates_entitled=False):
    fingerprint = "YNM-AAAA-BBBB-CCCC-DDDD-1111"
    serial, token, lic_payload = generate_signed_license(
        paths,
        license_type=LICENSE_MONOPOSTE,
        beneficiary_name="École de test",
        machine_fingerprint=fingerprint,
        expires_at=expires_at,
        serial="YN-2026-LEASETEST",
        updates_entitled=updates_entitled,
    )
    with app.app_context():
        db.session.add(
            IssuedLicense(
                license_serial=serial,
                license_type=LICENSE_MONOPOSTE,
                beneficiary_name="École de test",
                machine_fingerprint=fingerprint,
                expires_at=expires_at,
                license_token=token,
                is_revoked=False,
            )
        )
        db.session.commit()
    return token, lic_payload


def test_rotation_preparer_creates_a_matching_pair_and_signed_registry_manifest(app, tmp_path, monkeypatch):
    from yelen_notes.services.license_service import PUBLISHER_PUB_FILENAME, DEPLOYMENT_KEY_FILENAME

    paths = app.config["RUNTIME_PATHS"]
    old_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    old_private_numbers = old_private_key.private_numbers()
    old_n = old_private_numbers.public_numbers.n
    monkeypatch.setattr(key_rotation, "DEFAULT_PUBLISHER_N_HEX", format(old_n, "x"))
    monkeypatch.setattr(key_rotation, "DEFAULT_PUBLISHER_E", 65537)

    serial = "YN-2026-ROTATION-TEST"
    fingerprint = "YNM-AAAA-BBBB-CCCC-DDDD-1111"
    payload = {
        "schema": "YELEN-LICENSE-V1",
        "key_id": "YELEN-PUB-2026",
        "serial": serial,
        "machine_fingerprint": fingerprint,
        "license_type": LICENSE_MONOPOSTE,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = _rsa_sign_sha256(payload_bytes, old_n, old_private_numbers.d)
    token = f"YNL1.{_b64url_encode(payload_bytes)}.{_b64url_encode(signature)}"
    with app.app_context():
        db.session.add(IssuedLicense(
            license_serial=serial,
            license_type=LICENSE_MONOPOSTE,
            beneficiary_name="École rotation test",
            machine_fingerprint=fingerprint,
            license_token=token,
        ))
        db.session.commit()

    original_deployment_key = (paths.config_dir / "yelen_deployment_edition.json").read_bytes()
    output_dir = tmp_path / "prepared-rotation"
    key_id, count = key_rotation.prepare(paths.data_dir, output_dir)

    assert count == 1
    private_path = output_dir / DEPLOYMENT_KEY_FILENAME
    public_path = output_dir / PUBLISHER_PUB_FILENAME
    manifest_path = output_dir / "legacy_license_allowlist.json"
    assert private_path.is_file() and public_path.is_file() and manifest_path.is_file()
    assert (paths.config_dir / DEPLOYMENT_KEY_FILENAME).read_bytes() == original_deployment_key

    prepared_paths = replace(paths, config_dir=output_dir)
    private = _load_valid_deployment_private_key(prepared_paths)
    assert private is not None and private[3] == key_id
    manifest_payload, entries = verify_legacy_license_allowlist(prepared_paths, manifest_path.read_bytes())
    assert manifest_payload["issuer_key_id"] == key_id
    assert entries == frozenset({(serial, hashlib.sha256(token.encode()).hexdigest())})


def test_legacy_license_migration_upload_route_imports_only_verified_manifest(app):
    from tests.conftest import extract_csrf_token
    from yelen_notes.services.license_legacy_migration import create_legacy_license_allowlist

    paths = app.config["RUNTIME_PATHS"]
    manifest = create_legacy_license_allowlist(paths, [])
    client = app.test_client()
    page = client.get("/licence/activation")
    assert page.status_code == 200
    assert "Importer le fichier de transition" in page.data.decode("utf-8")
    response = client.post(
        "/licence/migration/importer",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "migration_file": (io.BytesIO(manifest), "transition.json"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Migration de confiance importée" in response.data.decode("utf-8")
    assert (paths.data_dir / "license" / "legacy_license_allowlist.json").is_file()


def test_legacy_license_migration_manifest_preserves_only_registered_tokens(lease_paths, tmp_path, monkeypatch):
    from yelen_notes.services import license_service
    from yelen_notes.services.license_legacy_migration import (
        create_legacy_license_allowlist,
        import_legacy_license_allowlist,
    )

    old_paths = build_runtime_paths(data_dir_override=tmp_path / "old-key-data")
    old_paths = replace(old_paths, config_dir=tmp_path / "old-key-config")
    regenerate_publisher_keypair(old_paths)
    old_token, legacy_payload = generate_signed_license(
        old_paths,
        license_type=LICENSE_MONOPOSTE,
        beneficiary_name="École existante",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        serial="YN-2026-MIGRATION-001",
    )[1:]
    old_public_n, _old_public_e, _old_key_id = license_service.load_publisher_public_key(old_paths)
    monkeypatch.setattr(license_service, "DEFAULT_PUBLISHER_N_HEX", format(old_public_n, "x"))

    # The replacement key rejects the old token until its exact digest is on a valid signed list.
    with pytest.raises(LicenseError, match="fichier de migration"):
        license_service.verify_license_token_signature(lease_paths, old_token)
    manifest = create_legacy_license_allowlist(lease_paths, [(legacy_payload["serial"], old_token)])
    assert import_legacy_license_allowlist(lease_paths, manifest) == 1
    verified_token, verified_payload = license_service.verify_license_token_signature(lease_paths, old_token)
    assert verified_token == old_token
    assert verified_payload["serial"] == legacy_payload["serial"]

    unlisted_token = generate_signed_license(
        old_paths,
        license_type=LICENSE_MONOPOSTE,
        beneficiary_name="Licence non inscrite",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        serial="YN-2026-MIGRATION-002",
    )[1]
    with pytest.raises(LicenseError, match="fichier de migration"):
        license_service.verify_license_token_signature(lease_paths, unlisted_token)


def test_compromised_deployment_key_is_blocked_for_new_license_and_lease_signatures(lease_paths, monkeypatch):
    from yelen_notes.services import license_service

    safe_private = _load_valid_deployment_private_key(lease_paths)
    assert safe_private is not None
    # Changing the JSON key_id must not evade the block; identify the exposed modulus too.
    compromised_private = (
        int(license_service.DEFAULT_PUBLISHER_N_HEX, 16),
        safe_private[1],
        safe_private[2],
        "RENAMED-KEY-ID",
    )
    monkeypatch.setattr(license_service, "_load_valid_deployment_private_key", lambda _paths: compromised_private)

    with pytest.raises(LicenseError, match="compromise"):
        generate_signed_license(
            lease_paths,
            license_type=LICENSE_MONOPOSTE,
            beneficiary_name="École test",
            machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        )
    with pytest.raises(LicenseError, match="compromise"):
        load_deployment_private_key_for_signing(lease_paths)
    with pytest.raises(ValueError, match="clé bloquée"):
        leases._sign_lease(lease_paths, {"schema": leases.LEASE_SCHEMA})


def test_signed_lease_protocol_import_replay_and_offline_cache(app, lease_paths):
    token, lic_payload = _issue_registered_license(app, lease_paths)
    with app.app_context():
        request_file = leases.create_lease_request(lease_paths, token)
        request_doc = json.loads(request_file)
        response_file = leases.export_lease_response(lease_paths, request_file)

        payload = leases.import_lease_response(lease_paths, response_file, request_file)
        assert payload["status"] == "VALID"
        assert payload["serial"] == lic_payload["serial"]
        assert payload["machine_fingerprint"] == lic_payload["machine_fingerprint"]
        assert payload["rights"] == {"use": True, "updates": False}
        assert leases._read_cached_lease(lease_paths, lic_payload["serial"], lic_payload["machine_fingerprint"])

        # A valid response consumes its local challenge; importing it twice is rejected.
        with pytest.raises(ValueError, match="Aucune demande"):
            leases.import_lease_response(lease_paths, response_file, request_file)

        # A fresh challenge does not accept a response issued for the previous challenge.
        fresh_request = leases.create_lease_request(lease_paths, token)
        with pytest.raises(ValueError, match="défi|challenge|demande"):
            leases.import_lease_response(lease_paths, response_file, fresh_request)
        assert json.loads(fresh_request)["nonce"] != request_doc["nonce"]


def test_client_rejects_a_signed_lease_with_an_older_sequence(app, lease_paths, monkeypatch):
    token, lic_payload = _issue_registered_license(app, lease_paths)
    leases._cache_path(lease_paths).unlink(missing_ok=True)
    with app.app_context():
        first = leases.issue_license_lease(lease_paths, token, "sequence-current")
        first_payload = first["payload"]
        leases._write_cached_lease(lease_paths, first)

        actual_now = leases._utc_now()
        monkeypatch.setattr(leases, "_utc_now", lambda: actual_now - timedelta(minutes=1))
        older = leases.issue_license_lease(lease_paths, token, "sequence-older")
        assert older["payload"]["sequence"] < first_payload["sequence"]
        with pytest.raises(ValueError, match="plus ancien"):
            leases._reject_sequence_rollback(lease_paths, older["payload"])


def test_cached_lease_supports_offline_use_until_expiry(app, lease_paths, monkeypatch):
    token, lic_payload = _issue_registered_license(app, lease_paths)
    with app.app_context():
        request_file = leases.create_lease_request(lease_paths, token)
        response = leases.export_lease_response(lease_paths, request_file)
        leases.import_lease_response(lease_paths, response)
        offline_status, _offline_reason, offline_network = leases.evaluate_authority_lease(
            lease_paths, "", token, lic_payload
        )
        assert (offline_status, offline_network) == ("VALID", False)

        class OfflineAuthority:
            def open(self, *args, **kwargs):
                raise OSError("network unavailable")

        monkeypatch.setattr(leases, "build_opener", lambda *_args, **_kwargs: OfflineAuthority())
        status, _reason, from_network = leases.evaluate_authority_lease(
            lease_paths,
            "https://licenses.example",
            token,
            lic_payload,
        )
        assert (status, from_network) == ("VALID", False)

        real_now = leases._utc_now
        monkeypatch.setattr(leases, "_utc_now", lambda: real_now() + timedelta(days=31))
        expired_status, _reason, expired_from_network = leases.evaluate_authority_lease(
            lease_paths,
            "https://licenses.example",
            token,
            lic_payload,
        )
        assert expired_status == "AUTHORITY_UNAVAILABLE"
        assert not expired_from_network


def test_lease_signature_binding_nonce_and_expiration(app, lease_paths):
    token, lic_payload = _issue_registered_license(app, lease_paths)
    with app.app_context():
        req_doc = json.loads(leases.create_lease_request(lease_paths, token))
        envelope = leases.issue_license_lease(lease_paths, token, req_doc["nonce"])
        payload = leases.verify_license_lease(
            lease_paths,
            envelope,
            serial=lic_payload["serial"],
            fingerprint=lic_payload["machine_fingerprint"],
            nonce=req_doc["nonce"],
        )
        assert payload["status"] == "VALID"

        for expected, machine in (("different challenge", req_doc["nonce"]), (None, "YNM-FFFF-FFFF-FFFF-FFFF-FFFF")):
            with pytest.raises(ValueError):
                leases.verify_license_lease(
                    lease_paths,
                    envelope,
                    serial=lic_payload["serial"],
                    fingerprint=machine,
                    nonce=expected,
                )

        tampered = json.loads(json.dumps(envelope))
        tampered["payload"]["status"] = "REVOKED"
        with pytest.raises(ValueError, match="Signature"):
            leases.verify_license_lease(
                lease_paths,
                tampered,
                serial=lic_payload["serial"],
                fingerprint=lic_payload["machine_fingerprint"],
            )

        past = datetime.now(timezone.utc) + timedelta(days=31)
        with pytest.raises(ValueError, match="expiré"):
            leases.verify_license_lease(
                lease_paths,
                envelope,
                serial=lic_payload["serial"],
                fingerprint=lic_payload["machine_fingerprint"],
                now=past,
            )


def test_expired_license_preserves_authenticated_backup_recovery_access(tmp_path):
    from datetime import date, timedelta
    from tests.conftest import extract_csrf_token
    from yelen_notes.models import ROLE_SUPER_ADMIN, User
    from yelen_notes.security import ensure_user_role_synced
    from yelen_notes import create_app
    from yelen_notes.paths import build_runtime_paths
    from yelen_notes.services.license_service import get_client_license_paths

    paths = replace(
        build_runtime_paths(data_dir_override=tmp_path / "recovery-data"),
        config_dir=tmp_path / "recovery-config",
    )
    fingerprint = "YNM-AAAA-BBBB-CCCC-DDDD-1111"
    recovery_app = create_app(
        runtime_paths=paths,
        server_mode="monoposte",
        config_overrides={
            "FORCE_CLIENT_EDITION": True,
            "TEST_MACHINE_FINGERPRINT_OVERRIDE": fingerprint,
        },
        auto_init_db=True,
    )
    regenerate_publisher_keypair(paths)
    _serial, token, _payload = generate_signed_license(
        paths,
        license_type=LICENSE_MONOPOSTE,
        beneficiary_name="École arrivée à échéance",
        machine_fingerprint=fingerprint,
        expires_at=date.today() - timedelta(days=1),
    )
    installed_license = get_client_license_paths(paths)[0]
    installed_license.parent.mkdir(parents=True, exist_ok=True)
    installed_license.write_text(token, encoding="utf-8")
    with recovery_app.app_context():
        admin = User(username="recovery_admin", full_name="Administrateur de récupération", role=ROLE_SUPER_ADMIN, is_active=True)
        admin.set_password("RecoveryPass2026!")
        db.session.add(admin)
        db.session.flush()
        ensure_user_role_synced(admin)
        db.session.commit()

    from yelen_notes.services.license_service import evaluate_runtime_license
    with recovery_app.app_context():
        recovery_eval = evaluate_runtime_license(
            paths,
            server_mode="monoposte",
            remote_addr="127.0.0.1",
            force_client=True,
            fingerprint_override=fingerprint,
        )
        assert recovery_eval.status_code == "EXPIRED", recovery_eval.status_code
    client = recovery_app.test_client()
    login_page = client.get("/connexion")
    assert login_page.status_code == 200, login_page.headers.get("Location")
    logged_in = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(login_page.data),
            "username": "recovery_admin",
            "password": "RecoveryPass2026!",
        },
        follow_redirects=True,
    )
    assert logged_in.status_code == 200
    assert client.get("/administration/sauvegardes").status_code == 200
    with recovery_app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_authority_endpoint_is_explicitly_disabled_and_requires_deployment_edition(app):
    client = app.test_client()
    response = client.post(
        "/licence/api/lease",
        json={"license_token": "not-a-license", "nonce": "challenge"},
    )
    assert response.status_code == 404

    app.config["LICENSE_AUTHORITY_ENABLED"] = True
    app.config["FORCE_CLIENT_EDITION"] = True
    # A school/client build must not accidentally become an issuer even if the route is reached.
    response = client.post(
        "/licence/api/lease",
        json={"license_token": "not-a-license", "nonce": "challenge"},
    )
    assert response.status_code == 404


def test_enabled_deployment_authority_endpoint_issues_signed_challenge(app, tmp_path):
    paths = replace(app.config["RUNTIME_PATHS"], config_dir=tmp_path / "authority-config")
    app.config["RUNTIME_PATHS"] = paths
    regenerate_publisher_keypair(paths)
    token, lic_payload = _issue_registered_license(app, paths)
    app.config["LICENSE_AUTHORITY_ENABLED"] = True
    app.config["LICENSE_AUTHORITY_RATE_LIMIT"] = 1
    app.config["LICENSE_AUTHORITY_RATE_WINDOW_SECONDS"] = 900
    reset_authority_rate_limit_state()
    nonce = "api-challenge-01"
    client = app.test_client()

    response = client.post(
        "/licence/api/lease",
        json={"license_token": token, "nonce": nonce},
    )
    assert response.status_code == 200
    payload = leases.verify_license_lease(
        paths,
        response.get_json(),
        serial=lic_payload["serial"],
        fingerprint=lic_payload["machine_fingerprint"],
        nonce=nonce,
    )
    assert payload["status"] == "VALID"

    limited = client.post(
        "/licence/api/lease",
        json={"license_token": token, "nonce": "api-challenge-02"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_runtime_authority_mode_is_opt_in_and_rejects_bad_configuration(app, tmp_path):
    from yelen_notes.services.license_service import (
        evaluate_runtime_license,
        install_license_on_machine,
    )

    # Install a valid license, but retain the historical local behavior unless opted in.
    paths = replace(app.config["RUNTIME_PATHS"], config_dir=tmp_path / "client-config")
    app.config["RUNTIME_PATHS"] = paths
    regenerate_publisher_keypair(paths)
    fingerprint = "YNM-AAAA-BBBB-CCCC-DDDD-1111"
    _serial, token, _payload = generate_signed_license(
        paths,
        license_type=LICENSE_MONOPOSTE,
        beneficiary_name="Installation existante",
        machine_fingerprint=fingerprint,
    )
    install_license_on_machine(paths, token, fingerprint_override=fingerprint)
    with app.app_context():
        legacy = evaluate_runtime_license(
            paths,
            server_mode="monoposte",
            remote_addr="127.0.0.1",
            force_client=True,
            fingerprint_override=fingerprint,
        )
        assert legacy.allowed
        assert legacy.status_code == "VALID"

        opt_in = evaluate_runtime_license(
            paths,
            server_mode="monoposte",
            remote_addr="127.0.0.1",
            force_client=True,
            fingerprint_override=fingerprint,
            authority_url="http://example.invalid",
        )
        assert not opt_in.allowed
        assert opt_in.status_code == "AUTHORITY_CONFIG_INVALID"


def test_update_entitlement_is_distinct_and_legacy_tokens_still_verify(app, lease_paths):
    from yelen_notes.blueprints.admin_updates import update_entitlement_required
    from yelen_notes.services.license_service import verify_license_token_signature
    from flask import g

    token, payload = _issue_registered_license(app, lease_paths, updates_entitled=True)
    assert payload["rights"] == {"use": True, "updates": True}
    with app.app_context():
        envelope = leases.issue_license_lease(lease_paths, token, "rights-challenge")
        lease_payload = leases.verify_license_lease(
            lease_paths,
            envelope,
            serial=payload["serial"],
            fingerprint=payload["machine_fingerprint"],
            nonce="rights-challenge",
        )
        assert lease_payload["rights"] == {"use": True, "updates": True}

        app.config["LICENSE_AUTHORITY_URL"] = "https://licenses.example"
        protected = update_entitlement_required(lambda: "allowed")
        g.runtime_license_evaluation = SimpleNamespace(license_payload=payload)
        assert protected() == "allowed"
        g.runtime_license_evaluation = SimpleNamespace(license_payload={"serial": payload["serial"]})
        with pytest.raises(Forbidden):
            protected()

    # Old signed licenses did not carry a rights object; they remain cryptographically valid.
    private = _load_valid_deployment_private_key(lease_paths)
    assert private is not None
    n, _e, d, _key_id = private
    legacy_payload = {key: value for key, value in payload.items() if key != "rights"}
    canonical = json.dumps(legacy_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    legacy_token = f"YNL1.{_b64url_encode(canonical)}.{_b64url_encode(_rsa_sign_sha256(canonical, n, d))}"
    _verified_token, verified_payload = verify_license_token_signature(lease_paths, legacy_token)
    assert "rights" not in verified_payload


def test_lease_expiration_and_revocation_are_reflected_in_signed_response(app, lease_paths):
    from datetime import date, timedelta

    token, lic_payload = _issue_registered_license(app, lease_paths, expires_at=date.today() - timedelta(days=1))
    with app.app_context():
        envelope = leases.issue_license_lease(lease_paths, token, "test-nonce")
        payload = leases.verify_license_lease(
            lease_paths,
            envelope,
            serial=lic_payload["serial"],
            fingerprint=lic_payload["machine_fingerprint"],
            nonce="test-nonce",
        )
        assert payload["status"] == "EXPIRED"
        assert payload["rights"] == {"use": False, "updates": False}

        record = IssuedLicense.query.filter_by(license_serial=lic_payload["serial"]).first()
        record.expires_at = None
        record.is_revoked = True
        db.session.commit()
        revoked = leases.issue_license_lease(lease_paths, token, "another-nonce")
        revoked_payload = leases.verify_license_lease(
            lease_paths,
            revoked,
            serial=lic_payload["serial"],
            fingerprint=lic_payload["machine_fingerprint"],
            nonce="another-nonce",
        )
        assert revoked_payload["status"] == "REVOKED"
