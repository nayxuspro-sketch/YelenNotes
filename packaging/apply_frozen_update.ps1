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
    throw 'Stage directory must be a sibling of the installation for a safe replacement.'
}
if (-not (Test-Path -LiteralPath (Join-Path $StageDirectory 'YelenNotes.exe') -PathType Leaf)) {
    throw 'Executable is missing from the staged directory.'
}

$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$rollbackDirectory = "$ProgramRoot.rollback.$stamp"
$failedDirectory = "$ProgramRoot.failed.$stamp"
$oldExe = Join-Path $ProgramRoot 'YelenNotes.exe'
$stopArguments = "--stop --mode $Mode --port $Port --data-dir `"$DataDirectory`" --no-browser"
$startArguments = "--mode $Mode --port $Port --data-dir `"$DataDirectory`" --no-browser"
$newRootMoved = $false
$oldRootMoved = $false
$serverStopped = $false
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
            throw 'Server did not stop within the timeout; installation is unchanged.'
        }
    }
    if (-not (Get-Process -Id $ServerPid -ErrorAction SilentlyContinue)) {
        $serverStopped = $true
    } else {
        throw 'Server process is still running; installation is unchanged.'
    }
    $otherInstances = Get-CimInstance Win32_Process -Filter "Name = 'YelenNotes.exe'" -ErrorAction Stop |
        Where-Object {
            $_.ProcessId -ne $ServerPid -and $_.ExecutablePath -and
            [string]::Equals($_.ExecutablePath, (Join-Path $ProgramRoot 'YelenNotes.exe'), [StringComparison]::OrdinalIgnoreCase)
        }
    if ($otherInstances) {
        throw 'Another instance uses this installation folder; update cancelled before any file swap.'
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
        throw 'The new version did not pass its health check.'
    }

    # Conserver le dossier précédent pour une reprise manuelle; ne pas le supprimer automatiquement.
    Set-Content -LiteralPath $statusFile -Value "SUCCESS: v$((Get-Content -LiteralPath (Join-Path $ProgramRoot '_internal/VERSION.txt') -ErrorAction SilentlyContinue | Select-Object -First 1)); previous installation: $rollbackDirectory; $(Get-Date -Format o)" -Encoding UTF8
} catch {
    $failureMessage = $_.Exception.Message
    $recoveryMessage = 'No directory swap was made.'
    try {
        if ($newProcess -and -not $newProcess.HasExited) {
            Stop-Process -Id $newProcess.Id -Force -ErrorAction SilentlyContinue
            Wait-Process -Id $newProcess.Id -Timeout 10 -ErrorAction SilentlyContinue
        }
        if ($newRootMoved -and (Test-Path -LiteralPath $ProgramRoot)) {
            Move-Item -LiteralPath $ProgramRoot -Destination $failedDirectory
        }
        if ($oldRootMoved -and (Test-Path -LiteralPath $rollbackDirectory)) {
            Move-Item -LiteralPath $rollbackDirectory -Destination $ProgramRoot
            $restoredExe = Join-Path $ProgramRoot 'YelenNotes.exe'
            if (Test-Path -LiteralPath $restoredExe -PathType Leaf) {
                Start-Process -FilePath $restoredExe -ArgumentList $startArguments -WorkingDirectory $ProgramRoot -WindowStyle Hidden
                $recoveryMessage = "Previous installation restored and restarted from $ProgramRoot."
            }
        } elseif ($serverStopped -and (Test-Path -LiteralPath $oldExe -PathType Leaf)) {
            Start-Process -FilePath $oldExe -ArgumentList $startArguments -WorkingDirectory $ProgramRoot -WindowStyle Hidden
            $recoveryMessage = 'No file swap occurred; previous application restarted.'
        }
    } catch {
        $recoveryMessage = "RECOVERY ERROR: $($_.Exception.Message)"
    }
    try {
        Set-Content -LiteralPath $statusFile -Value "FAILURE: $failureMessage; $recoveryMessage; $(Get-Date -Format o)" -Encoding UTF8
    } catch { }
    throw $failureMessage
} finally {
    # Le script a été copié hors du dossier applicatif par l'orchestrateur.
    if ($PSCommandPath -and (Test-Path -LiteralPath $PSCommandPath)) {
        Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
    }
}
