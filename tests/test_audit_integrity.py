import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from yelen_notes.services.audit_integrity import (
    AuditIntegrityError,
    build_audit_chain_export,
    verify_audit_chain_export,
    write_verified_audit_archive,
)


KEY = b"test-audit-integrity-key-with-at-least-32-bytes"


def _entry(entry_id, summary):
    return SimpleNamespace(
        id=entry_id,
        created_at=datetime(2026, 11, 25, 12, 30, entry_id),
        establishment_id=3,
        user_id=7,
        username_snapshot="agent",
        role_snapshot="Administrateur",
        module="rbac",
        action="ROLE_UPDATE",
        status="SUCCESS",
        target_type="role",
        target_id=str(entry_id),
        ip_address="192.0.2.1",
        summary=summary,
    )


def test_audit_export_is_ordered_and_verifies():
    export = build_audit_chain_export([_entry(2, "Deuxième"), _entry(1, "Premier")], KEY)

    assert verify_audit_chain_export(export, KEY) == 2
    records = [json.loads(line) for line in export.splitlines()]
    assert [line["record"]["id"] for line in records[1:-1]] == [1, 2]
    assert records[1]["previous_hmac"] == "0" * 64
    assert records[2]["previous_hmac"] == records[1]["hmac"]


def test_audit_export_detects_entry_tampering_and_wrong_key():
    export = build_audit_chain_export([_entry(1, "Résumé sûr")], KEY)
    lines = [json.loads(line) for line in export.splitlines()]
    lines[1]["record"]["summary"] = "Résumé modifié"
    altered = b"\n".join(json.dumps(line).encode() for line in lines)

    with pytest.raises(AuditIntegrityError):
        verify_audit_chain_export(altered, KEY)
    with pytest.raises(AuditIntegrityError):
        verify_audit_chain_export(export, b"another-independent-key-at-least-32-bytes")


def test_audit_export_detects_truncation_and_requires_strong_key():
    export = build_audit_chain_export([_entry(1, "Entrée")], KEY)

    with pytest.raises(AuditIntegrityError):
        verify_audit_chain_export(b"\n".join(export.splitlines()[:-1]), KEY)
    with pytest.raises(AuditIntegrityError):
        build_audit_chain_export([], b"too-short")


def test_empty_audit_export_has_authenticated_footer():
    export = build_audit_chain_export([], KEY)

    assert verify_audit_chain_export(export, KEY) == 0


def test_verified_archive_is_written_without_overwriting(tmp_path):
    destination = tmp_path / "audit.jsonl"
    export = build_audit_chain_export([_entry(1, "Archive sûre")], KEY)

    assert write_verified_audit_archive(export, KEY, destination) == destination
    assert verify_audit_chain_export(destination.read_bytes(), KEY) == 1
    with pytest.raises(AuditIntegrityError, match="existe déjà"):
        write_verified_audit_archive(export, KEY, destination)
    assert destination.read_bytes() == export


def test_archive_writer_rejects_invalid_payload_before_creating_file(tmp_path):
    destination = tmp_path / "invalid.jsonl"

    with pytest.raises(AuditIntegrityError):
        write_verified_audit_archive(b"truncated", KEY, destination)
    assert not destination.exists()
