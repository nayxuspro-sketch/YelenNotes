#!/usr/bin/env python3
"""Crée une archive HMAC complète du journal ou vérifie une archive existante."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy.exc import SQLAlchemyError

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.models import AuditLog
from yelen_notes.services.audit_integrity import (
    AuditIntegrityError,
    build_audit_chain_export,
    derive_audit_export_key,
    verify_audit_chain_export,
    write_verified_audit_archive,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--destination",
        type=Path,
        help="Dossier d'archivage déjà créé, hors du dossier programme et des données actives",
    )
    mode.add_argument("--verify", type=Path, help="Archive JSONL à vérifier")
    args = parser.parse_args()

    try:
        app = create_app(auto_init_db=False)
        key = derive_audit_export_key(app.config["SECRET_KEY"])
        if args.verify is not None:
            archive_path = args.verify.expanduser().resolve(strict=True)
            count = verify_audit_chain_export(archive_path.read_bytes(), key)
            print(f"Archive valide : {count} entrée(s) vérifiée(s) — {archive_path}")
            return 0

        paths = app.config["RUNTIME_PATHS"]
        destination_dir = args.destination.expanduser().resolve(strict=True)
        data_dir = paths.data_dir.resolve()
        program_root = paths.program_root.resolve()
        if not destination_dir.is_dir():
            parser.error("Le dossier de destination doit déjà exister.")
        if destination_dir.is_relative_to(data_dir) or destination_dir.is_relative_to(program_root):
            parser.error("L'archive doit être stockée hors des données actives et du dossier programme.")

        with app.app_context():
            db.session.add(
                AuditLog(
                    username_snapshot="système",
                    ip_address="cli",
                    module="audit",
                    action="AUDIT_ARCHIVE_EXPORT",
                    status="SUCCESS",
                    summary="Création d'une archive HMAC complète du journal d'audit",
                )
            )
            db.session.commit()
            entries = AuditLog.query.order_by(AuditLog.id.asc()).all()
            payload = build_audit_chain_export(entries, key)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        archive_path = destination_dir / f"journal-audit-{timestamp}.jsonl"
        write_verified_audit_archive(payload, key, archive_path)
        print(f"Archive créée et vérifiée : {len(entries)} entrée(s) — {archive_path}")
        print("Protégez le dossier de destination par des ACL indépendantes et une politique de rétention.")
        return 0
    except (AuditIntegrityError, OSError, SQLAlchemyError, RuntimeError, ValueError) as exc:
        print(f"Échec de l'archivage/vérification d'audit : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
