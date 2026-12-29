from datetime import date
import re

from yelen_notes.extensions import db
from yelen_notes.models import ClassEnrollment, Student, User


def _login(client, username, password):
    response = client.get("/connexion")
    csrf = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
    data = {"username": username, "password": password}
    if csrf:
        data["csrf_token"] = csrf.group(1).decode()
    assert client.post("/connexion", data=data).status_code == 302


def _prepare_admin(app, user_id=None):
    with app.app_context():
        admin = db.session.get(User, user_id) if user_id else User.query.filter_by(username="admin").first()
        if admin is None:
            admin = User(username="admin", full_name="Administrateur", role="ADMIN", is_active=True)
            db.session.add(admin)
        admin.is_active = True
        admin.set_password("test-password")
        db.session.commit()
        return admin.id


def test_emergency_contact_is_required_and_saved_with_multiposte(
    app, client, configured_school, network_license
):
    admin_id = _prepare_admin(app, configured_school["admin_id"])
    _login(client, "admin", "test-password")
    page = client.get("/eleves")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'name="emergency_contact_name"' in html
    assert 'name="emergency_contact_phone"' in html
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)

    response = client.post(
        "/eleves",
        data={
            "csrf_token": csrf,
            "class_id": str(configured_school["cm2_id"]),
            "last_name": "SAWADOGO",
            "first_names": "Aïcha",
            "sex": "F",
            "birth_date": "2015-02-10",
        },
        follow_redirects=True,
    )
    assert "numéro de téléphone sont obligatoires" in response.get_data(as_text=True)
    with app.app_context():
        assert Student.query.filter_by(last_name="SAWAGODO").first() is None

    response = client.post(
        "/eleves",
        data={
            "csrf_token": csrf,
            "last_name": "SAWAGODO",
            "first_names": "Aïcha",
            "sex": "F",
            "birth_date": "2015-02-10",
            "emergency_contact_name": "Aminata Sawagodo",
            "emergency_contact_phone": "+226 70 12 34 56",
        },
        follow_redirects=True,
    )
    assert "Dossier de SAWAGODO Aïcha enregistré" in response.get_data(as_text=True)
    with app.app_context():
        student = Student.query.filter_by(last_name="SAWAGODO").one()
        assert student.emergency_contact_name == "Aminata Sawagodo"
        assert student.emergency_contact_phone == "+226 70 12 34 56"
        matricule = student.unique_code
        assert ClassEnrollment.query.filter_by(student_id=student.id).count() == 0

    enrollment_page = client.get(
        f"/inscriptions?class_id={configured_school['cm2_id']}&matricule={matricule}"
    )
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)"', enrollment_page.get_data(as_text=True)).group(1)
    with app.app_context():
        from yelen_notes.services.student_status_service import ensure_default_student_statuses
        default_status_id = ensure_default_student_statuses(1)[0].id
    response = client.post(
        "/inscriptions",
        data={
            "csrf_token": csrf,
            "class_id": str(configured_school["cm2_id"]),
            "unique_code": matricule,
            "student_status_ids": [str(default_status_id)],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        student = Student.query.filter_by(last_name="SAWAGODO").one()
        assert ClassEnrollment.query.filter_by(student_id=student.id).count() == 1


def test_emergency_contact_fields_are_hidden_in_monoposte(app, client, configured_school):
    _prepare_admin(app, configured_school["admin_id"])
    _login(client, "admin", "test-password")

    response = client.get("/eleves")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="emergency_contact_name"' not in html
    assert 'name="emergency_contact_phone"' not in html
