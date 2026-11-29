import pytest

from run import _archive_audit_logs, _verify_audit_archive, main, parse_args
from yelen_notes.models import AuditLog
from yelen_notes.services.audit_integrity import AuditIntegrityError


def test_packaged_audit_archive_arguments_are_exclusive():
    archive_args = parse_args(["--archive-audit", "E:/Audit"])
    assert archive_args.archive_audit == "E:/Audit"
    assert archive_args.verify_audit is None

    verify_args = parse_args(["--verify-audit", "E:/Audit/export.jsonl"])
    assert verify_args.verify_audit == "E:/Audit/export.jsonl"
    assert verify_args.archive_audit is None

    with pytest.raises(SystemExit):
        parse_args(["--archive-audit", "E:/Audit", "--verify-audit", "E:/Audit/export.jsonl"])


def test_packaged_audit_archive_can_be_created_and_verified(app, tmp_path):
    archive_dir = tmp_path / "external-audit"
    archive_dir.mkdir()

    archive_path = _archive_audit_logs(app, archive_dir)
    with app.app_context():
        assert _verify_audit_archive(app, archive_path) == AuditLog.query.count()

    tampered = bytearray(archive_path.read_bytes())
    tampered[50] ^= 1
    archive_path.write_bytes(tampered)
    with pytest.raises(AuditIntegrityError):
        _verify_audit_archive(app, archive_path)


def test_packaged_audit_archive_refuses_active_data_directory(app):
    active_data_dir = app.config["RUNTIME_PATHS"].data_dir

    with pytest.raises(ValueError, match="hors des données actives"):
        _archive_audit_logs(app, active_data_dir)


def test_archive_command_refuses_to_initialize_a_missing_database(tmp_path, capsys):
    archive_dir = tmp_path / "external-audit"
    archive_dir.mkdir()
    missing_data_dir = tmp_path / "uninitialized-data"

    result = main(
        ["--archive-audit", str(archive_dir), "--data-dir", str(missing_data_dir)]
    )

    assert result == 1
    assert "base de données introuvable" in capsys.readouterr().err
    assert not (missing_data_dir / "database" / "ecole.db").exists()
