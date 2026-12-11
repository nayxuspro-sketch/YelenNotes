from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_monoposte_launchers_install_current_user_autostart_without_admin():
    launchers = [
        ROOT / "1_Lancer_Yelen_Notes.vbs",
        ROOT / "packaging" / "Lancer_Monoposte.vbs",
    ]
    for launcher in launchers:
        text = launcher.read_text(encoding="utf-8")
        assert 'SpecialFolders("Startup")' in text
        assert 'OviCloud Notes.lnk' in text
        assert 'shortcut.TargetPath' in text
        assert '"--autostart"' in text
        assert '--no-browser' in text
        # Do not pin the startup shortcut to removable USB media or network paths.
        assert "drive.DriveType <> 2" in text


def test_portable_monoposte_launcher_and_build_include_autostart_controls():
    launcher = (ROOT / "packaging" / "Lancer_Monoposte.bat").read_text(encoding="utf-8")
    build = (ROOT / "packaging" / "bootstrap_windows.ps1").read_text(encoding="utf-8")
    disable = (ROOT / "packaging" / "Desactiver_Demarrage_Automatique.vbs").read_text(encoding="utf-8")

    assert "wscript.exe //B //NoLogo" in launcher
    assert "Lancer_Monoposte.vbs" in launcher
    assert '[switch]$NoBrowser' in build
    assert '$RunArgs += "--no-browser"' in build
    assert 'Desactiver_Demarrage_Automatique.vbs' in build
    assert 'OviCloud Notes.lnk' in disable
    assert 'DeleteFile startupLink' in disable


def test_user_guides_explain_logon_startup_and_how_to_disable_it():
    readme = (ROOT / "README.txt").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "GUIDE_INSTALLATION_DEPLOIEMENT_FR.md").read_text(encoding="utf-8")
    assert "http://127.0.0.1:5000/" in readme
    assert "Desactiver_Demarrage_Automatique.vbs" in readme
    assert "session Windows" in guide
    assert "Desactiver_Demarrage_Automatique.vbs" in guide
