# -*- mode: python ; coding: utf-8 -*-
"""Spécification PyInstaller ONEDIR pour OviCloud Notes (Windows 10/11 64 bits — Python 3.12).

Produit un dossier portable autonome `dist/YELEN-NOTES/` contenant :
- YelenNotes.exe
- _internal/ (Python 3.12 et bibliothèques embarquées)
- resources/, config/, migrations/, README.txt, VERSION.txt
Les données scolaires sont stockées séparément dans C:\\ProgramData\\YelenNotes\\.
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT_DIR = Path(SPECPATH).resolve().parent

block_cipher = None

added_files = [
    (str(ROOT_DIR / "resources"), "resources"),
    (str(ROOT_DIR / "migrations"), "migrations"),
    (str(ROOT_DIR / "config" / "yelen_notes.example.ini"), "config"),
    (str(ROOT_DIR / "config" / "yelen_publisher_pub.json"), "config"),
    (str(ROOT_DIR / "packaging" / "apply_frozen_update.ps1"), "packaging"),
    (str(ROOT_DIR / "VERSION.txt"), "."),
    (str(ROOT_DIR / "README.txt"), "."),
]
# Clé publique de confiance facultative : elle ne doit être provisionnée qu'après validation
# indépendante de son empreinte; aucune clé privée n'est incluse dans le build.
update_public_key = ROOT_DIR / "config" / "ovicloud_update_pub.pem"
if update_public_key.is_file():
    added_files.append((str(update_public_key), "config"))

# Modules runtime-découverts par le signataire et le vérificateur QR local.
extra_datas = []
extra_binaries = []
extra_hiddenimports = []
for package_name in ("fitz", "pymupdf", "qrcode", "psycopg"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package_name)
    extra_datas.extend(package_datas)
    extra_binaries.extend(package_binaries)
    extra_hiddenimports.extend(package_hiddenimports)

hidden_imports = [
    "fitz",
    "pymupdf",
    "qrcode",
    "zxingcpp",
    "waitress",
    "logging.config",
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.postgresql.psycopg",
    "psycopg",
    "psycopg.pq",
    "psycopg_binary",
    "psycopg_binary.pq",
    "sqlalchemy.sql.default_comparator",
    "flask_migrate",
    "alembic",
    "alembic.runtime.migration",
    "alembic.operations",
    "alembic.script",
    "openpyxl",
    "reportlab",
    "reportlab.pdfbase.ttfonts",
    "PIL",
    "cryptography",
    "cryptography.hazmat.backends.openssl",
    "cryptography.hazmat.primitives.asymmetric.ed25519",
    "cryptography.hazmat.primitives.serialization",
    *extra_hiddenimports,
]

a = Analysis(
    [str(ROOT_DIR / "run.py")],
    pathex=[str(ROOT_DIR)],
    binaries=extra_binaries,
    datas=added_files + extra_datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "numpy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YelenNotes",
    icon=str(ROOT_DIR / "resources" / "static" / "images" / "ovicloud.ico"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="YELEN-NOTES",
)
