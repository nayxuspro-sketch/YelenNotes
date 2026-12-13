from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    ROLE_SECRETAIRE,
    ROLE_SURVEILLANT,
    ROLE_CONSULTATION,
    Permission,
    Role,
)
from yelen_notes.security.rbac_service import MODULES_ORDER, PERMISSIONS_CATALOG


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={
            "username": "admin",
            "password": "AdminPass2026!",
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_matrix_lists_all_modules_and_recent_feature_permissions(client, app, configured_school):
    assert _login_admin(client).status_code == 200
    page = client.get("/administration/roles-et-permissions?tab=matrix")
    assert page.status_code == 200
    html = page.get_data(as_text=True)

    assert 'class="table-responsive yn-rbac-matrix-scroll"' in html
    assert "yn-rbac-matrix-table" in html
    assert 'data-module-row="timetables"' in html
    assert 'data-module-row="curriculum_coverage"' in html
    assert "grades.remediation_assistant.view" in html
    assert "paper_assessments.manage" in html
    assert "licence active et du périmètre établissement/classe" in html
    assert "vérifiée et validée par une personne" in html

    permission_modules = {module for _, module, _, _, _ in PERMISSIONS_CATALOG}
    matrix_modules = {module for module, _ in MODULES_ORDER}
    assert permission_modules <= matrix_modules

    with app.app_context():
        role_codes = {
            role.code: {link.permission.code for link in role.role_permissions}
            for role in Role.query.filter(
                Role.code.in_(
                    [
                        ROLE_DIRECTEUR,
                        ROLE_ENSEIGNANT,
                        ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
                        ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
                        ROLE_SECRETAIRE,
                        ROLE_SURVEILLANT,
                        ROLE_CONSULTATION,
                    ]
                )
            ).all()
        }
        assert {"curriculum_coverage.view", "curriculum_coverage.update", "grades.remediation_assistant.view"} <= role_codes[ROLE_DIRECTEUR]
        assert {"curriculum_coverage.view", "curriculum_coverage.update", "grades.remediation_assistant.view"} <= role_codes[ROLE_ENSEIGNANT]
        assert "grades.remediation_assistant.view" in role_codes[ROLE_ENSEIGNANT_SECONDAIRE_RESEAU]
        assert "grades.remediation_assistant.view" in role_codes[ROLE_ENSEIGNANT_PRIMAIRE_RESEAU]
        for role_code in (ROLE_SECRETAIRE, ROLE_SURVEILLANT, ROLE_CONSULTATION):
            assert "curriculum_coverage.view" in role_codes[role_code]
        assert Permission.query.filter_by(code="curriculum_coverage.update").one().action == "UPDATE"
        assert Permission.query.filter_by(code="curriculum_coverage.view").one().action == "VIEW"
        assert Permission.query.filter_by(code="grades.remediation_assistant.view").one().action == "VIEW"
