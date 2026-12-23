from datetime import datetime
from types import SimpleNamespace

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import BackupRecord


def _login(client, username: str, password: str):
    response = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(response.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )


def test_recovery_assistant_is_read_only_and_shows_health_checks(app, configured_school, monkeypatch, tmp_path):
    backup_file = tmp_path / "recent-backup.zip"
    backup_file.write_bytes(b"test archive placeholder")
    with app.app_context():
        record = BackupRecord(
            created_at=datetime(2026, 12, 1, 10, 0),
            filename=backup_file.name,
            file_path=str(backup_file),
            size_bytes=backup_file.stat().st_size,
            sha256_hash="0" * 64,
            trigger_type="MANUAL",
            integrity_verified=False,
            app_version="1.8.41",
            schema_version="test",
            created_by_username="admin",
        )
        db.session.add(record)
        db.session.commit()
        record_id = record.id

    monkeypatch.setattr(
        "yelen_notes.blueprints.dashboard.verify_backup_archive",
        lambda _path: SimpleNamespace(is_valid=True),
    )
    client = app.test_client()
    assert _login(client, "admin", "AdminPass2026!").status_code == 200

    response = client.get("/reprise")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Assistant de reprise après incident" in html
    assert "Contrôle réussi" in html
    assert "Archive vérifiée" in html
    assert "Aucune action de récupération n’est lancée automatiquement" in html
    assert str(backup_file) not in html
    with app.app_context():
        assert db.session.get(BackupRecord, record_id).integrity_verified is False


def test_recovery_assistant_requires_operational_permission(app, configured_school):
    client = app.test_client()
    assert _login(client, "titulaire_cm2", "Titulaire2026!").status_code == 200

    response = client.get("/reprise")

    assert response.status_code == 403
