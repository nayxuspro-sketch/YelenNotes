from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from dataclasses import replace
import shutil

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths
from yelen_notes.services.license_clock_guard import license_clock_is_trusted
from yelen_notes.services.license_service import (
    PUBLISHER_PUB_FILENAME,
    evaluate_runtime_license,
    generate_signed_license,
    install_license_on_machine,
    regenerate_publisher_keypair,
)


def test_first_clock_check_sets_baseline_and_tolerates_small_adjustment(tmp_path):
    paths = build_runtime_paths(data_dir_override=tmp_path / "client-data")
    first_seen = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)

    assert license_clock_is_trusted(
        paths,
        serial="YN-2026-TEST0001",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        issued_at="2026-11-30T12:00:00Z",
        now=first_seen,
    )
    assert license_clock_is_trusted(
        paths,
        serial="YN-2026-TEST0001",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        issued_at="2026-11-30T12:00:00Z",
        now=first_seen - timedelta(hours=12),
    )


def test_large_clock_rollback_is_denied_until_clock_is_corrected(tmp_path):
    paths = build_runtime_paths(data_dir_override=tmp_path / "client-data")
    last_seen = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    common = {
        "paths": paths,
        "serial": "YN-2026-TEST0002",
        "machine_fingerprint": "YNM-AAAA-BBBB-CCCC-DDDD-1111",
        "issued_at": "2026-11-30T12:00:00Z",
    }

    assert license_clock_is_trusted(**common, now=last_seen)
    assert not license_clock_is_trusted(**common, now=last_seen - timedelta(days=3))
    assert license_clock_is_trusted(**common, now=last_seen - timedelta(hours=12))
    assert license_clock_is_trusted(**common, now=last_seen + timedelta(days=1))


def test_new_signed_license_serial_establishes_new_clock_baseline(tmp_path):
    paths = build_runtime_paths(data_dir_override=tmp_path / "client-data")
    old_seen = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    assert license_clock_is_trusted(
        paths,
        serial="YN-2026-OLD00001",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        issued_at="2026-11-30T12:00:00Z",
        now=old_seen,
    )
    assert license_clock_is_trusted(
        paths,
        serial="YN-2026-NEW00001",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        issued_at="2026-12-08T11:00:00Z",
        now=datetime(2026, 12, 8, 12, tzinfo=timezone.utc),
    )


def test_backdating_before_signed_issue_time_is_denied_on_first_run(tmp_path):
    paths = build_runtime_paths(data_dir_override=tmp_path / "client-data")
    assert not license_clock_is_trusted(
        paths,
        serial="YN-2026-TEST0003",
        machine_fingerprint="YNM-AAAA-BBBB-CCCC-DDDD-1111",
        issued_at="2026-12-10T12:00:00Z",
        now=datetime(2026, 12, 8, 11, tzinfo=timezone.utc),
    )


def test_runtime_license_reports_clock_rollback_for_expiring_license(tmp_path):
    fingerprint = "YNM-ABCD-EF23-4567-89AB-CDEF"
    master_paths = build_runtime_paths(data_dir_override=tmp_path / "master-data")
    master_paths = replace(master_paths, config_dir=tmp_path / "master-config")
    regenerate_publisher_keypair(master_paths)
    client_config = tmp_path / "client" / "config"
    client_config.mkdir(parents=True)
    shutil.copy2(master_paths.config_dir / PUBLISHER_PUB_FILENAME, client_config / PUBLISHER_PUB_FILENAME)
    client_paths = build_runtime_paths(data_dir_override=tmp_path / "client" / "data")
    client_paths = client_paths.__class__(**{**client_paths.__dict__, "config_dir": client_config})

    serial, token, payload = generate_signed_license(
        master_paths,
        license_type="MULTIPOSTE",
        beneficiary_name="École de test",
        machine_fingerprint=fingerprint,
        expires_at=date.today() + timedelta(days=60),
    )
    install_license_on_machine(client_paths, token, fingerprint_override=fingerprint)

    # Simule une horloge ayant déjà été observée trois jours plus tard dans l'état persistant.
    future_seen = datetime.now(timezone.utc) + timedelta(days=3)
    assert license_clock_is_trusted(
        client_paths,
        serial=serial,
        machine_fingerprint=fingerprint,
        issued_at=payload["issued_at"],
        now=future_seen,
    )

    evaluation = evaluate_runtime_license(
        client_paths,
        server_mode="multiposte",
        fingerprint_override=fingerprint,
    )
    assert evaluation.allowed is False
    assert evaluation.status_code == "CLOCK_ROLLBACK"

    app = create_app(
        runtime_paths=client_paths,
        server_mode="multiposte",
        config_overrides={"TEST_MACHINE_FINGERPRINT_OVERRIDE": fingerprint},
        auto_init_db=True,
    )
    try:
        client = app.test_client()
        blocked = client.get("/connexion")
        assert blocked.status_code == 302
        assert "/licence/activation" in blocked.headers["Location"]

        # Le chemin de renouvellement reste accessible et le fichier de licence n'est pas supprimé.
        activation = client.get("/licence/activation")
        assert activation.status_code == 200
        assert "horloge" in activation.get_data(as_text=True).lower()
        assert client_paths.data_dir.joinpath("license", "yelen_license.ylic").is_file()
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
