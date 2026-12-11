from io import BytesIO
from types import SimpleNamespace
import zipfile

import pytest

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import PedagogicalResource
from yelen_notes.services.backup_service import create_safe_backup, restore_from_backup_archive
from yelen_notes.services.pedagogical_library_service import (
    LIBRARY_PACKAGE_MANIFEST,
    LIBRARY_PACKAGE_SCHEMA,
    PedagogicalLibraryError,
    create_library_package,
    read_library_package,
    resource_file_path,
    store_uploaded_file,
)


def _login(client, username="admin", password="AdminPass2026!"):
    page = client.get("/connexion")
    response = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    return client


def test_upload_package_round_trip_and_content_integrity(app):
    paths = app.config["RUNTIME_PATHS"]
    content = b"%PDF-1.7\nvalid test document\n"
    stored = store_uploaded_file(
        SimpleNamespace(filename="cours.pdf", stream=BytesIO(content)), paths, 1
    )
    resource = SimpleNamespace(
        id=1,
        title="Les fractions",
        description="Exercices de découverte",
        educational_level="CM2",
        subject="Mathématiques",
        notion="Fractions équivalentes",
        original_filename="cours.pdf",
        file_extension=".pdf",
        media_type="application/pdf",
        file_size=len(content),
        sha256=stored["sha256"],
        storage_key=stored["storage_key"],
    )

    package = create_library_package([resource], paths, 1)
    imported = read_library_package(package)

    assert imported == [{
        "title": "Les fractions",
        "description": "Exercices de découverte",
        "educational_level": "CM2",
        "subject": "Mathématiques",
        "notion": "Fractions équivalentes",
        "original_filename": "cours.pdf",
        "file_extension": ".pdf",
        "media_type": "application/pdf",
        "file_size": len(content),
        "sha256": stored["sha256"],
        "content": content,
    }]
    assert resource_file_path(paths, 1, stored["storage_key"]).read_bytes() == content


def test_upload_rejects_spoofed_or_unapproved_files(app):
    paths = app.config["RUNTIME_PATHS"]
    with pytest.raises(PedagogicalLibraryError, match="ne correspond pas"):
        store_uploaded_file(
            SimpleNamespace(filename="cours.pdf", stream=BytesIO(b"not a PDF")), paths, 1
        )
    with pytest.raises(PedagogicalLibraryError, match="Format non accepté"):
        store_uploaded_file(
            SimpleNamespace(filename="programme.html", stream=BytesIO(b"<script>")), paths, 1
        )
    with pytest.raises(PedagogicalLibraryError, match="Clé de fichier"):
        resource_file_path(paths, 1, "../../secret.pdf")


def test_package_rejects_traversal_and_manifest_tampering():
    manifest = {
        "schema": LIBRARY_PACKAGE_SCHEMA,
        "resources": [],
    }
    output = BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(LIBRARY_PACKAGE_MANIFEST, __import__("json").dumps(manifest))
        archive.writestr("../outside.pdf", b"%PDF-1.7")
    with pytest.raises(PedagogicalLibraryError, match="Chemin suspect"):
        read_library_package(output.getvalue())


def test_library_files_are_included_and_restored_with_native_backup(app):
    paths = app.config["RUNTIME_PATHS"]
    content = b"%PDF-1.7\nbackup document\n"
    stored = store_uploaded_file(
        SimpleNamespace(filename="support.pdf", stream=BytesIO(content)), paths, 1
    )
    target = resource_file_path(paths, 1, stored["storage_key"])

    with app.app_context():
        backup = create_safe_backup(paths, record_in_db=False)
    with zipfile.ZipFile(backup, "r") as archive:
        assert f"documents/bibliotheque_pedagogique/1/{stored['storage_key']}" in archive.namelist()

    target.unlink()
    with app.app_context():
        restored = restore_from_backup_archive(backup, paths)
    assert restored.is_valid
    assert target.read_bytes() == content


def test_library_routes_add_download_export_and_ignore_duplicate(app, configured_school):
    client = _login(app.test_client())
    listing = client.get("/bibliotheque-pedagogique")
    assert listing.status_code == 200
    assert "Bibliothèque pédagogique" in listing.get_data(as_text=True)
    csrf = extract_csrf_token(listing.data)

    created = client.post(
        "/bibliotheque-pedagogique/ajouter",
        data={
            "csrf_token": csrf,
            "title": "Fiche de lecture",
            "description": "Lecture guidée",
            "educational_level": "CM2",
            "subject": "Français",
            "notion": "Compréhension",
            "resource_file": (BytesIO(b"%PDF-1.7\nfiche\n"), "fiche.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert created.status_code == 200
    assert "Fiche de lecture" in created.get_data(as_text=True)

    with app.app_context():
        resource = PedagogicalResource.query.one()
        resource_id = resource.id

    download = client.get(f"/bibliotheque-pedagogique/{resource_id}/telecharger")
    assert download.status_code == 200
    assert download.data.startswith(b"%PDF-")
    assert download.headers["X-Content-Type-Options"] == "nosniff"

    exported = client.get("/bibliotheque-pedagogique/exporter")
    assert exported.status_code == 200
    assert exported.mimetype == "application/zip"
    package = exported.data
    imported = client.post(
        "/bibliotheque-pedagogique/importer",
        data={
            "csrf_token": csrf,
            "package_file": (BytesIO(package), "bibliotheque.zip"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert imported.status_code == 200
    assert "déjà présentes" in imported.get_data(as_text=True)
    with app.app_context():
        assert PedagogicalResource.query.count() == 1
