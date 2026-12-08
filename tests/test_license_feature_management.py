from tests.conftest import extract_csrf_token
from yelen_notes.models import (
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    LicenseFeatureAvailability,
)
from yelen_notes.services.license_feature_service import (
    all_feature_codes,
    get_feature_matrix,
    is_feature_enabled,
)


def _login(client, username, password):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "username": username,
            "password": password,
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_license_feature_matrix_is_super_admin_only(app, client, configured_school):
    assert _login(client, "admin", "AdminPass2026!").status_code == 200
    page = client.get("/administration/licences/fonctionnalites")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Fonctionnalités par licence" in html
    assert "Cartes d’identité scolaires" in html
    assert "Comptabilité scolaire" in html
    assert "Sous-fonctionnalités" in html
    assert "Registre des redevables" in html

    regular_client = app.test_client()
    assert _login(regular_client, "titulaire_cm2", "Titulaire2026!").status_code == 200
    denied = regular_client.get("/administration/licences/fonctionnalites")
    assert denied.status_code == 403


def test_license_feature_matrix_persists_independently_and_gates_routes(app, client, configured_school):
    assert _login(client, "admin", "AdminPass2026!").status_code == 200
    page = client.get("/administration/licences/fonctionnalites?license_type=MONOPOSTE")
    assert page.status_code == 200
    enabled = sorted(all_feature_codes() - {"dashboard"})
    response = client.post(
        "/administration/licences/fonctionnalites",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "license_type": LICENSE_MONOPOSTE,
            "enabled_features": enabled,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        assert is_feature_enabled("dashboard", LICENSE_MONOPOSTE) is False
        assert is_feature_enabled("dashboard", LICENSE_MULTIPOSTE) is True
        mono_state = {item["code"]: item["enabled"] for item in get_feature_matrix(LICENSE_MONOPOSTE)}
        multi_state = {item["code"]: item["enabled"] for item in get_feature_matrix(LICENSE_MULTIPOSTE)}
        assert mono_state["dashboard"] is False
        assert multi_state["dashboard"] is True
        assert LicenseFeatureAvailability.query.filter_by(
            license_type=LICENSE_MONOPOSTE, feature_code="dashboard", is_enabled=False
        ).one()

    denied = client.get("/")
    assert denied.status_code == 403
    assert client.get("/comptabilite").status_code == 200
    management = client.get("/administration/licences/fonctionnalites?license_type=MULTIPOSTE")
    assert management.status_code == 200


def test_subfeature_can_be_disabled_without_disabling_its_parent(app, client, configured_school):
    assert _login(client, "admin", "AdminPass2026!").status_code == 200
    page = client.get("/administration/licences/fonctionnalites?license_type=MONOPOSTE")
    enabled = sorted(all_feature_codes() - {"grades.history"})
    saved = client.post(
        "/administration/licences/fonctionnalites",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "license_type": LICENSE_MONOPOSTE,
            "enabled_features": enabled,
        },
        follow_redirects=False,
    )
    assert saved.status_code == 302

    with app.app_context():
        assert is_feature_enabled("grades", LICENSE_MONOPOSTE) is True
        assert is_feature_enabled("grades.entry", LICENSE_MONOPOSTE) is True
        assert is_feature_enabled("grades.history", LICENSE_MONOPOSTE) is False

    assert client.get("/notes/historique").status_code == 403
    assert client.get("/notes").status_code != 403
