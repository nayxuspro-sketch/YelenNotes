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

If isAutostart Then
    LogStartup "Ouverture de session Windows detectee; attente de 10 secondes avant le lancement."
    WScript.Sleep 10000
End If

' Un seul mode est inscrit dans le démarrage Windows : le dernier lanceur
' (Monoposte ou Multiposte) utilisé choisit le mode de la prochaine session.
' L'installation automatique est réservée aux disques locaux fixes.
EnsureAutostartShortcut

serverArgs = " --mode multiposte"
If isAutostart Then serverArgs = serverArgs & " --no-browser --autostart --autostart-delay-seconds 10"

If fso.FileExists(exePath) Then
    RunHidden Chr(34) & exePath & Chr(34) & serverArgs, "Executable " & exePath
ElseIf fso.FileExists(pywPath) Then
    RunHidden Chr(34) & pywPath & Chr(34) & " " & Chr(34) & rootDir & "\run.py" & Chr(34) & serverArgs, "Python " & pywPath
ElseIf fso.FileExists(rootDir & "\packaging\bootstrap_windows.ps1") Then
    psCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File " & _
            Chr(34) & rootDir & "\packaging\bootstrap_windows.ps1" & Chr(34) & _
            " -Action run -Mode multiposte -NoPause"
    If isAutostart Then psCmd = psCmd & " -NoBrowser -Autostart"
    RunHidden psCmd, "Lanceur PowerShell"
Else
    LogStartup "ERREUR : YelenNotes.exe, Python embarque et lanceur de secours sont introuvables dans " & rootDir
End If

Sub RunHidden(commandLine, description)
    On Error Resume Next
    Err.Clear
    sh.Run commandLine, 0, False
    If Err.Number <> 0 Then
        LogStartup "ERREUR lancement " & description & " (" & Err.Number & "): " & Err.Description
    Else
        Dim launchContext
        If isAutostart Then
            launchContext = "autodemarrage"
        Else
            launchContext = "lancement manuel"
        End If
        LogStartup "Commande envoyee via " & description & "; mode multiposte, " & launchContext & "."
    End If
    Err.Clear
    On Error GoTo 0
End Sub

Sub LogStartup(message)
    On Error Resume Next
    Dim logRoot, fsoLog, logDir, logFile, stream
    logRoot = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%")
    If Len(logRoot) = 0 Or InStr(logRoot, "%LOCALAPPDATA%") > 0 Then Exit Sub
    Set fsoLog = CreateObject("Scripting.FileSystemObject")
    logDir = logRoot & "\YelenNotes\logs"
    If Not fsoLog.FolderExists(logRoot & "\YelenNotes") Then fsoLog.CreateFolder logRoot & "\YelenNotes"
    If Not fsoLog.FolderExists(logDir) Then fsoLog.CreateFolder logDir
    logFile = logDir & "\autostart.log"
    Set stream = fsoLog.OpenTextFile(logFile, 8, True, -1)
    stream.WriteLine CStr(Now) & " | " & message
    stream.Close
    Err.Clear
    On Error GoTo 0
End Sub

Sub EnsureAutostartShortcut()
    On Error Resume Next
    Dim drive, startupDir, shortcut, startupScript
    Set drive = fso.GetDrive(fso.GetDriveName(rootDir))
    If Err.Number <> 0 Then
        Dim driveError
        driveError = CStr(Err.Number) & ": " & Err.Description
        Err.Clear
        LogStartup "ERREUR identification du disque d'installation : " & driveError
        Exit Sub
    End If
    If drive.DriveType <> 2 Then
        LogStartup "Demarrage automatique non inscrit : l'installation n'est pas sur un disque local fixe."
        Exit Sub
    End If

    startupScript = WScript.ScriptFullName
    startupDir = sh.SpecialFolders("Startup")
    Set shortcut = sh.CreateShortcut(startupDir & "\OviCloud Notes.lnk")
    shortcut.TargetPath = sh.ExpandEnvironmentStrings("%SystemRoot%\System32\wscript.exe")
    shortcut.Arguments = "//B //NoLogo " & Chr(34) & startupScript & Chr(34) & " --autostart"
    shortcut.WorkingDirectory = rootDir
    shortcut.Description = "Démarre le serveur Multiposte Réseau OviCloud Notes à l'ouverture de session Windows."
    If fso.FileExists(exePath) Then shortcut.IconLocation = exePath & ",0"
    shortcut.Save
    If Err.Number <> 0 Then
        LogStartup "ERREUR creation du raccourci de demarrage (" & Err.Number & "): " & Err.Description
    Else
        LogStartup "Raccourci de demarrage configure : " & startupScript
    End If
    Err.Clear
    On Error GoTo 0
End Sub
