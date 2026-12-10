#!/usr/bin/env python3
"""Vérificateur local et hors ligne des bulletins OviCloud Notes signés par QR."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from yelen_notes.services.bulletin_signature_service import (
    BulletinSignatureError,
    verify_bulletin_pdf,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bulletin_pdf", type=Path, help="Bulletin PDF à contrôler")
    parser.add_argument("--trusted-key", required=True, type=Path, help="Clé publique PEM approuvée hors bande")
    args = parser.parse_args()
    try:
        if not args.bulletin_pdf.is_file() or not args.trusted_key.is_file():
            raise BulletinSignatureError("PDF ou clé publique introuvable.")
        result = verify_bulletin_pdf(
            args.bulletin_pdf.read_bytes(),
            trusted_public_key_pem=args.trusted_key.read_bytes(),
        )
    except (OSError, BulletinSignatureError) as exc:
        print(f"REFUSÉ — {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("VERDICT : bulletin(s) authentique(s), pages présentes et rendu/texte intacts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
