from pathlib import Path

from yelen_notes.services.server_health_service import (
    get_autostart_diagnostics,
    record_autostart_event,
)


def _windows_profile(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    appdata = tmp_path / "Roaming"
    local_app_data = tmp_path / "Local"
    startup = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    logs = local_app_data / "YelenNotes" / "logs"
    startup.mkdir(parents=True)
    logs.mkdir(parents=True)
    return {"APPDATA": str(appdata), "LOCALAPPDATA": str(local_app_data)}, startup, logs


def test_autostart_readiness_diagnostics_report_measured_startup(tmp_path):
    env, startup, logs = _windows_profile(tmp_path)
    (startup / "OviCloud Notes.lnk").write_text("shortcut", encoding="utf-8")
    log_path = logs / "autostart.log"
    assert record_autostart_event(
        "Serveur prêt après 13.7 s depuis l'ouverture de session (mode=monoposte, port=5000).",
        local_app_data=env["LOCALAPPDATA"],
    )

    status = get_autostart_diagnostics(environ=env, platform="nt")

    assert status["state"] == "ready"
    assert status["shortcut_present"] is True
    assert status["startup_seconds"] == 13.7
    assert "13.7 s" in status["detail"]
    assert log_path.is_file()


def test_autostart_diagnostics_distinguish_missing_shortcut_and_launch_error(tmp_path):
    env, _startup, logs = _windows_profile(tmp_path)
    status = get_autostart_diagnostics(environ=env, platform="nt")
    assert status["state"] == "missing"
    assert status["level"] == "warning"

    (logs / "autostart.log").write_text(
        "2026-12-01T10:00:00Z | ERREUR : serveur non joignable après 120 s.\n",
        encoding="utf-8",
    )
    failed = get_autostart_diagnostics(environ=env, platform="nt")
    assert failed["state"] == "error"
    assert failed["level"] == "danger"
    assert "serveur non joignable" not in failed["detail"].casefold()


def test_autostart_diagnostics_read_legacy_vbscript_utf16_log(tmp_path):
    env, startup, logs = _windows_profile(tmp_path)
    (startup / "OviCloud Notes.lnk").write_text("shortcut", encoding="utf-8")
    (logs / "autostart.log").write_bytes(
        "2026-12-01 10:00:00 | Commande envoyee via Executable; autodemarrage.\r\n".encode("utf-16le")
    )

    status = get_autostart_diagnostics(environ=env, platform="nt")

    assert status["state"] == "dispatched"


def test_autostart_diagnostics_are_not_applicable_off_windows():
    status = get_autostart_diagnostics(environ={}, platform="posix")
    assert status["state"] == "not_applicable"
    assert status["level"] == "secondary"
