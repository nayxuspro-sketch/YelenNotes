"""Tests de l'intégration SMSGate locale, sans téléphone ni requête réseau réelle."""

import base64
import json
from urllib.error import URLError

import pytest

from yelen_notes.services.smsgate_local_service import (
    SmsGateEndpoint,
    SmsGateError,
    SmsGateOutcomeUnknown,
    SmsGateSendResult,
    check_smsgate_health,
    decrypt_smsgate_password,
    encrypt_smsgate_password,
    normalize_smsgate_base_url,
    send_smsgate_sms,
)


class _Response:
    status = 200

    def __init__(self, body=b""):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.body[:size]


class _FakeOpener:
    def __init__(self, handler):
        self.handler = handler

    def open(self, request, timeout):
        return self.handler(request, timeout)


def test_gateway_url_accepts_only_private_ipv4_hosts():
    assert normalize_smsgate_base_url("http://192.168.42.129:8080/") == "http://192.168.42.129:8080"
    assert normalize_smsgate_base_url("http://10.0.0.2") == "http://10.0.0.2:8080"
    assert normalize_smsgate_base_url("http://169.254.44.2:9999") == "http://169.254.44.2:9999"
    for invalid in (
        "https://192.168.1.5:8080",
        "http://example.com:8080",
        "http://8.8.8.8:8080",
        "http://192.168.1.5:8080/path",
        "http://user:pass@192.168.1.5:8080",
    ):
        with pytest.raises(SmsGateError):
            normalize_smsgate_base_url(invalid)


def test_smsgate_password_is_authenticated_encrypted_and_round_trips():
    secret = "a" * 64
    ciphertext = encrypt_smsgate_password("very private password", secret)
    assert ciphertext.startswith("v1:")
    assert "very private password" not in ciphertext
    assert decrypt_smsgate_password(ciphertext, secret) == "very private password"
    with pytest.raises(SmsGateError, match="illisibles"):
        decrypt_smsgate_password(ciphertext, "b" * 64)


def test_smsgate_health_check_and_send_use_local_api_and_basic_auth(monkeypatch):
    seen = []

    def fake_open(request, timeout):
        seen.append((request, timeout))
        if request.full_url.endswith("/health"):
            return _Response(b'{"ok":true}')
        assert request.full_url == "http://192.168.42.129:8080/message"
        assert request.get_method() == "POST"
        assert request.get_header("Authorization") == "Basic " + base64.b64encode(b"school:pw").decode()
        payload = json.loads(request.data.decode("utf-8"))
        assert payload == {
            "textMessage": {"text": "Ecole : absence de Awa le 25/11. Contactez le secretariat."},
            "phoneNumbers": ["+22670123456"],
        }
        return _Response(b'{"id":"gateway-123"}')

    monkeypatch.setattr(
        "yelen_notes.services.smsgate_local_service.build_opener",
        lambda *_handlers: _FakeOpener(fake_open),
    )
    endpoint = SmsGateEndpoint("http://192.168.42.129:8080", "school", "pw")
    check_smsgate_health(endpoint)
    result = send_smsgate_sms(
        endpoint,
        phone_number="+22670123456",
        message="Ecole : absence de Awa le 25/11. Contactez le secretariat.",
    )
    assert result == SmsGateSendResult(http_status=200, message_id="gateway-123")
    assert len(seen) == 2


def test_transport_failure_is_marked_ambiguous_and_not_retried(monkeypatch):
    monkeypatch.setattr(
        "yelen_notes.services.smsgate_local_service.build_opener",
        lambda *_handlers: _FakeOpener(lambda *_args, **_kwargs: (_ for _ in ()).throw(URLError("timeout"))),
    )
    with pytest.raises(SmsGateOutcomeUnknown, match="peut-être reçu"):
        send_smsgate_sms(
            SmsGateEndpoint("http://192.168.1.20:8080", "u", "p"),
            phone_number="+22670123456",
            message="Test local",
        )
