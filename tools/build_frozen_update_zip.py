#!/usr/bin/env python3
"""Crée le payload ZIP ONEDIR propre utilisé pour les mises à jour en ligne et hors ligne."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from yelen_notes.services.license_service import PUBLISHER_PUB_FILENAME
from yelen_notes.services.update_service import inspect_frozen_update_zip


def build_payload(source: Path, destination: Path, *, force: bool = False) -> tuple[str, int]:
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if not source.is_dir() or not (source / "YelenNotes.exe").is_file():
        raise ValueError("Le dossier source doit être un build Windows ONEDIR contenant YelenNotes.exe.")
    if source == destination or source in destination.parents:
        raise ValueError("Le ZIP de sortie ne peut pas être créé dans le dossier ONEDIR source.")

    if destination.exists() and not force:
        raise ValueError("Le fichier de sortie existe déjà; choisissez un autre nom (pas d'écrasement implicite).")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    os.close(descriptor)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(source.rglob("*")):
                if path.is_symlink():
                    raise ValueError(f"Lien symbolique refusé dans le build : {path.relative_to(source)}")
                if not path.is_file():
                    continue
                relative = path.relative_to(source)
                # Seule la clé publique éditeur est distribuable, car le payload complet est signé
                # par la clé de mise à jour indépendante; aucune autre configuration ne sort.
                if relative.parts[0].casefold() == "config" and relative.parts != ("config", PUBLISHER_PUB_FILENAME):
                    continue
                archive.write(path, Path("YELEN-NOTES") / relative)
        payload = temp_path.read_bytes()
        version, _prefix = inspect_frozen_update_zip(payload)
        if force:
            os.replace(temp_path, destination)
        else:
            # Création atomique sans écraser un fichier concurrent déjà publié.
            os.link(temp_path, destination)
        return version, destination.stat().st_size
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("onedir", type=Path, help="Dossier dist\\YELEN-NOTES issu du build Windows")
    parser.add_argument("output", type=Path, help="ZIP payload propre à transmettre au signataire")
    parser.add_argument("--force", action="store_true", help="Remplacer atomiquement un payload existant après vérification")
    args = parser.parse_args()
    try:
        version, size = build_payload(args.onedir, args.output, force=args.force)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(f"Payload ONEDIR validé : OviCloud Notes v{version}")
    print(f"Fichier : {args.output.resolve()} ({size:,} octets)")
    print("La configuration locale, les données scolaires et les fichiers de licence ont été exclus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
