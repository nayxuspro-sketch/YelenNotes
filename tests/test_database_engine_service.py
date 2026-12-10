from __future__ import annotations

import pytest

from yelen_notes.services.database_engine_service import (
    DatabaseEngineError,
    check_postgresql,
    load_database_settings,
    postgres_url,
    save_postgresql_settings,
)


def test_database_engine_defaults_to_sqlite(tmp_path):
    assert load_database_settings(tmp_path, "a" * 64) == {"engine": "sqlite"}


def test_postgresql_credentials_are_encrypted_at_rest(tmp_path):
    secret = "persistent-installation-secret" * 2
    values = {
        "host": "localhost",
        "port": 5432,
        "database": "school",
        "username": "yn_admin",
        "password": "DoNotStoreInPlainText-2026!",
    }
    save_postgresql_settings(tmp_path, secret, values)

    raw = (tmp_path / "database-engine.json").read_text(encoding="utf-8")
    assert values["password"] not in raw
    assert load_database_settings(tmp_path, secret) == {"engine": "postgresql", **values}
    with pytest.raises(DatabaseEngineError):
        load_database_settings(tmp_path, "a-different-installation-secret")


def test_postgresql_uri_redacts_password():
    url = postgres_url({
        "host": "localhost", "port": 5432, "database": "school",
        "username": "yn_admin", "password": "secret-example",
    })
    assert "secret-example" not in str(url)
    assert url.password == "secret-example"
    remote = postgres_url({
        "host": "db.example.invalid", "port": 5432, "database": "school",
        "username": "yn_admin", "password": "secret-example",
    })
    assert remote.query["sslmode"] == "require"


def test_postgresql_connection_failure_does_not_disclose_password():
    values = {
        "host": "127.0.0.1", "port": 1, "database": "school",
        "username": "yn_admin", "password": "secret-example",
    }
    with pytest.raises(DatabaseEngineError) as error:
        check_postgresql(values)
    assert "secret-example" not in str(error.value)
