import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.sign_update_bundle import PASSPHRASE_ENV, _read_passphrase, _validate_signing_key
from yelen_notes.services.update_signature import (
    load_public_key,
    public_key_id,
    public_key_pem,
)


def test_provisioned_public_key_matches_super_admin_reported_key_id():
    repo_root = Path(__file__).resolve().parents[1]
    public_key_path = repo_root / "config" / "ovicloud_update_pub.pem"

    assert public_key_path.is_file()
    public_key = load_public_key(public_key_path.read_bytes())
    assert public_key_id(public_key) == (
        "OVC-UPD-1350CD8C7FC9F1BC1EE1EFAF0DF6FC0C5BCECDBA4DC74EB8A30129EC324A2445"
    )


@pytest.mark.skipif(os.name == "nt", reason="Ce test vérifie le refus sur un système non-Windows.")
def test_windows_key_provisioner_refuses_non_windows_without_creating_files(tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    private_key = tmp_path / "offline" / "update-private.pem"
    public_key = tmp_path / "install" / "config" / "ovicloud_update_pub.pem"

    result = subprocess.run(
        [
            sys.executable,
            str(repo_root / "tools" / "provision_update_key_windows.py"),
            "--private-out",
            str(private_key),
            "--public-out",
            str(public_key),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "prévu pour Windows" in result.stderr
    assert not private_key.exists()
    assert not public_key.exists()


def test_signing_tool_refuses_to_overwrite_existing_bundle(tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    source_zip = tmp_path / "source.zip"
    private_key = tmp_path / "private.pem"
    output_bundle = tmp_path / "release-signed.zip"
    source_zip.write_bytes(b"placeholder")
    private_key.write_bytes(b"placeholder")
    output_bundle.write_bytes(b"keep this existing release")

    result = subprocess.run(
        [
            sys.executable,
            str(repo_root / "tools" / "sign_update_bundle.py"),
            str(source_zip),
            str(output_bundle),
            "--private-key",
            str(private_key),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "existe déjà" in result.stderr
    assert output_bundle.read_bytes() == b"keep this existing release"


def test_update_signer_reads_passphrase_from_environment_once(monkeypatch):
    monkeypatch.setenv(PASSPHRASE_ENV, "correct horse battery staple")
    assert _read_passphrase() == b"correct horse battery staple"
    assert PASSPHRASE_ENV not in os.environ


def test_update_signer_rejects_key_not_trusted_by_clients(tmp_path):
    private_key = Ed25519PrivateKey.generate()
    trusted_file = tmp_path / "trusted-public.pem"
    trusted_file.write_bytes(public_key_pem(Ed25519PrivateKey.generate().public_key()))

    with pytest.raises(ValueError, match="ne correspond pas"):
        _validate_signing_key(private_key, trusted_file)


def test_update_signer_accepts_only_the_provisioned_key_pair(tmp_path):
    private_key = Ed25519PrivateKey.generate()
    trusted_file = tmp_path / "trusted-public.pem"
    trusted_file.write_bytes(public_key_pem(private_key.public_key()))

    _validate_signing_key(private_key, trusted_file)
