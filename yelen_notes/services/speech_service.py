"""Synthèse vocale locale pour les résumés de bulletins OviCloud Notes."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


MAX_BULLETIN_AUDIO_CHARS = 1500


class SpeechSynthesisError(RuntimeError):
    """La synthèse vocale locale n'est pas disponible ou a échoué."""


def synthesize_french_bulletin_audio(text: str) -> bytes:
    """Génère un WAV en mémoire avec une voix française locale Windows; ne conserve aucun audio.

    Le texte et le chemin temporaire sont transmis à PowerShell encodés en Base64 afin qu'ils
    ne puissent pas injecter de code dans la commande. Les fichiers de travail sont supprimés
    à la fin de la requête.
    """
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Le résumé audio ne peut pas être vide.")
    if len(clean_text) > MAX_BULLETIN_AUDIO_CHARS:
        raise ValueError(f"Le résumé audio est limité à {MAX_BULLETIN_AUDIO_CHARS} caractères.")
    if os.name != "nt":
        raise SpeechSynthesisError("La synthèse audio locale est disponible dans le build Windows.")

    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        raise SpeechSynthesisError("Windows PowerShell est introuvable sur ce poste.")

    encoded_text = base64.b64encode(clean_text.encode("utf-8")).decode("ascii")
    with tempfile.TemporaryDirectory(prefix="ovicloud-audio-") as temp_dir:
        output_path = Path(temp_dir) / "bulletin.wav"
        encoded_path = base64.b64encode(str(output_path).encode("utf-8")).decode("ascii")
        script = f"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$text = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded_text}'))
$outputPath = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded_path}'))
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {{
    $voice = $synth.GetInstalledVoices() | Where-Object {{ $_.Enabled -and $_.VoiceInfo.Culture.Name -match '^fr(-|$)' }} | Select-Object -First 1
    if ($null -eq $voice) {{
        [Console]::Error.WriteLine('OVICLOUD_FRENCH_VOICE_UNAVAILABLE')
        exit 3
    }}
    $synth.SelectVoice($voice.VoiceInfo.Name)
    $synth.SetOutputToWaveFile($outputPath)
    $synth.Speak($text)
}} finally {{
    $synth.Dispose()
}}
"""
        try:
            result = subprocess.run(
                [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-STA", "-Command", "-"],
                input=script,
                text=True,
                encoding="ascii",
                capture_output=True,
                timeout=45,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SpeechSynthesisError("La synthèse vocale locale n'a pas abouti.") from exc

        if result.returncode != 0:
            if "OVICLOUD_FRENCH_VOICE_UNAVAILABLE" in result.stderr:
                raise SpeechSynthesisError(
                    "Aucune voix française locale n'est installée. Ajoutez une voix française dans les paramètres vocaux de Windows."
                )
            raise SpeechSynthesisError("La synthèse vocale locale a échoué sur ce poste.")
        if not output_path.is_file():
            raise SpeechSynthesisError("Windows n'a pas généré le fichier audio attendu.")
        audio = output_path.read_bytes()
        if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise SpeechSynthesisError("Le fichier audio généré est illisible.")
        if len(audio) > 25 * 1024 * 1024:
            raise SpeechSynthesisError("Le fichier audio dépasse la taille autorisée.")
        return audio
