"""Tests ciblés du résumé vocal local des bulletins."""

from datetime import date
import base64
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EvaluationPeriod, Subject, User
from yelen_notes.services import speech_service
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.student_service import create_and_enroll_student
from yelen_notes.services.speech_service import (
    MAX_BULLETIN_AUDIO_CHARS,
    SpeechSynthesisError,
    synthesize_french_bulletin_audio,
)


def _login_as_admin(client):
    login_page = client.get("/connexion")
    token = extract_csrf_token(login_page.data)
    return client.post(
        "/connexion",
        data={"csrf_token": token, "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )


def test_bulletin_audio_form_reviews_summary_and_returns_ephemeral_wav(
    app, client, configured_school, monkeypatch
):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        admin = db.session.get(User, configured_school["admin_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="KABORÉ",
            first_names="Aïcha",
            sex="F",
            birth_date=date(2015, 4, 5),
        )
        upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input="8",
            actor=admin,
        )
        enrollment_id = enrollment.id

    assert _login_as_admin(client).status_code == 200
    page = client.get(
        "/resultats/bulletins"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&scope=PERIODE&preview_id={enrollment_id}"
    )
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Résumé vocal du bulletin" in html
    assert "KABORÉ Aïcha" in html
    assert "relis et corrige" in html.lower()
    assert "bulletin-record-start" in html
    assert "bulletin-voice-file" in html
    assert "Générer le WAV français" in html
    voice_input = html.split('id="bulletin-voice-file"', 1)[1].split(">", 1)[0]
    assert "name=" not in voice_input
    assert "n’est pas envoyée au serveur" in html
    js_response = client.get("/static/js/bulletin_audio.js")
    assert js_response.status_code == 200
    assert b"new FormData(form)" in js_response.data

    annual_page = client.get(
        "/resultats/bulletins"
        f"?class_id={configured_school['cm2_id']}&scope=ANNUEL&preview_id={enrollment_id}"
    )
    assert annual_page.status_code == 200
    assert "Bulletin annuel de KABORÉ Aïcha" in annual_page.get_data(as_text=True)

    submitted = {}

    def fake_synthesis(text):
        submitted["text"] = text
        return b"RIFF\x00\x00\x00\x00WAVE" + (b"\x00" * 40)

    monkeypatch.setattr(
        "yelen_notes.blueprints.reports.synthesize_french_bulletin_audio",
        fake_synthesis,
    )
    token = extract_csrf_token(page.data)
    response = client.post(
        "/resultats/bulletins/audio",
        data={
            "csrf_token": token,
            "class_id": configured_school["cm2_id"],
            "period_id": configured_school["t1_id"],
            "scope": "PERIODE",
            "enrollment_id": enrollment_id,
            "summary": "Résumé modifié et relu par l'enseignante.",
        },
    )
    assert response.status_code == 200
    assert response.mimetype == "audio/wav"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "attachment" in response.headers["Content-Disposition"]
    assert submitted["text"] == "Résumé modifié et relu par l'enseignante."


def test_bulletin_audio_rejects_enrollment_outside_selected_class(client, configured_school):
    assert _login_as_admin(client).status_code == 200
    token = extract_csrf_token(client.get("/resultats/bulletins").data)
    response = client.post(
        "/resultats/bulletins/audio",
        data={
            "csrf_token": token,
            "class_id": configured_school["ce1_id"],
            "scope": "ANNUEL",
            "enrollment_id": 999999,
            "summary": "Résumé de test.",
        },
    )
    assert response.status_code == 404


def test_local_speech_rejects_empty_or_oversized_text():
    with pytest.raises(ValueError, match="ne peut pas être vide"):
        synthesize_french_bulletin_audio(" \n ")
    with pytest.raises(ValueError, match="limité à"):
        synthesize_french_bulletin_audio("x" * (MAX_BULLETIN_AUDIO_CHARS + 1))


def test_local_speech_reports_unsupported_non_windows_runtime(monkeypatch):
    monkeypatch.setattr(speech_service, "_is_windows_runtime", lambda: False)
    with pytest.raises(SpeechSynthesisError, match="build Windows"):
        synthesize_french_bulletin_audio("Texte de bulletin.")


def test_local_speech_uses_encoded_powershell_and_closes_wave_output(monkeypatch):
    audio = b"RIFF\x00\x00\x00\x00WAVE" + (b"\x00" * 40)
    calls = {}
    monkeypatch.setattr(speech_service, "_is_windows_runtime", lambda: True)
    monkeypatch.setattr(speech_service.shutil, "which", lambda _name: "powershell.exe")

    def fake_run(command, **kwargs):
        assert command[-2] == "-EncodedCommand"
        script = base64.b64decode(command[-1]).decode("utf-16le")
        assert "$synth.SetOutputToNull()" in script
        encoded_values = re.findall(r"FromBase64String\('([^']+)'\)", script)
        output_path = Path(base64.b64decode(encoded_values[1]).decode("utf-8"))
        output_path.write_bytes(audio)
        calls["script"] = script
        return SimpleNamespace(returncode=0, stdout="OVICLOUD_AUDIO_CREATED\n", stderr="")

    monkeypatch.setattr(speech_service.subprocess, "run", fake_run)
    assert synthesize_french_bulletin_audio("Résumé français.") == audio
    assert "OVICLOUD_AUDIO_CREATED" in calls["script"] or "SetOutputToNull" in calls["script"]


def test_local_speech_fails_clearly_if_powershell_claims_success_without_wav(monkeypatch):
    monkeypatch.setattr(speech_service, "_is_windows_runtime", lambda: True)
    monkeypatch.setattr(speech_service.shutil, "which", lambda _name: "powershell.exe")
    monkeypatch.setattr(
        speech_service.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    with pytest.raises(SpeechSynthesisError, match="sans confirmer la création du WAV"):
        synthesize_french_bulletin_audio("Résumé français.")
