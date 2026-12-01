from conftest import extract_csrf_token
from yelen_notes.models import Student


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={"csrf_token": extract_csrf_token(page.data), "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )


def test_network_student_fields_are_shown_with_multiposte_license(
    network_license, client, configured_school
):
    assert _login_admin(client).status_code == 200
    response = client.get(f"/eleves?class_id={configured_school['cm2_id']}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="birth_place"' in html
    assert 'name="father_name"' in html
    assert 'name="mother_name"' in html


def test_unlicensed_student_creation_ignores_network_personal_data(client, configured_school):
    assert _login_admin(client).status_code == 200
    page = client.get(f"/eleves?class_id={configured_school['cm2_id']}")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'name="birth_place"' not in html
    assert 'name="father_name"' not in html
    assert 'name="mother_name"' not in html

    response = client.post(
        "/eleves",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "class_id": configured_school["cm2_id"],
            "last_name": "TESTLICENCE",
            "first_names": "Dossier",
            "sex": "F",
            "birth_date": "2015-01-15",
            "birth_place": "Donnée non autorisée",
            "father_name": "Parent non autorisé",
            "mother_name": "Parent non autorisé",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with client.application.app_context():
        student = Student.query.filter_by(last_name="TESTLICENCE").one()
        assert student.birth_place is None
        assert student.father_name is None
        assert student.mother_name is None
