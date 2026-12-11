"""Bibliothèque de ressources pédagogiques hors ligne et échange par paquets."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from werkzeug.datastructures import FileStorage

from yelen_notes.extensions import db
from yelen_notes.models import PedagogicalResource
from yelen_notes.security import (
    any_permission_required,
    get_current_establishment_id,
    has_permission,
    permission_required,
    record_audit_log,
)
from yelen_notes.services.pedagogical_library_service import (
    ALLOWED_LIBRARY_FILE_TYPES,
    MAX_LIBRARY_PACKAGE_BYTES,
    PedagogicalLibraryError,
    create_library_package,
    library_storage_dir,
    read_library_package,
    resource_file_path,
    store_uploaded_file,
    validate_resource_metadata,
)

pedagogical_library_bp = Blueprint("pedagogical_library", __name__)


def _establishment_id() -> int:
    return get_current_establishment_id(current_user)


def _filtered_resources(establishment_id: int):
    query = PedagogicalResource.query.filter_by(establishment_id=establishment_id)
    search = " ".join((request.args.get("q") or "").split())[:120]
    level = " ".join((request.args.get("level") or "").split())[:80]
    subject = " ".join((request.args.get("subject") or "").split())[:100]
    if search:
        escaped = search.replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.filter(
            db.or_(
                PedagogicalResource.title.ilike(pattern, escape="\\"),
                PedagogicalResource.description.ilike(pattern, escape="\\"),
                PedagogicalResource.notion.ilike(pattern, escape="\\"),
            )
        )
    if level:
        query = query.filter(PedagogicalResource.educational_level == level)
    if subject:
        query = query.filter(PedagogicalResource.subject == subject)
    resources = query.order_by(
        PedagogicalResource.subject,
        PedagogicalResource.educational_level,
        PedagogicalResource.title,
        PedagogicalResource.id.desc(),
    ).limit(250).all()
    return resources, search, level, subject


@pedagogical_library_bp.route("/bibliotheque-pedagogique")
@permission_required("library.view", module="library")
def index():
    establishment_id = _establishment_id()
    resources, search, selected_level, selected_subject = _filtered_resources(establishment_id)
    levels = [row[0] for row in db.session.query(PedagogicalResource.educational_level)
              .filter_by(establishment_id=establishment_id)
              .distinct().order_by(PedagogicalResource.educational_level).all()]
    subjects = [row[0] for row in db.session.query(PedagogicalResource.subject)
                .filter_by(establishment_id=establishment_id)
                .distinct().order_by(PedagogicalResource.subject).all()]
    can_add = has_permission(current_user, "library.create")
    return render_template(
        "academics/pedagogical_library.html",
        resources=resources,
        search=search,
        selected_level=selected_level,
        selected_subject=selected_subject,
        levels=levels,
        subjects=subjects,
        can_add=can_add,
        can_manage=has_permission(current_user, "library.manage"),
        can_export=has_permission(current_user, "library.export"),
        allowed_types=ALLOWED_LIBRARY_FILE_TYPES,
        max_file_mib=25,
    )


@pedagogical_library_bp.route("/bibliotheque-pedagogique/ajouter", methods=["POST"])
@permission_required("library.create", module="library")
def add_resource():
    establishment_id = _establishment_id()
    upload = request.files.get("resource_file")
    stored = None
    try:
        metadata = validate_resource_metadata(
            title=request.form.get("title"),
            description=request.form.get("description"),
            educational_level=request.form.get("educational_level"),
            subject=request.form.get("subject"),
            notion=request.form.get("notion"),
        )
        if upload is None or not upload.filename:
            raise PedagogicalLibraryError("Choisissez un fichier pédagogique à ajouter.")
        stored = store_uploaded_file(upload, current_app_paths(), establishment_id)
        resource = PedagogicalResource(
            establishment_id=establishment_id,
            created_by_id=current_user.id,
            **metadata,
            **{key: stored[key] for key in (
                "storage_key", "original_filename", "file_extension", "media_type", "file_size", "sha256"
            )},
        )
        db.session.add(resource)
        db.session.flush()
        record_audit_log(
            "LIBRARY_RESOURCE_CREATE",
            f"Ajout de la ressource pédagogique « {resource.title} »",
            module="library",
            establishment_id=establishment_id,
            target_type="PedagogicalResource",
            target_id=resource.id,
            commit=True,
        )
        flash("Ressource ajoutée à la bibliothèque pédagogique.", "success")
    except PedagogicalLibraryError as exc:
        db.session.rollback()
        if stored:
            _remove_stored_file(establishment_id, stored["storage_key"])
        flash(str(exc), "danger")
    except Exception:
        db.session.rollback()
        if stored:
            _remove_stored_file(establishment_id, stored["storage_key"])
        raise
    return redirect(url_for("pedagogical_library.index"))


@pedagogical_library_bp.route("/bibliotheque-pedagogique/<int:resource_id>/telecharger")
@permission_required("library.view", module="library")
def download_resource(resource_id: int):
    resource = PedagogicalResource.query.filter_by(
        id=resource_id, establishment_id=_establishment_id()
    ).first_or_404()
    paths = current_app_paths()
    try:
        path = resource_file_path(paths, resource.establishment_id, resource.storage_key)
    except PedagogicalLibraryError:
        abort(404)
    if not path.is_file():
        abort(404)
    response = send_file(
        path,
        mimetype=resource.media_type,
        as_attachment=True,
        download_name=resource.original_filename,
        conditional=True,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@pedagogical_library_bp.route("/bibliotheque-pedagogique/<int:resource_id>/supprimer", methods=["POST"])
@any_permission_required("library.manage", "library.create", module="library")
def delete_resource(resource_id: int):
    establishment_id = _establishment_id()
    resource = PedagogicalResource.query.filter_by(
        id=resource_id, establishment_id=establishment_id
    ).first_or_404()
    can_manage_all = has_permission(current_user, "library.manage")
    if not can_manage_all and resource.created_by_id != current_user.id:
        abort(403)
    title, storage_key, resource_id = resource.title, resource.storage_key, resource.id
    db.session.delete(resource)
    record_audit_log(
        "LIBRARY_RESOURCE_DELETE",
        f"Suppression de la ressource pédagogique « {title} »",
        module="library",
        establishment_id=establishment_id,
        target_type="PedagogicalResource",
        target_id=resource_id,
        commit=True,
    )
    _remove_stored_file(establishment_id, storage_key)
    flash("Ressource retirée de la bibliothèque.", "success")
    return redirect(url_for("pedagogical_library.index"))


@pedagogical_library_bp.route("/bibliotheque-pedagogique/exporter")
@permission_required("library.export", module="library")
def export_package():
    establishment_id = _establishment_id()
    resources, _search, _level, _subject = _filtered_resources(establishment_id)
    try:
        content = create_library_package(resources, current_app_paths(), establishment_id)
    except PedagogicalLibraryError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("pedagogical_library.index"))
    return send_file(
        BytesIO(content),
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"bibliotheque-pedagogique-{date.today().isoformat()}.zip",
    )


@pedagogical_library_bp.route("/bibliotheque-pedagogique/importer", methods=["POST"])
@permission_required("library.create", module="library")
def import_package():
    establishment_id = _establishment_id()
    uploaded = request.files.get("package_file")
    if uploaded is None or not uploaded.filename or not uploaded.filename.casefold().endswith(".zip"):
        flash("Choisissez un paquet de bibliothèque pédagogique au format .zip.", "danger")
        return redirect(url_for("pedagogical_library.index"))
    package = uploaded.stream.read(MAX_LIBRARY_PACKAGE_BYTES + 1)
    paths = current_app_paths()
    stored_keys: list[str] = []
    imported = 0
    skipped = 0
    try:
        items = read_library_package(package)
        for item in items:
            duplicate = PedagogicalResource.query.filter_by(
                establishment_id=establishment_id,
                sha256=item["sha256"],
                title=item["title"],
            ).first()
            if duplicate:
                skipped += 1
                continue
            file = FileStorage(
                stream=BytesIO(item["content"]),
                filename=item["original_filename"],
            )
            stored = store_uploaded_file(file, paths, establishment_id)
            stored_keys.append(stored["storage_key"])
            resource = PedagogicalResource(
                establishment_id=establishment_id,
                created_by_id=current_user.id,
                **{key: item[key] for key in (
                    "title", "description", "educational_level", "subject", "notion"
                )},
                **{key: stored[key] for key in (
                    "storage_key", "original_filename", "file_extension", "media_type", "file_size", "sha256"
                )},
            )
            db.session.add(resource)
            db.session.flush()
            record_audit_log(
                "LIBRARY_RESOURCE_IMPORT",
                f"Import de la ressource pédagogique « {resource.title} »",
                module="library",
                establishment_id=establishment_id,
                target_type="PedagogicalResource",
                target_id=resource.id,
                commit=False,
            )
            imported += 1
        db.session.commit()
    except PedagogicalLibraryError as exc:
        db.session.rollback()
        for storage_key in stored_keys:
            _remove_stored_file(establishment_id, storage_key)
        flash(str(exc), "danger")
        return redirect(url_for("pedagogical_library.index"))
    except Exception:
        db.session.rollback()
        for storage_key in stored_keys:
            _remove_stored_file(establishment_id, storage_key)
        raise

    if imported:
        flash(f"{imported} ressource(s) importée(s).", "success")
    elif skipped:
        flash("Toutes les ressources du paquet sont déjà présentes.", "info")
    if skipped and imported:
        flash(f"{skipped} doublon(s) déjà présent(s) ignoré(s).", "info")
    return redirect(url_for("pedagogical_library.index"))


def current_app_paths():
    from flask import current_app

    return current_app.config["RUNTIME_PATHS"]


def _remove_stored_file(establishment_id: int, storage_key: str) -> None:
    try:
        path = resource_file_path(current_app_paths(), establishment_id, storage_key)
        path.unlink(missing_ok=True)
        directory = library_storage_dir(current_app_paths(), establishment_id)
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    except (OSError, PedagogicalLibraryError):
        # Le nettoyage des fichiers orphelins est préférable à un échec de la réponse HTTP.
        pass
