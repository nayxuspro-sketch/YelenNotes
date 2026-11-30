from datetime import date, timedelta

import yelen_notes
from tests.conftest import extract_csrf_token
from yelen_notes.models import IssuedLicense
from yelen_notes.services.license_service import LicenseEvaluation


def _evaluation(expires_at):
    payload = {"license_type": "MONOPOSTE", "expires_at": expires_at.isoformat()} if expires_at else {
        "license_type": "MONOPOSTE"
    }
    return LicenseEvaluation(
        is_deployment_edition=False,
        allowed=True,
        status_code="VALID",
        status_label="Licence Monoposte",
        reason="Licence active pour le poste.",
        current_machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        hostname="poste-test",
        os_label="Windows",
        license_payload=payload,
    )


def _login(client, username="admin", password="AdminPass2026!"):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )


def test_license_evaluation_calculates_days_and_warning_window():
    due_15 = _evaluation(date.today() + timedelta(days=15))
    due_16 = _evaluation(date.today() + timedelta(days=16))
    perpetual = _evaluation(None)

    assert due_15.days_remaining == 15
    assert due_15.expiry_warning_due is True
    assert due_16.days_remaining == 16
    assert due_16.expiry_warning_due is False
    assert perpetual.days_remaining is None
    assert perpetual.expiry_warning_due is False


def test_license_countdown_is_visible_globally_and_warning_starts_at_15_days(
    app, configured_school, monkeypatch
):
    monkeypatch.setattr(yelen_notes, "evaluate_runtime_license", lambda *_args, **_kwargs: _evaluation(date.today() + timedelta(days=15)))
    client = app.test_client()
    assert _login(client).status_code == 200
    page = client.get("/")
    html = page.get_data(as_text=True)
    assert "15 jours restants" in html
    assert "expire dans 15 jours" in html
    assert "Échéance :" in html

    monkeypatch.setattr(yelen_notes, "evaluate_runtime_license", lambda *_args, **_kwargs: _evaluation(date.today() + timedelta(days=16)))
    page = client.get("/")
    html = page.get_data(as_text=True)
    assert "16 jours restants" in html
    assert "Attention : votre licence expire" not in html


def test_license_activation_screen_shows_expired_days_and_perpetual_license(app, monkeypatch):
    expired = _evaluation(date.today() - timedelta(days=3))
    expired = LicenseEvaluation(
        **{**expired.__dict__, "allowed": False, "status_code": "EXPIRED", "status_label": "Licence expirée"}
    )
    monkeypatch.setattr(
        "yelen_notes.blueprints.licensing.evaluate_runtime_license",
        lambda *_args, **_kwargs: expired,
    )
    page = app.test_client().get("/licence/activation")
    assert page.status_code == 200
    assert "Licence expirée depuis 3 jours" in page.get_data(as_text=True)

    monkeypatch.setattr(
        "yelen_notes.blueprints.licensing.evaluate_runtime_license",
        lambda *_args, **_kwargs: _evaluation(None),
    )
    page = app.test_client().get("/licence/activation")
    assert "Licence sans date d'expiration." in page.get_data(as_text=True)


def test_issued_license_days_remaining_for_admin_registry(app):
    record = IssuedLicense(
        license_serial="TEST-EXPIRY-15",
        license_type="MONOPOSTE",
        beneficiary_name="École test",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        expires_at=date.today() + timedelta(days=15),
        license_token="YNL1.test",
    )
    assert record.days_remaining == 15
    assert record.expiry_warning_due is True
    assert record.is_expired is False

    expired = IssuedLicense(
        license_serial="TEST-EXPIRY-PAST",
        license_type="MULTIPOSTE",
        beneficiary_name="École expirée",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-2222",
        expires_at=date.today() - timedelta(days=2),
        license_token="YNL1.test-expired",
    )
    assert expired.days_remaining == -2
    assert expired.is_expired is True
    assert expired.expiry_warning_due is False

    perpetual = IssuedLicense(
        license_serial="TEST-EXPIRY-PERPETUAL",
        license_type="MONOPOSTE",
        beneficiary_name="École perpétuelle",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-3333",
        expires_at=None,
        license_token="YNL1.test-perpetual",
    )
    assert perpetual.days_remaining is None
    assert perpetual.is_expired is False
