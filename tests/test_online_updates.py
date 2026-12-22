"""Tests du module de mise à jour en ligne/hors ligne, sauvegardes et cloisonnement des éditions."""

from __future__ import annotations

from dataclasses import replace
import io
import json
from pathlib import Path
from types import SimpleNamespace
import shutil
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import run as yelen_entrypoint
from yelen_notes.blueprints import admin as admin_blueprint
from tools.build_frozen_update_zip import build_payload
import yelen_notes.services.update_service as update_service
from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import ROLE_ADMIN_ETAB, ROLE_DIRECTEUR, ROLE_SUPER_ADMIN, User
from yelen_notes.paths import build_runtime_paths
from yelen_notes.security import ensure_user_role_synced
from yelen_notes.services.license_service import (
    CLIENT_LICENSE_FILENAME,
    PUBLISHER_PUB_FILENAME,
    DEFAULT_PUBLISHER_N_HEX,
    regenerate_publisher_keypair,
)
from yelen_notes.services.update_signature import (
    UPDATE_PAYLOAD_NAME,
    UPDATE_SIGNATURE_NAME,
    UpdateSignatureError,
    create_signed_update_bundle,
    load_private_key,
    private_key_pem,
    public_key_id,
    public_key_pem,
    verify_signed_update_bundle,
)
from yelen_notes.services.update_service import (
    PreparedFrozenUpdate,
    UpdateError,
    _verify_update_bundle,
    apply_program_update,
    check_online_update,
    download_signed_online_release_bundle,
    inspect_and_validate_update_zip,
    inspect_frozen_update_zip,
    inspect_signable_update_zip,
    prepare_frozen_update,
    schedule_frozen_update_swap,
    MAX_OFFLINE_UPDATE_BYTES,
    MAX_UPDATE_ARCHIVE_BYTES,
    is_newer_version,
    parse_semver,
)


def _make_update_zip(version: str = "1.3.2", *, extra: dict[str, bytes] | None = None) -> bytes:
    prefix = f"YelenNotes-{version}/"
    files = {
        "VERSION.txt": version.encode(),
        "run.py": b"# new launcher\n",
        "yelen_notes/__init__.py": b"# updated package\n",
        "resources/templates/base.html": b"<!-- new template -->\n",
        "migrations/versions/update_test.py": b"# migration\n",
        "config/yelen_deployment_edition.json": b"ATTACKER PRIVATE KEY",
        "config/ovicloud_update_pub.pem": b"ATTACKER UPDATE TRUST KEY",
        "config/yelen_notes.ini": b"[security]\nsecret_key=attacker\n",
        "data/database/ecole.db": b"ATTACKER DATABASE",
    }
    files.update(extra or {})
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(prefix + name, content)
    return stream.getvalue()


def _isolated_paths(app, tmp_path, *, deployment: bool):
    original = app.config["RUNTIME_PATHS"]
    root = tmp_path / ("deployment" if deployment else "client")
    config_dir = root / "config"
    data_dir = tmp_path / ("deployment-data" if deployment else "client-data")
    config_dir.mkdir(parents=True)
    (root / "resources" / "templates").mkdir(parents=True)
    (root / "yelen_notes").mkdir(parents=True)
    (root / "run.py").write_text("# old run\n", encoding="utf-8")
    (root / "VERSION.txt").write_text("1.3.1\n", encoding="utf-8")
    (config_dir / "yelen_notes.ini").write_text("[security]\nsecret_key=local-secret\n", encoding="utf-8")
    if deployment:
        shutil.copy2(original.config_dir / "yelen_deployment_edition.json", config_dir)
        shutil.copy2(original.config_dir / "yelen_publisher_pub.json", config_dir)
    else:
        (config_dir / "yelen_publisher_pub.json").write_bytes(
            (original.config_dir / "yelen_publisher_pub.json").read_bytes()
        )
    # L'archive contient aussi volontairement un faux fichier de licence à écraser.
    (config_dir / CLIENT_LICENSE_FILENAME).write_text("LOCAL-YLIC", encoding="utf-8")
    data_dir.mkdir(parents=True)
    db_dir = data_dir / "database"
    db_dir.mkdir()
    shutil.copy2(original.db_path, db_dir / original.db_path.name)
    paths = replace(
        original,
        program_root=root,
        resources_dir=root / "resources",
        templates_dir=root / "resources" / "templates",
        static_dir=root / "resources" / "static",
        fonts_dir=root / "resources" / "static" / "fonts",
        config_dir=config_dir,
        data_dir=data_dir,
        database_dir=db_dir,
        db_path=db_dir / original.db_path.name,
        backups_dir=data_dir / "backups",
        documents_dir=data_dir / "documents",
        bulletins_dir=data_dir / "documents" / "bulletins",
        releves_dir=data_dir / "documents" / "releves",
        logos_dir=data_dir / "logos",
        logs_dir=data_dir / "logs",
    )
    return paths


def test_windows_restart_stop_does_not_kill_its_helper(monkeypatch):
    calls = []
    monkeypatch.setattr(yelen_entrypoint.subprocess, "run", lambda command, **kwargs: calls.append((command, kwargs)))

    yelen_entrypoint._terminate_windows_server(4321)

    assert calls[0][0] == ["taskkill", "/PID", "4321", "/F"]
    assert "/T" not in calls[0][0]
    assert calls[0][1]["check"] is False


def test_online_release_check_semver_and_network_failure(app, tmp_path):
    paths = app.config["RUNTIME_PATHS"]
    assert parse_semver("v1.10.0-rc.2") == (1, 10, 0)
    assert is_newer_version("1.10.0", "1.9.9")
    assert not is_newer_version("1.3.1", "1.3.1.0")

    payload = json.dumps({
        "tag_name": "v1.4.0",
        "name": "Yelen Notes 1.4.0",
        "body": "Notes officielles",
        "published_at": "2026-11-25T12:00:00Z",
    }).encode()
    result = check_online_update(paths, "1.3.1", fetcher=lambda *_a, **_k: payload)
    assert result.reachable is True
    assert result.update_available is True
    assert result.latest_version == "1.4.0"
    assert result.download_tag == "v1.4.0"

    custom_root = tmp_path / "configured-install"
    (custom_root / "config").mkdir(parents=True)
    (custom_root / "config" / "yelen_notes.ini").write_text(
        "[updates]\ngithub_repo = example-school/yelen-notes\n", encoding="utf-8"
    )
    custom_paths = replace(paths, program_root=custom_root)
    requested_urls = []
    custom_check = check_online_update(
        custom_paths,
        "1.3.1",
        fetcher=lambda url, **_kwargs: (requested_urls.append(url) or payload),
    )
    assert custom_check.repository == "example-school/yelen-notes"
    assert requested_urls == ["https://api.github.com/repos/example-school/yelen-notes/releases/latest"]

    offline = check_online_update(paths, "1.3.1", fetcher=lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline")))
    assert offline.reachable is False
    assert "archive .zip" in offline.error_message


def test_online_update_download_selects_only_tagged_signed_asset(app):
    paths = app.config["RUNTIME_PATHS"]
    expected_url = "https://github.com/nayxuspro-sketch/YelenNotes/releases/download/v1.3.2/ovicloud-update-v1.3.2.zip"
    requests = []

    def fetcher(url, **_kwargs):
        requests.append(url)
        if url.endswith("/releases/tags/v1.3.2"):
            return json.dumps({"tag_name": "v1.3.2", "assets": [{
                "name": "ovicloud-update-v1.3.2.zip",
                "browser_download_url": expected_url,
            }]}).encode()
        assert url == expected_url
        return b"signed-bundle"

    result = download_signed_online_release_bundle(paths, "v1.3.2", fetcher=fetcher)
    assert result == b"signed-bundle"
    assert requests == [
        "https://api.github.com/repos/nayxuspro-sketch/YelenNotes/releases/tags/v1.3.2",
        expected_url,
    ]

    with pytest.raises(UpdateError, match="asset signé attendu"):
        download_signed_online_release_bundle(
            paths,
            "v1.3.2",
            fetcher=lambda *_args, **_kwargs: json.dumps({"tag_name": "v1.3.2", "assets": []}).encode(),
        )


def test_archive_validation_rejects_traversal_and_incomplete_package():
    good_version, prefix = inspect_and_validate_update_zip(_make_update_zip())
    assert (good_version, prefix) == ("1.3.2", "YelenNotes-1.3.2/")

    traversal = _make_update_zip(extra={"../../escape.txt": b"bad"})
    with pytest.raises(UpdateError, match="chemin relatif illégal"):
        inspect_and_validate_update_zip(traversal)

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("VERSION.txt", "1.3.2")
    with pytest.raises(UpdateError, match="run.py manquant"):
        inspect_and_validate_update_zip(stream.getvalue())


def _make_frozen_update_zip(
    version: str = "1.5.1",
    *,
    extra: dict[str, bytes] | None = None,
    include_executable: bool = True,
) -> bytes:
    files = {
        "YELEN-NOTES/_internal/VERSION.txt": version.encode(),
        "YELEN-NOTES/_internal/resources/templates/base.html": b"<!doctype html>",
    }
    if include_executable:
        files["YELEN-NOTES/YelenNotes.exe"] = b"Windows executable placeholder"
    files.update(extra or {})
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return stream.getvalue()


def test_frozen_update_allows_only_a_valid_replacement_publisher_key(app):
    paths = app.config["RUNTIME_PATHS"]
    public_path = paths.config_dir / PUBLISHER_PUB_FILENAME
    public_doc = json.loads(public_path.read_text(encoding="utf-8"))
    allowed = _make_frozen_update_zip(extra={
        f"YELEN-NOTES/config/{PUBLISHER_PUB_FILENAME}": json.dumps(public_doc).encode("utf-8"),
    })
    assert inspect_frozen_update_zip(allowed) == ("1.5.1", "YELEN-NOTES/")

    compromised_doc = dict(public_doc, key_id="YELEN-PUB-2026", n_hex=DEFAULT_PUBLISHER_N_HEX)
    compromised = _make_frozen_update_zip(extra={
        f"YELEN-NOTES/config/{PUBLISHER_PUB_FILENAME}": json.dumps(compromised_doc).encode("utf-8"),
    })
    with pytest.raises(UpdateError, match="compromise"):
        inspect_frozen_update_zip(compromised)


def test_frozen_update_package_validation_requires_complete_onedir_layout():
    package = _make_frozen_update_zip()
    assert inspect_frozen_update_zip(package) == ("1.5.1", "YELEN-NOTES/")
    assert inspect_signable_update_zip(package) == ("1.5.1", "YELEN-NOTES/")
    assert inspect_signable_update_zip(_make_update_zip("1.5.1")) == ("1.5.1", "YelenNotes-1.5.1/")

    with pytest.raises(UpdateError, match="incomplet"):
        inspect_frozen_update_zip(_make_frozen_update_zip(include_executable=False))

    with pytest.raises(UpdateError, match="source|VERSION.txt interne"):
        inspect_frozen_update_zip(_make_update_zip("1.5.1"))

    with pytest.raises(UpdateError, match="configuration ou un secret local"):
        inspect_frozen_update_zip(_make_frozen_update_zip(extra={
            "YELEN-NOTES/_internal/config/yelen_deployment_edition.json": b"private",
        }))
    with pytest.raises(UpdateError, match="configuration locale inattendue"):
        inspect_frozen_update_zip(_make_frozen_update_zip(extra={
            "YELEN-NOTES/config/yelen_deployment_edition.json": b"private",
        }))

    with pytest.raises(UpdateError, match="chemin relatif illégal"):
        inspect_frozen_update_zip(_make_frozen_update_zip(extra={
            "YELEN-NOTES/../../outside.txt": b"bad",
        }))


def test_signed_frozen_bundle_uses_public_key_embedded_by_pyinstaller(app, tmp_path):
    paths = _isolated_paths(app, tmp_path, deployment=False)
    packaged_config = paths.program_root / "_internal" / "config"
    packaged_config.mkdir(parents=True)
    private_key = Ed25519PrivateKey.generate()
    (packaged_config / "ovicloud_update_pub.pem").write_bytes(public_key_pem(private_key.public_key()))
    payload = _make_frozen_update_zip("1.5.1")
    bundle = create_signed_update_bundle(payload, version="1.5.1", private_key=private_key)

    verified_payload = _verify_update_bundle(
        paths,
        bundle,
        expected_version="v1.5.1",
        frozen_package=True,
    )

    assert verified_payload == payload


def test_prepare_frozen_update_stages_signed_distribution_and_preserves_local_config(app, tmp_path, monkeypatch):
    paths = _isolated_paths(app, tmp_path, deployment=True)
    (paths.program_root / "YelenNotes.exe").write_bytes(b"old executable")
    (paths.program_root / "_internal").mkdir()
    local_ini = (paths.config_dir / "yelen_notes.ini").read_bytes()
    deployment_key = (paths.config_dir / "yelen_deployment_edition.json").read_bytes()
    client_license = (paths.config_dir / CLIENT_LICENSE_FILENAME).read_bytes()
    public_path = paths.config_dir / "ovicloud_update_pub.pem"
    private_key = Ed25519PrivateKey.generate()
    public_path.write_bytes(public_key_pem(private_key.public_key()))
    replacement_paths = build_runtime_paths(data_dir_override=tmp_path / "replacement-key-data")
    replacement_paths = replace(replacement_paths, config_dir=tmp_path / "replacement-key-config")
    regenerate_publisher_keypair(replacement_paths)
    replacement_public_key = (replacement_paths.config_dir / PUBLISHER_PUB_FILENAME).read_bytes()
    payload = _make_frozen_update_zip(
        "1.5.1",
        extra={f"YELEN-NOTES/config/{PUBLISHER_PUB_FILENAME}": replacement_public_key},
    )
    bundle = create_signed_update_bundle(payload, version="1.5.1", private_key=private_key)
    monkeypatch.setattr(
        "yelen_notes.services.update_service.create_safe_backup",
        lambda *_args, **_kwargs: tmp_path / "verified-pre-update.ovb",
    )

    prepared = prepare_frozen_update(
        paths,
        bundle,
        current_version="1.5.0",
        actor_username="super_root",
        expected_signed_version="v1.5.1",
    )

    assert prepared.previous_version == "1.5.0"
    assert prepared.new_version == "1.5.1"
    assert prepared.backup_filename == "verified-pre-update.ovb"
    assert (prepared.stage_directory / "YelenNotes.exe").read_bytes() == b"Windows executable placeholder"
    assert (prepared.stage_directory / "config" / "yelen_notes.ini").read_bytes() == local_ini
    assert (prepared.stage_directory / "config" / "yelen_deployment_edition.json").read_bytes() == deployment_key
    assert (prepared.stage_directory / "config" / CLIENT_LICENSE_FILENAME).read_bytes() == client_license
    assert (prepared.stage_directory / "config" / PUBLISHER_PUB_FILENAME).read_bytes() == replacement_public_key
    assert (paths.program_root / "YelenNotes.exe").read_bytes() == b"old executable"


def test_frozen_swap_scheduler_copies_helper_and_launches_detached_process(app, tmp_path, monkeypatch):
    original = app.config["RUNTIME_PATHS"]
    frozen_root = tmp_path / "YELEN-NOTES"
    helper_dir = frozen_root / "_internal" / "packaging"
    helper_dir.mkdir(parents=True)
    helper_source = Path(__file__).resolve().parents[1] / "packaging" / "apply_frozen_update.ps1"
    shutil.copy2(helper_source, helper_dir / helper_source.name)
    data_dir = tmp_path / "portable-data"
    data_dir.mkdir()
    stage = tmp_path / ".yelen-update-stage-test"
    stage.mkdir()
    paths = replace(original, program_root=frozen_root, data_dir=data_dir)
    prepared = PreparedFrozenUpdate(stage, "1.5.0", "1.5.1", "backup.ovb")
    launched = []
    monkeypatch.setattr(update_service.sys, "platform", "win32")
    monkeypatch.setattr(update_service.subprocess, "Popen", lambda command, **kwargs: launched.append((command, kwargs)))

    assert schedule_frozen_update_swap(
        paths,
        prepared,
        server_mode="monoposte",
        is_demo=False,
        port=5000,
    ) is True

    command, options = launched[0]
    helper_copy = Path(command[command.index("-File") + 1])
    assert command[0] == "powershell.exe"
    assert helper_copy.is_file()
    assert helper_copy.read_bytes() == helper_source.read_bytes()
    assert str(stage) in command
    assert "-ServerPid" in command
    assert options["cwd"] == str(data_dir)


def test_prepare_frozen_update_rejects_unsigned_bundle_without_staging(app, tmp_path, monkeypatch):
    paths = _isolated_paths(app, tmp_path, deployment=True)
    (paths.program_root / "YelenNotes.exe").write_bytes(b"old executable")
    (paths.program_root / "_internal").mkdir()
    public_path = paths.config_dir / "ovicloud_update_pub.pem"
    public_path.write_bytes(public_key_pem(Ed25519PrivateKey.generate().public_key()))
    backup_called = False

    def backup_must_not_run(*_args, **_kwargs):
        nonlocal backup_called
        backup_called = True
        raise AssertionError("backup must not be created for an unauthenticated package")

    monkeypatch.setattr("yelen_notes.services.update_service.create_safe_backup", backup_must_not_run)
    with pytest.raises(UpdateError, match="enveloppe|signature|ZIP"):
        prepare_frozen_update(
            paths,
            b"not a signed package",
            current_version="1.5.0",
            actor_username="super_root",
        )
    assert not backup_called
    assert not list(paths.program_root.parent.glob(".yelen-update-stage-*"))


def test_apply_update_preserves_school_data_deployment_key_and_local_config(app, tmp_path):
    paths = _isolated_paths(app, tmp_path, deployment=True)
    deployment_key = (paths.config_dir / "yelen_deployment_edition.json").read_bytes()
    local_ini = (paths.config_dir / "yelen_notes.ini").read_bytes()
    local_pub_key = (paths.config_dir / "yelen_publisher_pub.json").read_bytes()
    license_file = paths.config_dir / CLIENT_LICENSE_FILENAME
    data_bytes = paths.db_path.read_bytes()
    archive = _make_update_zip("1.3.2")

    with app.app_context():
        info = apply_program_update(
            paths,
            archive,
            current_version="1.3.1",
            actor_username="super_root",
            source_label="Test ZIP",
            require_signature=False,
        )
    assert info.new_version == "1.3.2"
    assert info.edition_preserved == "Version de déploiement Super Admin"
    assert info.backup_filename.startswith("yelen_notes_backup_pre_update_")
    assert (paths.program_root / "run.py").read_text(encoding="utf-8") == "# new launcher\n"
    assert (paths.config_dir / "yelen_deployment_edition.json").read_bytes() == deployment_key
    assert (paths.config_dir / "yelen_notes.ini").read_bytes() == local_ini
    assert (paths.config_dir / "yelen_publisher_pub.json").read_bytes() == local_pub_key
    assert license_file.read_text(encoding="utf-8") == "LOCAL-YLIC"
    assert paths.db_path.read_bytes() == data_bytes
    assert (paths.backups_dir / info.backup_filename).is_file()
    history = json.loads((paths.data_dir / "update_history.json").read_text(encoding="utf-8"))
    assert history[0]["new_version"] == "1.3.2"


def test_apply_client_update_never_imports_private_key_and_never_downgrades(app, tmp_path):
    paths = _isolated_paths(app, tmp_path, deployment=False)
    assert not (paths.config_dir / "yelen_deployment_edition.json").exists()
    license_file = paths.config_dir / CLIENT_LICENSE_FILENAME

    with app.app_context():
        info = apply_program_update(
            paths,
            _make_update_zip("1.3.2"),
            current_version="1.3.1",
            actor_username="super_root",
            source_label="Test ZIP client",
            require_signature=False,
        )
    assert info.edition_preserved == "Poste Client École (sous licence)"
    assert not (paths.config_dir / "yelen_deployment_edition.json").exists()
    assert license_file.read_text(encoding="utf-8") == "LOCAL-YLIC"

    with pytest.raises(UpdateError, match="Retour arrière refusé"):
        apply_program_update(
            paths,
            _make_update_zip("1.2.0"),
            current_version="1.3.2",
            actor_username="super_root",
            source_label="Older ZIP",
            require_signature=False,
        )


def test_update_signing_private_key_is_encrypted_and_passphrase_checked():
    private_key = Ed25519PrivateKey.generate()
    passphrase = b"correct horse battery staple 2026"
    protected_pem = private_key_pem(private_key, passphrase)

    assert b"ENCRYPTED" in protected_pem
    loaded_key = load_private_key(protected_pem, passphrase)
    assert public_key_id(loaded_key.public_key()) == public_key_id(private_key.public_key())
    with pytest.raises(UpdateSignatureError, match="mot de passe incorrect"):
        load_private_key(protected_pem, b"incorrect passphrase")
    with pytest.raises(UpdateSignatureError, match="mot de passe est requis"):
        private_key_pem(private_key, b"")


def test_signed_updates_require_trusted_key_and_reject_tampering(app, tmp_path):
    paths = _isolated_paths(app, tmp_path, deployment=False)
    raw_zip = _make_update_zip("1.3.2")
    private_key = Ed25519PrivateKey.generate()
    trusted_key = private_key.public_key()
    bundle = create_signed_update_bundle(raw_zip, version="1.3.2", private_key=private_key)

    with app.app_context():
        with pytest.raises(UpdateError, match="clé publique de confiance absente"):
            apply_program_update(
                paths,
                bundle,
                current_version="1.3.1",
                actor_username="super_root",
                source_label="Signed test",
            )

        trusted_pem = public_key_pem(trusted_key)
        trusted_path = paths.config_dir / "ovicloud_update_pub.pem"
        trusted_path.write_bytes(trusted_pem)
        info = apply_program_update(
            paths,
            bundle,
            current_version="1.3.1",
            actor_username="super_root",
            source_label="Signed test",
            require_signature=True,
            expected_signed_version="v1.3.2",
        )
    assert info.new_version == "1.3.2"
    assert trusted_path.read_bytes() == trusted_pem
    protected_state = (
        (paths.program_root / "run.py").read_bytes(),
        paths.db_path.read_bytes(),
        sorted(item.name for item in paths.backups_dir.glob("*")),
    )

    mismatch_bundle = create_signed_update_bundle(raw_zip, version="1.3.3", private_key=private_key)
    with app.app_context():
        with pytest.raises(UpdateError, match="Version du manifeste signée différente"):
            apply_program_update(
                paths,
                mismatch_bundle,
                current_version="1.3.2",
                actor_username="super_root",
                source_label="Version substitution test",
                allow_same_or_older=True,
                require_signature=True,
            )

    payload_tamper_stream = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle), "r") as source, zipfile.ZipFile(
        payload_tamper_stream, "w", zipfile.ZIP_STORED
    ) as altered:
        for member in source.infolist():
            content = source.read(member.filename)
            if member.filename == UPDATE_PAYLOAD_NAME:
                content = content[:-1] + bytes([content[-1] ^ 1])
            altered.writestr(member.filename, content)
    with pytest.raises(UpdateSignatureError, match="empreinte SHA-256"):
        verify_signed_update_bundle(payload_tamper_stream.getvalue(), public_key=trusted_key)

    unsupported_compression = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle), "r") as source, zipfile.ZipFile(
        unsupported_compression, "w"
    ) as altered:
        for member in source.infolist():
            altered.writestr(
                member.filename,
                source.read(member.filename),
                compress_type=zipfile.ZIP_BZIP2 if member.filename == UPDATE_PAYLOAD_NAME else zipfile.ZIP_STORED,
            )
    with pytest.raises(UpdateSignatureError, match="compression non prise en charge"):
        verify_signed_update_bundle(unsupported_compression.getvalue(), public_key=trusted_key)

    tampered_stream = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle), "r") as source, zipfile.ZipFile(
        tampered_stream, "w", zipfile.ZIP_STORED
    ) as altered:
        for member in source.infolist():
            content = source.read(member.filename)
            if member.filename == UPDATE_SIGNATURE_NAME:
                content = bytes(64)
            altered.writestr(member.filename, content)
    bad_bundle = tampered_stream.getvalue()
    with app.app_context():
        with pytest.raises(UpdateError, match="Signature Ed25519 invalide"):
            apply_program_update(
                paths,
                bad_bundle,
                current_version="1.3.2",
                actor_username="super_root",
                source_label="Tampered test",
                allow_same_or_older=True,
                require_signature=True,
            )
    assert (
        (paths.program_root / "run.py").read_bytes(),
        paths.db_path.read_bytes(),
        sorted(item.name for item in paths.backups_dir.glob("*")),
    ) == protected_state


def test_update_routes_reject_roles_without_update_permissions(app, configured_school, tmp_path):
    isolated_config = tmp_path / "update-config"
    isolated_config.mkdir()
    app.config["RUNTIME_PATHS"] = replace(
        app.config["RUNTIME_PATHS"],
        config_dir=isolated_config,
    )
    with app.app_context():
        establishment_admin = User(
            username="update_establishment_admin",
            full_name="Administrateur Établissement",
            role=ROLE_ADMIN_ETAB,
            is_active=True,
        )
        establishment_admin.set_password("EtabPass2026!")
        db.session.add(establishment_admin)
        db.session.flush()
        ensure_user_role_synced(establishment_admin)
        db.session.commit()

    admin = app.test_client()
    login_page = admin.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    assert admin.post(
        "/connexion",
        data={
            "csrf_token": csrf,
            "username": "update_establishment_admin",
            "password": "EtabPass2026!",
        },
        follow_redirects=True,
    ).status_code == 200
    assert admin.get("/administration/mises-a-jour").status_code == 403
    assert admin.post(
        "/administration/mises-a-jour/appliquer-en-ligne",
        data={"csrf_token": csrf},
    ).status_code == 403

    with app.app_context():
        super_admin = User(
            username="update_super",
            full_name="Super Administrateur",
            role=ROLE_SUPER_ADMIN,
            is_active=True,
        )
        super_admin.set_password("SuperPass2026!")
        db.session.add(super_admin)
        db.session.flush()
        ensure_user_role_synced(super_admin)
        db.session.commit()

    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    assert client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": "update_super", "password": "SuperPass2026!"},
        follow_redirects=True,
    ).status_code == 200
    paths = app.config["RUNTIME_PATHS"]
    before_state = (
        (paths.program_root / "run.py").read_bytes(),
        paths.db_path.read_bytes(),
        sorted(item.name for item in paths.backups_dir.glob("*")),
    )
    response = client.get("/administration/mises-a-jour")
    assert response.status_code == 200
    page = response.data.decode("utf-8")
    assert "Mise à jour de OviCloud Notes" in page
    assert "Mises à jour en ligne" in page

    rejected = client.post(
        "/administration/mises-a-jour/importer",
        data={
            "csrf_token": extract_csrf_token(response.data),
            "update_zip": (io.BytesIO(_make_update_zip("9.9.9")), "unsigned.zip"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    rejected_html = rejected.data.decode("utf-8")
    assert rejected.status_code == 200
    assert "clé publique de confiance absente" in rejected_html
    assert (
        (paths.program_root / "run.py").read_bytes(),
        paths.db_path.read_bytes(),
        sorted(item.name for item in paths.backups_dir.glob("*")),
    ) == before_state


def test_director_can_check_and_install_application_updates(app, configured_school, monkeypatch):
    with app.app_context():
        director = User(
            username="updates_director",
            full_name="Directrice de test",
            role=ROLE_DIRECTEUR,
            is_active=True,
        )
        director.set_password("DirectorPass2026!")
        db.session.add(director)
        db.session.flush()
        ensure_user_role_synced(director)
        db.session.commit()

    check_calls = []
    monkeypatch.setattr(
        admin_blueprint,
        "check_online_update",
        lambda paths, version: check_calls.append((paths, version)) or SimpleNamespace(
            reachable=False, error_message="réseau de test indisponible"
        ),
    )
    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    assert client.post(
        "/connexion",
        data={
            "csrf_token": csrf,
            "username": "updates_director",
            "password": "DirectorPass2026!",
        },
        follow_redirects=True,
    ).status_code == 200

    page = client.get("/administration/mises-a-jour")
    assert page.status_code == 200
    html = page.data.decode("utf-8")
    assert "Mises à jour en ligne" in html
    assert "Vérifier les mises à jour" in html
    assert "Installer un paquet hors ligne" in html

    checked = client.get("/administration/mises-a-jour?verifier=1")
    assert checked.status_code == 200
    assert len(check_calls) == 1

    online_install = client.post(
        "/administration/mises-a-jour/appliquer-en-ligne",
        data={"csrf_token": extract_csrf_token(page.data)},
        follow_redirects=True,
    )
    assert online_install.status_code == 200
    assert "Mise à jour en ligne annulée" in online_install.data.decode("utf-8")
    assert len(check_calls) == 2

    rejected_archive = client.post(
        "/administration/mises-a-jour/importer",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "update_zip": (io.BytesIO(b"not a signed update bundle"), "update.zip"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert rejected_archive.status_code == 200
    assert "Import de mise à jour annulé" in rejected_archive.data.decode("utf-8")


def test_signed_frozen_bundle_is_available_for_manual_import_without_relicensing(
    app, configured_school, monkeypatch
):
    # Simule une installation v1.5.1 recevant son paquet de mise à jour v1.5.2.
    monkeypatch.setitem(app.config, "APP_VERSION", "1.5.1")
    assert MAX_OFFLINE_UPDATE_BYTES == MAX_UPDATE_ARCHIVE_BYTES
    assert app.config["MAX_CONTENT_LENGTH"] < MAX_OFFLINE_UPDATE_BYTES
    assert app.config["MAX_OFFLINE_UPDATE_REQUEST_LENGTH"] > MAX_OFFLINE_UPDATE_BYTES
    with app.app_context():
        super_admin = User(
            username="manual_update_super",
            full_name="Super Administrateur de test",
            role=ROLE_SUPER_ADMIN,
            is_active=True,
        )
        super_admin.set_password("ManualUpdatePass2026!")
        db.session.add(super_admin)
        db.session.flush()
        ensure_user_role_synced(super_admin)
        db.session.commit()

    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    assert client.post(
        "/connexion",
        data={
            "csrf_token": csrf,
            "username": "manual_update_super",
            "password": "ManualUpdatePass2026!",
        },
        follow_redirects=True,
    ).status_code == 200

    uploaded_bundle = b"same-signed-package-used-by-online-release"
    prepared = PreparedFrozenUpdate(Path("stage"), "1.5.1", "1.5.2", "pre-update.ovb")
    calls = {}

    def fake_prepare(paths, bundle, **kwargs):
        calls["prepare"] = (paths, bundle, kwargs)
        calls["request_limit"] = admin_blueprint.request.max_content_length
        return prepared

    def fake_schedule(paths, staged, **kwargs):
        calls["schedule"] = (paths, staged, kwargs)
        return True

    monkeypatch.setattr(admin_blueprint.sys, "frozen", True, raising=False)
    monkeypatch.setattr(admin_blueprint, "prepare_frozen_update", fake_prepare)
    monkeypatch.setattr(admin_blueprint, "schedule_frozen_update_swap", fake_schedule)
    page = client.get("/administration/mises-a-jour")
    csrf = extract_csrf_token(page.data)
    response = client.post(
        "/administration/mises-a-jour/importer",
        data={
            "csrf_token": csrf,
            "update_zip": (io.BytesIO(uploaded_bundle), "ovicloud-update-v1.5.2.zip"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert calls["prepare"][1] == uploaded_bundle
    assert calls["request_limit"] == app.config["MAX_OFFLINE_UPDATE_REQUEST_LENGTH"]
    assert calls["prepare"][2]["current_version"] == "1.5.1"
    assert calls["schedule"][1] == prepared
    assert calls["schedule"][2]["server_mode"] in {"monoposte", "multiposte"}
    assert calls["schedule"][2]["port"] > 0


def test_frozen_release_builder_excludes_machine_config_and_validates_atomically(tmp_path, app):
    onedir = tmp_path / "dist" / "YELEN-NOTES"
    (onedir / "_internal" / "resources" / "templates").mkdir(parents=True)
    (onedir / "config").mkdir()
    shutil.copy2(app.config["RUNTIME_PATHS"].config_dir / PUBLISHER_PUB_FILENAME, onedir / "config" / PUBLISHER_PUB_FILENAME)
    (onedir / "YelenNotes.exe").write_bytes(b"exe")
    (onedir / "_internal" / "VERSION.txt").write_text("1.5.2\n", encoding="utf-8")
    (onedir / "_internal" / "resources" / "templates" / "base.html").write_text("ok", encoding="utf-8")
    (onedir / "config" / "yelen_license.ylic").write_text("machine-specific", encoding="utf-8")
    (onedir / "config" / "yelen_notes.ini").write_text("local-config", encoding="utf-8")
    output = tmp_path / "release" / "payload.zip"

    version, size = build_payload(onedir, output)

    assert (version, size) == ("1.5.2", output.stat().st_size)
    assert inspect_frozen_update_zip(output.read_bytes()) == ("1.5.2", "YELEN-NOTES/")
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
    assert "YELEN-NOTES/YelenNotes.exe" in names
    assert f"YELEN-NOTES/config/{PUBLISHER_PUB_FILENAME}" in names
    assert {name for name in names if "/config/" in name} == {f"YELEN-NOTES/config/{PUBLISHER_PUB_FILENAME}"}
    with pytest.raises(ValueError, match="existe déjà"):
        build_payload(onedir, output)
