' ============================================================================
' OVICLOUD NOTES — Lancement Multiposte Réseau + démarrage avec Windows
' ============================================================================
Option Explicit

Dim fso, sh, rootDir, exePath, pywPath, psCmd, serverArgs, isAutostart
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = rootDir
exePath = rootDir & "\YelenNotes.exe"
pywPath = rootDir & "\.venv\Scripts\pythonw.exe"

isAutostart = False
If WScript.Arguments.Count > 0 Then
    isAutostart = (LCase(WScript.Arguments(0)) = "--autostart")
End If

' Un seul mode est inscrit dans le démarrage Windows : le dernier lanceur
' (Monoposte ou Multiposte) utilisé choisit le mode de la prochaine session.
' L'installation automatique est réservée aux disques locaux fixes.
EnsureAutostartShortcut

serverArgs = " --mode multiposte"
If isAutostart Then serverArgs = serverArgs & " --no-browser"

If fso.FileExists(exePath) Then
    sh.Run Chr(34) & exePath & Chr(34) & serverArgs, 0, False
ElseIf fso.FileExists(pywPath) Then
    sh.Run Chr(34) & pywPath & Chr(34) & " " & Chr(34) & rootDir & "\run.py" & Chr(34) & serverArgs, 0, False
Else
    psCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File " & _
            Chr(34) & rootDir & "\packaging\bootstrap_windows.ps1" & Chr(34) & _
            " -Action run -Mode multiposte -NoPause"
    If isAutostart Then psCmd = psCmd & " -NoBrowser"
    sh.Run psCmd, 0, False
End If

Sub EnsureAutostartShortcut()
    On Error Resume Next
    Dim drive, startupDir, shortcut, startupScript
    Set drive = fso.GetDrive(fso.GetDriveName(rootDir))
    If Err.Number <> 0 Then
        Err.Clear
        Exit Sub
    End If
    If drive.DriveType <> 2 Then Exit Sub

    startupScript = WScript.ScriptFullName
    startupDir = sh.SpecialFolders("Startup")
    Set shortcut = sh.CreateShortcut(startupDir & "\OviCloud Notes.lnk")
    shortcut.TargetPath = sh.ExpandEnvironmentStrings("%SystemRoot%\System32\wscript.exe")
    shortcut.Arguments = "//B //NoLogo " & Chr(34) & startupScript & Chr(34) & " --autostart"
    shortcut.WorkingDirectory = rootDir
    shortcut.Description = "Démarre le serveur Multiposte Réseau OviCloud Notes à l'ouverture de session Windows."
    If fso.FileExists(exePath) Then shortcut.IconLocation = exePath & ",0"
    shortcut.Save
    Err.Clear
    On Error GoTo 0
End Sub
