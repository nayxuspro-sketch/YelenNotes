from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN_ETAB,
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    ROLE_SECRETAIRE,
    ROLE_SURVEILLANT,
    ROLE_CONSULTATION,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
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
                        ROLE_ADMIN_ETAB,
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
        assert "Fiches vierges" in html
        assert "grades.print_blank_sheet" in role_codes[ROLE_DIRECTEUR]
        assert "grades.print_blank_sheet" in role_codes[ROLE_ENSEIGNANT]
        assert "grades.print_blank_sheet" in role_codes[ROLE_CONSULTATION]
        assert "grades.print_blank_sheet" not in role_codes[ROLE_ENSEIGNANT_SECONDAIRE_RESEAU]
        assert "grades.print_blank_sheet" not in role_codes[ROLE_ENSEIGNANT_PRIMAIRE_RESEAU]
        assert "grades.print_results_sheet" in role_codes[ROLE_ADMIN_ETAB]
        assert "grades.print_results_sheet" in role_codes[ROLE_DIRECTEUR]
        assert "grades.print_results_sheet" in role_codes[ROLE_ENSEIGNANT]
        assert "grades.print_results_sheet" in role_codes[ROLE_CONSULTATION]
        assert "grades.print_results_sheet" not in role_codes[ROLE_ENSEIGNANT_SECONDAIRE_RESEAU]
        assert "grades.print_results_sheet" not in role_codes[ROLE_ENSEIGNANT_PRIMAIRE_RESEAU]
        results_sheet_permission = Permission.query.filter_by(code="grades.print_results_sheet").one()
        assert results_sheet_permission.action == "PRINT"
        assert results_sheet_permission.resource == "Relevés remplis"
        blank_sheet_permission = Permission.query.filter_by(code="grades.print_blank_sheet").one()
        assert blank_sheet_permission.action == "PRINT"
        assert blank_sheet_permission.resource == "Fiches vierges"
        for role_code in (ROLE_SECRETAIRE, ROLE_SURVEILLANT, ROLE_CONSULTATION):
            assert "curriculum_coverage.view" in role_codes[role_code]
        assert Permission.query.filter_by(code="curriculum_coverage.update").one().action == "UPDATE"
        assert Permission.query.filter_by(code="curriculum_coverage.view").one().action == "VIEW"
        assert Permission.query.filter_by(code="grades.remediation_assistant.view").one().action == "VIEW"


def test_grade_entry_permission_does_not_grant_blank_sheet_printing(app, configured_school):
    with app.app_context():
        director_role = Role.query.filter_by(code=ROLE_DIRECTEUR).one()
        blank_permission = Permission.query.filter_by(code="grades.print_blank_sheet").one()
        RolePermission.query.filter_by(
            role_id=director_role.id, permission_id=blank_permission.id
        ).delete(synchronize_session=False)

        user = User(
            username="director_no_blank_print",
            full_name="Directeur sans impression fiche vierge",
            role=ROLE_DIRECTEUR,
            primary_role_code=ROLE_DIRECTEUR,
            establishment_id=1,
            is_active=True,
        )
        user.set_password("DirectorPass2026!")
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user_id=user.id, role_id=director_role.id))
        db.session.commit()

    client = app.test_client()
    login_page = client.get("/connexion")
    login = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(login_page.data),
            "username": "director_no_blank_print",
            "password": "DirectorPass2026!",
        },
        follow_redirects=False,
    )
    assert login.status_code == 302

    grade_page = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert grade_page.status_code == 200
    assert "Enregistrer toutes les notes" in grade_page.get_data(as_text=True)
    assert "Fiche vierge à imprimer" not in grade_page.get_data(as_text=True)

    blank_sheet = client.get(
        "/notes/releve-vierge/imprimer"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}&all=1"
    )
    assert blank_sheet.status_code == 403
