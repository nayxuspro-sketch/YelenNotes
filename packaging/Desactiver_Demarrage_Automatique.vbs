' ============================================================================
' OVICLOUD NOTES — Désactive le démarrage automatique pour l'utilisateur courant
' ============================================================================
Option Explicit

Dim fso, sh, startupLink
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
startupLink = sh.SpecialFolders("Startup") & "\OviCloud Notes.lnk"

On Error Resume Next
If fso.FileExists(startupLink) Then fso.DeleteFile startupLink, True
On Error GoTo 0
