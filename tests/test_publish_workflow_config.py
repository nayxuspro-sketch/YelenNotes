from pathlib import Path


def test_signed_release_workflow_is_manual_main_only_and_uses_protected_environment():
    workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish-update.yml"
    content = workflow.read_text(encoding="utf-8")

    assert "workflow_dispatch:" in content
    assert "refs/heads/main" in content
    assert "environment:" in content
    assert "signed-release" in content
    assert "contents: write" in content
    assert "OVICLOUD_UPDATE_PRIVATE_KEY_B64" in content
    assert "OVICLOUD_UPDATE_KEY_PASSPHRASE" in content
    # PowerShell treats typographic apostrophes as quote delimiters; keep
    # diagnostic strings inside single-quoted literals ASCII-safe.
    assert "throw 'Secret manquant : OVICLOUD_UPDATE_PRIVATE_KEY_B64.'" in content
    assert "throw 'Secret manquant : OVICLOUD_UPDATE_KEY_PASSPHRASE.'" in content
    assert "d’environnement" not in content
    assert "gh release create" in content
    assert "persist-credentials: false" in content
    build_step = content.split("- name: Build Windows payload and run tests (no signing secrets)", 1)[1].split(
        "- name: Sign payload (protected environment secrets only)", 1
    )[0]
    assert "OVICLOUD_UPDATE_PRIVATE_KEY_B64" not in build_step
    assert "OVICLOUD_UPDATE_KEY_PASSPHRASE" not in build_step
    assert "GH_TOKEN" not in build_step
    assert "pull_request:" not in content
    assert "push:" not in content
