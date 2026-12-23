"""Résumé local et sans secrets de l'état du serveur et de son démarrage Windows."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Mapping

_READY_DURATION_RE = re.compile(r"Serveur prêt après\s+(\d+(?:[.,]\d+)?)\s*s\b", re.IGNORECASE)
_STARTUP_LINK_RELATIVE = Path("Microsoft") / "Windows" / "Start Menu" / "Programs" / "Startup" / "OviCloud Notes.lnk"


def record_autostart_event(message: str, *, local_app_data: str | Path | None = None) -> bool:
    """Ajoute un événement de démarrage contrôlé au journal utilisateur, sans données scolaires."""
    root = Path(local_app_data or os.environ.get("LOCALAPPDATA", "")).expanduser()
    if not str(root) or str(root) == ".":
        return False
    log_path = root / "YelenNotes" / "logs" / "autostart.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with log_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"{timestamp} | {message}\n")
        return True
    except OSError:
        return False


def _last_log_line(path: Path) -> str:
    """Lit uniquement la fin du journal pour éviter de charger un fichier devenu volumineux."""
    try:
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - 8192), os.SEEK_SET)
            # Les VBS utilisent parfois le mode Unicode UTF-16LE de FileSystemObject,
            # tandis que Python écrit en UTF-8 dans le même journal. Retirer les NUL
            # intercalés préserve les mots-clés ASCII pour les deux formats.
            lines = stream.read().decode("utf-8", errors="replace").replace("\x00", "").splitlines()
        return lines[-1].strip() if lines else ""
    except OSError:
        return ""


def get_autostart_diagnostics(
    *,
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> dict[str, object]:
    """Retourne un état prudent de l'autodémarrage; ne divulgue ni chemin ni ligne brute du log."""
    env = environ if environ is not None else os.environ
    is_windows = (platform if platform is not None else os.name) == "nt"
    result: dict[str, object] = {
        "applicable": is_windows,
        "shortcut_present": False,
        "state": "not_applicable" if not is_windows else "unknown",
        "label": "Windows uniquement" if not is_windows else "État inconnu",
        "level": "secondary" if not is_windows else "warning",
        "detail": (
            "Le raccourci de démarrage Windows ne s'applique pas à cet environnement."
            if not is_windows
            else "Les informations de démarrage Windows ne sont pas accessibles pour cette session."
        ),
        "startup_seconds": None,
        "last_event_at": None,
    }
    if not is_windows:
        return result

    appdata = str(env.get("APPDATA", "")).strip()
    local_app_data = str(env.get("LOCALAPPDATA", "")).strip()
    if not appdata or not local_app_data:
        return result

    shortcut_path = Path(appdata).expanduser() / _STARTUP_LINK_RELATIVE
    log_path = Path(local_app_data).expanduser() / "YelenNotes" / "logs" / "autostart.log"
    shortcut_present = shortcut_path.is_file()
    last_line = _last_log_line(log_path)
    try:
        last_event_at = datetime.fromtimestamp(log_path.stat().st_mtime).astimezone().strftime("%d/%m/%Y %H:%M:%S")
    except OSError:
        last_event_at = None

    result["shortcut_present"] = shortcut_present
    result["last_event_at"] = last_event_at
    if "ERREUR" in last_line.upper():
        result.update(
            state="error",
            label="Échec détecté",
            level="danger",
            detail="Le dernier événement du lanceur signale une erreur; consultez le journal local de démarrage.",
        )
    elif not shortcut_present:
        result.update(
            state="missing",
            label="Raccourci absent",
            level="warning",
            detail="Lancez une fois le fichier Monoposte ou Multiposte depuis le disque local fixe du serveur.",
        )
    else:
        duration_match = _READY_DURATION_RE.search(last_line)
        if duration_match:
            try:
                startup_seconds = float(duration_match.group(1).replace(",", "."))
            except ValueError:
                startup_seconds = None
            result.update(
                state="ready",
                label="Serveur prêt au dernier démarrage",
                level="success",
                detail=(
                    f"Disponibilité confirmée après {startup_seconds:.1f} s depuis l'ouverture de session."
                    if startup_seconds is not None
                    else "Disponibilité confirmée par le dernier contrôle local."
                ),
                startup_seconds=startup_seconds,
            )
        elif "SERVEUR DÉJÀ ACTIF" in last_line.upper():
            result.update(
                state="already_running",
                label="Serveur déjà actif",
                level="success",
                detail="Le contrôle automatique a trouvé une réponse du serveur déjà lancé.",
            )
        elif "COMMANDE ENVOY" in last_line.upper():
            result.update(
                state="dispatched",
                label="Lancement demandé, réponse à confirmer",
                level="warning",
                detail="Le lanceur a démarré le processus; aucune mesure de disponibilité n'est encore enregistrée.",
            )
        elif shortcut_present:
            result.update(
                state="configured",
                label="Raccourci présent",
                level="info",
                detail="Le raccourci est installé; aucune mesure de démarrage n'est encore enregistrée.",
            )
        else:
            result.update(
                state="missing",
                label="Raccourci absent",
                level="warning",
                detail="Lancez une fois le fichier Monoposte ou Multiposte depuis le disque local fixe du serveur.",
            )
    return result
