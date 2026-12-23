# Vérification de signature / récupération de test OviCloud Notes v1.8.38.
# Avec -VerifyOnly : aucune extraction, aucune modification de l'installation ou des données.
# Sans -VerifyOnly : récupération de test sur copies uniquement; fermer l'application d'abord.
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'

$oldProgram = 'E:\YELEN-NOTES-20'
$newProgram = 'E:\YELEN-NOTES-20-v1.8.38-test'
$sourceData = 'C:\ProgramData\YelenNotes'
$testData = 'C:\ProgramData\YelenNotes-v1.8.38-test'
$bundle = Join-Path $env:USERPROFILE 'Downloads\ovicloud-update-v1.8.38.zip'
$expectedSha256 = '892f8cd0e2faf11c4069d03755e43fc556a8c9081749a9a39d6d42742b823f62'
$backupName = 'yelen_notes_backup_pre_migration_20261222_194520_738977.zip'

function Stop-Safely([string]$Message) {
    throw $Message
}

if (-not $VerifyOnly -and (Get-Process -Name 'YelenNotes' -ErrorAction SilentlyContinue)) {
    Stop-Safely 'Fermez d’abord toute instance YelenNotes.exe, puis relancez ce script.'
}
if (-not (Test-Path -LiteralPath $bundle -PathType Leaf)) {
    Stop-Safely "Paquet introuvable : $bundle"
}
if (-not (Test-Path -LiteralPath (Join-Path $oldProgram 'YelenNotes.exe') -PathType Leaf)) {
    Stop-Safely "Installation actuelle introuvable : $oldProgram"
}
if (-not (Test-Path -LiteralPath $sourceData -PathType Container)) {
    Stop-Safely "Dossier de données introuvable : $sourceData"
}
if (-not $VerifyOnly -and (Test-Path -LiteralPath $newProgram)) {
    Stop-Safely "Le dossier de test existe déjà : $newProgram. Ne l’écrasez pas; demandez de l’aide."
}
if (-not $VerifyOnly -and (Test-Path -LiteralPath $testData)) {
    Stop-Safely "Le dossier de test existe déjà : $testData. Ne l’écrasez pas; demandez de l’aide."
}

$bundleHash = (Get-FileHash -LiteralPath $bundle -Algorithm SHA256).Hash.ToLowerInvariant()
if ($bundleHash -ne $expectedSha256) {
    Stop-Safely "Empreinte du paquet incorrecte ($bundleHash). Rien n’a été installé."
}

# La somme publiée ne remplace pas l'authentification Ed25519. Vérifier d'abord
# l'enveloppe avec la clé publique déjà approuvée par l'installation actuelle.
$trustedKeyCandidates = @(
    @(
        (Join-Path $oldProgram 'config\ovicloud_update_pub.pem'),
        (Join-Path $oldProgram '_internal\config\ovicloud_update_pub.pem')
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf }
)
if ($trustedKeyCandidates.Count -eq 0) {
    Stop-Safely 'Clé publique de mise à jour de confiance introuvable dans l’installation actuelle. Aucun fichier extrait.'
}
$trustedKeyHashes = @($trustedKeyCandidates | ForEach-Object {
    (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash
} | Select-Object -Unique)
if ($trustedKeyHashes.Count -ne 1) {
    Stop-Safely 'Les clés publiques présentes dans l’installation ne concordent pas. Aucun fichier extrait.'
}
$trustedKey = $trustedKeyCandidates[0]
if (-not (Get-Command 'py' -ErrorAction SilentlyContinue)) {
    Stop-Safely 'Python Launcher (py -3) introuvable. Rien n’a été extrait; demandez une méthode de vérification adaptée.'
}

$work = Join-Path $env:TEMP ('OviCloud-Recovery-' + [guid]::NewGuid().ToString('N'))
$outerDir = Join-Path $work 'outer'
$payloadDir = Join-Path $work 'payload'
$backupDir = Join-Path $work 'backup'
New-Item -ItemType Directory -Path $work, $outerDir, $payloadDir, $backupDir -Force | Out-Null
$verifierPath = Join-Path $work 'verify_signed_update.py'
$verifierSource = @'
import hashlib, json, sys, zipfile
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

bundle_path, key_path, expected_version = sys.argv[1:4]
manifest_name = 'ovicloud_update_manifest.json'
signature_name = 'ovicloud_update_signature.bin'
payload_name = 'ovicloud_update_payload.zip'
try:
    key = serialization.load_pem_public_key(open(key_path, 'rb').read())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError('La clé locale approuvée n’est pas Ed25519.')
    raw_key = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    with zipfile.ZipFile(bundle_path) as outer:
        infos = outer.infolist()
        expected_names = {manifest_name, signature_name, payload_name}
        if len(infos) != 3 or {i.filename for i in infos} != expected_names or any(i.is_dir() for i in infos):
            raise ValueError('Contenu inattendu dans l’enveloppe signée.')
        if any(i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in infos):
            raise ValueError('Compression non prise en charge dans l’enveloppe.')
        if outer.testzip() is not None:
            raise ValueError('Enveloppe ZIP endommagée.')
        raw = outer.read(manifest_name)
        signature = outer.read(signature_name)
        payload = outer.read(payload_name)
    manifest = json.loads(raw.decode('utf-8'))
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    required_fields = {'schema', 'key_id', 'version', 'payload_file', 'payload_size', 'payload_sha256'}
    key_id = 'OVC-UPD-' + hashlib.sha256(raw_key).hexdigest().upper()
    if raw != canonical or set(manifest) != required_fields:
        raise ValueError('Manifeste non canonique, incomplet ou inattendu.')
    if manifest['schema'] != 'OVICLOUD-UPDATE-BUNDLE-V1' or manifest['payload_file'] != payload_name:
        raise ValueError('Type de manifeste ou nom du payload non reconnu.')
    if manifest['key_id'] != key_id:
        raise ValueError('L’enveloppe n’a pas été signée par la clé de confiance locale.')
    if manifest['version'] != expected_version:
        raise ValueError('La version signée ne correspond pas à la version attendue.')
    if len(signature) != 64 or manifest['payload_size'] != len(payload):
        raise ValueError('Signature ou taille du payload incorrecte.')
    if manifest['payload_sha256'] != hashlib.sha256(payload).hexdigest():
        raise ValueError('Empreinte interne du payload incorrecte.')
    key.verify(signature, canonical)
    with zipfile.ZipFile(__import__('io').BytesIO(payload)) as inner:
        items = inner.infolist()
        if len(items) > 12000 or sum(i.file_size for i in items) > 512 * 1024 * 1024:
            raise ValueError('Payload trop volumineux.')
        names = set()
        for item in items:
            name = item.filename.replace('\\', '/')
            parts = name.rstrip('/').split('/')
            if name.startswith('/') or '\x00' in name or ':' in name or any(p in ('.', '..') or p.rstrip(' .') in ('.', '..') for p in parts):
                raise ValueError('Chemin dangereux détecté dans le payload.')
            clean = name.rstrip('/')
            if clean in names:
                raise ValueError('Élément ZIP dupliqué dans le payload.')
            names.add(clean)
        if inner.testzip() is not None:
            raise ValueError('Payload ZIP endommagé.')
        versions = [n for n in names if n.endswith('/_internal/VERSION.txt') or n == '_internal/VERSION.txt']
        if len(versions) != 1:
            raise ValueError('VERSION.txt interne absent ou ambigu.')
        version_path = versions[0]
        prefix = version_path[:-len('_internal/VERSION.txt')]
        root = prefix + '_internal/'
        required = {prefix + 'YelenNotes.exe', root + 'VERSION.txt', root + 'resources/templates/base.html'}
        if not required.issubset(names):
            raise ValueError('Payload Windows incomplet.')
        version = inner.read(version_path).decode('utf-8', errors='replace').strip()
        if version != expected_version:
            raise ValueError('VERSION.txt ne correspond pas à la version signée.')
        forbidden = {root + 'config/yelen_notes.ini', root + 'config/yelen_deployment_edition.json', root + 'config/yelen_license.ylic', root + 'config/ovicloud_update_private.pem'}
        if names & forbidden:
            raise ValueError('Le payload contient des données de configuration ou un secret interdit.')
except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError, zipfile.BadZipFile, InvalidSignature) as exc:
    print('VERIFICATION_REFUSEE:', str(exc), file=sys.stderr)
    sys.exit(2)
print('SIGNATURE_ED25519_OK', expected_version)
'@
[System.IO.File]::WriteAllText($verifierPath, $verifierSource, [System.Text.UTF8Encoding]::new($false))
Write-Host 'Vérification cryptographique Ed25519 avant toute extraction…'
$verifyOutput = & py -3 $verifierPath $bundle $trustedKey '1.8.38' 2>&1 | Out-String
if ($LASTEXITCODE -ne 0 -or $verifyOutput -notmatch 'SIGNATURE_ED25519_OK 1\.8\.38') {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
    Stop-Safely "Signature refusée ou vérificateur indisponible. Aucun fichier extrait. Détail : $verifyOutput"
}
Write-Host 'Signature Ed25519 et structure du paquet vérifiées.' -ForegroundColor Green
if ($VerifyOnly) {
    Remove-Item -LiteralPath $work -Recurse -Force
    Write-Host 'Vérification seule terminée : aucun ZIP extrait; installation et données inchangées.' -ForegroundColor Green
    return
}

$archive = Get-Item -LiteralPath (Join-Path (Join-Path $sourceData 'backups') $backupName) -ErrorAction SilentlyContinue
if (-not $archive -or $archive.PSIsContainer) {
    Stop-Safely "La sauvegarde précédemment vérifiée est introuvable : $backupName"
}

Write-Host 'Extraction temporaire du paquet authentifié…'
Expand-Archive -LiteralPath $bundle -DestinationPath $outerDir
$payloadZip = Join-Path $outerDir 'ovicloud_update_payload.zip'
if (-not (Test-Path -LiteralPath $payloadZip -PathType Leaf)) {
    Stop-Safely 'Le paquet ne contient pas le payload Windows attendu. Aucun fichier original n’a été modifié.'
}
Expand-Archive -LiteralPath $payloadZip -DestinationPath $payloadDir
$payloadRoot = Join-Path $payloadDir 'YELEN-NOTES'
if (-not (Test-Path -LiteralPath (Join-Path $payloadRoot 'YelenNotes.exe') -PathType Leaf)) {
    Stop-Safely 'YelenNotes.exe absent du payload. Aucun fichier original n’a été modifié.'
}
$versionFile = Join-Path $payloadRoot '_internal\VERSION.txt'
if (-not (Test-Path -LiteralPath $versionFile -PathType Leaf) -or
    (Get-Content -LiteralPath $versionFile -Raw).Trim() -ne '1.8.38') {
    Stop-Safely 'La version interne n’est pas v1.8.38. Aucun fichier original n’a été modifié.'
}
$migrationCandidates = @(
    (Join-Path $payloadRoot '_internal\migrations\versions\x4c5d6e7f8a9_pedagogical_visits.py'),
    (Join-Path $payloadRoot 'migrations\versions\x4c5d6e7f8a9_pedagogical_visits.py')
)
if (-not ($migrationCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })) {
    Stop-Safely 'La migration x4c5d6e7f8a9 est absente du payload. Aucun fichier original n’a été modifié.'
}

Write-Host 'Vérification de la sauvegarde pré-migration…'
Expand-Archive -LiteralPath $archive.FullName -DestinationPath $backupDir
$backupDb = Join-Path $backupDir 'database\ecole.db'
$manifestFile = Join-Path $backupDir 'manifest.json'
if (-not (Test-Path -LiteralPath $backupDb -PathType Leaf) -or
    -not (Test-Path -LiteralPath $manifestFile -PathType Leaf)) {
    Stop-Safely 'La sauvegarde ne contient pas la base et le manifeste attendus.'
}
$manifest = Get-Content -LiteralPath $manifestFile -Raw | ConvertFrom-Json
$backupHash = (Get-FileHash -LiteralPath $backupDb -Algorithm SHA256).Hash.ToLowerInvariant()
if ($backupHash -ne ([string]$manifest.db_sha256).ToLowerInvariant()) {
    Stop-Safely 'L’empreinte de la base de sauvegarde ne correspond pas au manifeste.'
}
$env:DB_CHECK_PATH = $backupDb
$integrity = (& py -3 -c "import os,sqlite3; c=sqlite3.connect(os.environ['DB_CHECK_PATH']); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()" 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $integrity -ne 'ok') {
    Stop-Safely "Contrôle SQLite refusé : $integrity"
}

Write-Host 'Préparation de copies de test (les dossiers originaux restent intacts)…'
New-Item -ItemType Directory -Path $newProgram, $testData -Force | Out-Null
Set-Acl -Path $newProgram -AclObject (Get-Acl -LiteralPath $oldProgram)
Set-Acl -Path $testData -AclObject (Get-Acl -LiteralPath $sourceData)
Get-ChildItem -LiteralPath $payloadRoot -Force | Copy-Item -Destination $newProgram -Recurse -Force
$newConfig = Join-Path $newProgram 'config'
New-Item -ItemType Directory -Path $newConfig -Force | Out-Null
$oldConfig = Join-Path $oldProgram 'config'
if (Test-Path -LiteralPath $oldConfig -PathType Container) {
    Get-ChildItem -LiteralPath $oldConfig -Force |
        Copy-Item -Destination $newConfig -Recurse -Force
}

$robocopyArgs = @($sourceData, $testData, '/E', '/COPY:DATS', '/DCOPY:DAT', '/R:1', '/W:1', '/XJ')
& robocopy @robocopyArgs | Out-Host
if ($LASTEXITCODE -ge 8) {
    Stop-Safely "Copie de test des données incomplète (code Robocopy $LASTEXITCODE). Les originaux n’ont pas été modifiés."
}
$testDb = Join-Path $testData 'database\ecole.db'
$testDatabaseDir = Split-Path -Parent $testDb
if (-not (Test-Path -LiteralPath $testDatabaseDir -PathType Container)) {
    New-Item -ItemType Directory -Path $testDatabaseDir -Force | Out-Null
}
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
foreach ($suffix in @('', '-wal', '-shm', '-journal')) {
    $candidate = "$testDb$suffix"
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
        Move-Item -LiteralPath $candidate -Destination "$candidate.before-recovery-$stamp"
    }
}
Copy-Item -LiteralPath $backupDb -Destination $testDb

$port = 5018
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Stop-Safely "Le port de test $port est déjà utilisé. Aucun programme n’a été lancé."
}
$exe = Join-Path $newProgram 'YelenNotes.exe'
$arguments = @('--mode', 'monoposte', '--port', "$port", '--data-dir', $testData, '--no-browser')
Write-Host "Démarrage de test v1.8.38 sur http://127.0.0.1:$port …"
$process = Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $newProgram -PassThru
$healthy = $false
$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline -and -not $healthy) {
    if ($process.HasExited) { break }
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$port/etat-sante" -TimeoutSec 2
        if ($response.StatusCode -eq 200 -and $response.Content -match '"ok"\s*:\s*true') { $healthy = $true }
    } catch { }
    if (-not $healthy) { Start-Sleep -Seconds 2; $process.Refresh() }
}
if ($healthy) {
    Write-Host 'SUCCÈS : le serveur de test répond. Ouvrez http://127.0.0.1:5018.' -ForegroundColor Green
    Write-Host "Programme de test : $newProgram"
    Write-Host "Données de test : $testData"
    Write-Host 'Ne saisissez pas encore de nouvelles données avant d’avoir vérifié les dossiers.'
} else {
    Write-Host 'Le test n’a pas démarré correctement. N’effacez aucun dossier et ne relancez pas le script.' -ForegroundColor Yellow
    Write-Host "Journal à examiner : $testData\logs\server_background.log"
    Write-Host "L’installation et les données originales restent dans $oldProgram et $sourceData."
}
