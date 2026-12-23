"""Startup checks: avoid a full pre-migration backup when the database is already current."""

from __future__ import annotations

import yelen_notes


def test_current_schema_skips_startup_backup(app, monkeypatch):
    backups = []
    monkeypatch.setattr(yelen_notes, "create_safe_backup", lambda *args, **kwargs: backups.append(kwargs))

    yelen_notes.initialize_database(app)

    assert backups == []


def test_pending_migration_still_backs_up_before_upgrade(app, monkeypatch):
    calls = []
    monkeypatch.setattr(yelen_notes, "_database_migration_is_pending", lambda _directory: True)
    monkeypatch.setattr(
        yelen_notes,
        "create_safe_backup",
        lambda *args, **kwargs: calls.append("backup"),
    )
    monkeypatch.setattr(yelen_notes, "alembic_upgrade", lambda **kwargs: calls.append("upgrade"))

    yelen_notes.initialize_database(app)

    assert calls[:2] == ["backup", "upgrade"]
