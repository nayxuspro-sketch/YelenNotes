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
        assert '--autostart --autostart-delay-seconds 10' in text
        assert ' -NoBrowser -Autostart' in text
        assert 'WScript.Sleep 10000' in text
        assert 'autostart.log' in text
        assert 'ERREUR lancement' in text
        # Do not pin the startup shortcut to removable USB media or network paths.
        assert "drive.DriveType <> 2" in text


def test_portable_monoposte_launcher_and_build_include_autostart_controls():
    launcher = (ROOT / "packaging" / "Lancer_Monoposte.bat").read_text(encoding="utf-8")
    build = (ROOT / "packaging" / "bootstrap_windows.ps1").read_text(encoding="utf-8")
    disable = (ROOT / "packaging" / "Desactiver_Demarrage_Automatique.vbs").read_text(encoding="utf-8")

    assert "wscript.exe //B //NoLogo" in launcher
    assert "Lancer_Monoposte.vbs" in launcher
    assert '[switch]$NoBrowser' in build
    assert '[switch]$Autostart' in build
    assert '$RunArgs += "--no-browser"' in build
    assert '$RunArgs += @("--autostart", "--autostart-delay-seconds", "10")' in build
    assert 'Desactiver_Demarrage_Automatique.vbs' in build
    assert 'OviCloud Notes.lnk' in disable
    assert 'DeleteFile startupLink' in disable


def test_multiposte_launcher_configures_the_shared_startup_entry_for_network_mode():
    vbs = (ROOT / "packaging" / "Lancer_Multiposte_Reseau.vbs").read_text(encoding="utf-8")
    bat = (ROOT / "packaging" / "Lancer_Multiposte_Reseau.bat").read_text(encoding="utf-8")
    monoposte = (ROOT / "packaging" / "Lancer_Monoposte.vbs").read_text(encoding="utf-8")
    build = (ROOT / "packaging" / "bootstrap_windows.ps1").read_text(encoding="utf-8")

    assert 'SpecialFolders("Startup")' in vbs
    assert 'OviCloud Notes.lnk' in vbs
    assert 'drive.DriveType <> 2' in vbs
    assert 'serverArgs = " --mode multiposte"' in vbs
    assert 'WScript.Sleep 10000' in vbs
    assert 'autostart.log' in vbs
    assert 'ERREUR lancement' in vbs
    assert '--no-browser' in vbs
    assert '--autostart --autostart-delay-seconds 10' in vbs
    assert ' -NoBrowser -Autostart' in vbs
    assert "wscript.exe //B //NoLogo" in bat
    assert "Lancer_Multiposte_Reseau.vbs" in bat
    assert 'OviCloud Notes.lnk' in monoposte
    assert 'Lancer_Multiposte_Reseau.vbs' in build
    assert 'Lancer_Multiposte_Reseau.bat' in build


def test_user_guides_explain_logon_startup_and_how_to_disable_it():
    readme = (ROOT / "README.txt").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "GUIDE_INSTALLATION_DEPLOIEMENT_FR.md").read_text(encoding="utf-8")
    assert "http://127.0.0.1:5000/" in readme
    assert "Desactiver_Demarrage_Automatique.vbs" in readme
    assert "session Windows" in guide
    assert "Desactiver_Demarrage_Automatique.vbs" in guide
    assert "Multiposte_Reseau.bat" in readme
    assert "dernier lanceur" in readme
    assert "pare-feu" in guide
