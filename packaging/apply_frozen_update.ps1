param(
    [Parameter(Mandatory = $true)][string]$ProgramRoot,
    [Parameter(Mandatory = $true)][string]$StageDirectory,
    [Parameter(Mandatory = $true)][string]$DataDirectory,
    [Parameter(Mandatory = $true)][int]$ServerPid,
    [Parameter(Mandatory = $true)][ValidateSet('monoposte', 'multiposte')][string]$Mode,
    [Parameter(Mandatory = $true)][ValidateRange(1, 65535)][int]$Port
)

$ErrorActionPreference = 'Stop'
$ProgramRoot = [IO.Path]::GetFullPath($ProgramRoot).TrimEnd('\')
$StageDirectory = [IO.Path]::GetFullPath($StageDirectory).TrimEnd('\')
$DataDirectory = [IO.Path]::GetFullPath($DataDirectory)
$programParent = [IO.Path]::GetDirectoryName($ProgramRoot)
$stageParent = [IO.Path]::GetDirectoryName($StageDirectory)
if (-not [string]::Equals($programParent, $stageParent, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Le dossier préparé doit être voisin de l’installation pour permettre le remplacement sûr.'
}
if (-not (Test-Path -LiteralPath (Join-Path $StageDirectory 'YelenNotes.exe') -PathType Leaf)) {
    throw 'Exécutable absent du dossier préparé.'
}

$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$rollbackDirectory = "$ProgramRoot.rollback.$stamp"
$failedDirectory = "$ProgramRoot.failed.$stamp"
$oldExe = Join-Path $ProgramRoot 'YelenNotes.exe'
$stopArguments = "--stop --mode $Mode --port $Port --data-dir `"$DataDirectory`" --no-browser"
$startArguments = "--mode $Mode --port $Port --data-dir `"$DataDirectory`" --no-browser"
$newRootMoved = $false
$oldRootMoved = $false
$newProcess = $null
$statusFile = Join-Path $DataDirectory 'last_frozen_update_status.txt'
Set-Content -LiteralPath $statusFile -Value "En cours : $(Get-Date -Format o)" -Encoding UTF8

try {
    # Le nouvel exécutable demande au serveur de s'arrêter via son mécanisme CLI existant.
    Start-Process -FilePath $oldExe -ArgumentList $stopArguments -WindowStyle Hidden -Wait
    try {
        Wait-Process -Id $ServerPid -Timeout 30 -ErrorAction Stop
    } catch {
        if (Get-Process -Id $ServerPid -ErrorAction SilentlyContinue) {
            throw 'Le serveur n’a pas terminé dans le délai prévu; installation inchangée.'
        }
    }
    $otherInstances = Get-CimInstance Win32_Process -Filter "Name = 'YelenNotes.exe'" -ErrorAction Stop |
        Where-Object {
            $_.ProcessId -ne $ServerPid -and $_.ExecutablePath -and
            [string]::Equals($_.ExecutablePath, (Join-Path $ProgramRoot 'YelenNotes.exe'), [StringComparison]::OrdinalIgnoreCase)
        }
    if ($otherInstances) {
        throw 'Une autre instance utilise ce dossier; arrêt de la mise à jour sans modifier l’installation.'
    }

    Move-Item -LiteralPath $ProgramRoot -Destination $rollbackDirectory
    $oldRootMoved = $true
    try {
        Move-Item -LiteralPath $StageDirectory -Destination $ProgramRoot
        $newRootMoved = $true
    } catch {
        Move-Item -LiteralPath $rollbackDirectory -Destination $ProgramRoot
        $oldRootMoved = $false
        throw
    }

    $newExe = Join-Path $ProgramRoot 'YelenNotes.exe'
    $newProcess = Start-Process -FilePath $newExe -ArgumentList $startArguments -WorkingDirectory $ProgramRoot -PassThru -WindowStyle Hidden
    $healthy = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($newProcess.HasExited) { break }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/etat-sante" -TimeoutSec 1
            if ($response.StatusCode -eq 200 -and $response.Content -match '"ok"\s*:\s*true') {
                $healthy = $true
                break
            }
        } catch { }
        Start-Sleep -Milliseconds 500
        try { $newProcess.Refresh() } catch { }
    }
    if (-not $healthy) {
        throw 'La nouvelle version n’a pas confirmé son état de santé.'
    }

    # Conserver le dossier précédent pour une reprise manuelle; ne pas le supprimer automatiquement.
    Set-Content -LiteralPath $statusFile -Value "Réussite : v$((Get-Content -LiteralPath (Join-Path $ProgramRoot '_internal/VERSION.txt') -ErrorAction SilentlyContinue | Select-Object -First 1)) — sauvegarde programme : $rollbackDirectory — $(Get-Date -Format o)" -Encoding UTF8
} catch {
    $failureMessage = $_.Exception.Message
    if ($newProcess -and -not $newProcess.HasExited) {
        try { Stop-Process -Id $newProcess.Id -Force -ErrorAction SilentlyContinue } catch { }
        try { Wait-Process -Id $newProcess.Id -Timeout 10 -ErrorAction SilentlyContinue } catch { }
    }
    if ($newRootMoved -and (Test-Path -LiteralPath $ProgramRoot)) {
        try { Move-Item -LiteralPath $ProgramRoot -Destination $failedDirectory } catch { }
    }
    if ($oldRootMoved -and (Test-Path -LiteralPath $rollbackDirectory)) {
        Move-Item -LiteralPath $rollbackDirectory -Destination $ProgramRoot
        $restoredExe = Join-Path $ProgramRoot 'YelenNotes.exe'
        if (Test-Path -LiteralPath $restoredExe -PathType Leaf) {
            Start-Process -FilePath $restoredExe -ArgumentList $startArguments -WorkingDirectory $ProgramRoot -WindowStyle Hidden
        }
    }
    throw
} finally {
    # Le script a été copié hors du dossier applicatif par l'orchestrateur.
    if ($PSCommandPath -and (Test-Path -LiteralPath $PSCommandPath)) {
        Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
    }
}
