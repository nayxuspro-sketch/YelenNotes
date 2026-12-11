<#
.SYNOPSIS
  Build, teste, signe une seule fois et (en option) publie le paquet de mise à jour OviCloud Notes.
.DESCRIPTION
  À exécuter sous Windows depuis un checkout propre de main après validation/revue.
  Le ZIP signé produit est à la fois l'asset GitHub pour le canal en ligne et le fichier à
  copier sur USB pour le canal manuel. La clé privée reste sur le poste de publication.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^v\d+\.\d+\.\d+$')][string]$Tag,
    [Parameter(Mandatory = $true)][string]$PrivateKey,
    [string]$ReleaseNotesFile,
    [string]$OutputDirectory = (Join-Path $env:USERPROFILE 'OviCloudNotes-Releases'),
    [switch]$PublishOnline
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $Root
$RepoPath = (Resolve-Path $Root).Path.TrimEnd('\') + '\'
$PrivateKeyPath = (Resolve-Path $PrivateKey).Path
if ($PrivateKeyPath.StartsWith($RepoPath, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'La clé privée doit rester hors du checkout Git.'
}
if (-not (Test-Path -LiteralPath $PrivateKeyPath -PathType Leaf)) {
    throw 'Fichier de clé privée introuvable.'
}

$Branch = (& git -C $Root branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or $Branch -ne 'main') {
    throw "La publication est autorisée uniquement depuis main (branche actuelle : $Branch)."
}
$Dirty = & git -C $Root status --porcelain
if ($LASTEXITCODE -ne 0 -or $Dirty) {
    throw 'Le checkout Git doit être propre avant le build de publication.'
}
$Commit = (& git -C $Root rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Impossible d’identifier le commit à publier.' }
$Version = (Get-Content -LiteralPath (Join-Path $Root 'VERSION.txt') -Raw).Trim()
$ExpectedTag = "v$Version"
if ($Tag -ne $ExpectedTag) {
    throw "Le tag $Tag ne correspond pas à VERSION.txt ($ExpectedTag)."
}
$PublicKey = Join-Path $Root 'config\ovicloud_update_pub.pem'
if (-not (Test-Path -LiteralPath $PublicKey -PathType Leaf)) {
    throw 'Clé publique de confiance absente. Provisionnez et vérifiez-la avant de compiler.'
}

if ($PublishOnline) {
    if (-not $ReleaseNotesFile -or -not (Test-Path -LiteralPath $ReleaseNotesFile -PathType Leaf)) {
        throw 'La publication en ligne exige -ReleaseNotesFile.'
    }
    & gh auth status
    if ($LASTEXITCODE -ne 0) { throw 'Authentification GitHub CLI requise pour publier la release.' }
    $ReleaseListJson = & gh release list --repo nayxuspro-sketch/YelenNotes --limit 1000 --json tagName
    if ($LASTEXITCODE -ne 0) { throw 'Impossible de vérifier les releases GitHub existantes.' }
    $ExistingTags = @()
    if ($ReleaseListJson) {
        $ExistingTags = @($ReleaseListJson | ConvertFrom-Json | ForEach-Object { $_.tagName })
    }
    if ($ExistingTags -contains $Tag) {
        throw "La release $Tag existe déjà; aucune republication/écrasement automatique."
    }
}

New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$OutputDirectory = (Resolve-Path $OutputDirectory).Path
if ($OutputDirectory.StartsWith($RepoPath, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Les livrables de release doivent rester hors du checkout Git.'
}
$Payload = Join-Path $OutputDirectory "ovicloud-payload-$Version.zip"
$SignedBundle = Join-Path $OutputDirectory "ovicloud-update-$Tag.zip"
if ((Test-Path -LiteralPath $Payload) -or (Test-Path -LiteralPath $SignedBundle)) {
    throw 'Un livrable existe déjà dans le dossier de sortie. Choisissez un nouveau dossier pour éviter tout écrasement.'
}

$Bootstrap = Join-Path $Root 'packaging\bootstrap_windows.ps1'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Bootstrap -Action build -NoPause
if ($LASTEXITCODE -ne 0) { throw 'Le build PyInstaller ONEDIR a échoué.' }

$Python = Join-Path $Root '.venv_build\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Python du build introuvable après le bootstrap.' }
& $Python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Les tests doivent tous passer avant la signature.' }

$Dist = Join-Path $Root 'dist\YELEN-NOTES'
& $Python (Join-Path $Root 'tools\build_frozen_update_zip.py') $Dist $Payload
if ($LASTEXITCODE -ne 0) { throw 'Création/validation du payload ONEDIR échouée.' }
& $Python (Join-Path $Root 'tools\sign_update_bundle.py') $Payload $SignedBundle --private-key $PrivateKeyPath
if ($LASTEXITCODE -ne 0) { throw 'Signature Ed25519 échouée; aucun asset ne sera publié.' }

Write-Host "Paquet signé unique : $SignedBundle" -ForegroundColor Green
Write-Host 'Utilisez exactement ce fichier pour l’import manuel et comme asset de release en ligne.' -ForegroundColor Green
if ($PublishOnline) {
    & gh release create $Tag $SignedBundle --repo nayxuspro-sketch/YelenNotes --target $Commit --title "OviCloud Notes $Tag" --notes-file $ReleaseNotesFile
    if ($LASTEXITCODE -ne 0) { throw 'Publication GitHub échouée. Le paquet signé local reste disponible.' }
    Write-Host "Release publiée : https://github.com/nayxuspro-sketch/YelenNotes/releases/tag/$Tag" -ForegroundColor Green
}
