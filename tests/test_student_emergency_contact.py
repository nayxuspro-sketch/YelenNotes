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
    page = client.get(f"/eleves?class_id={configured_school['cm2_id']}")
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
    assert "Personne à contacter en cas de besoin" in response.get_data(as_text=True)
    with app.app_context():
        assert Student.query.filter_by(last_name="SAWADOGO").first() is None

    response = client.post(
        "/eleves",
        data={
            "csrf_token": csrf,
            "class_id": str(configured_school["cm2_id"]),
            "last_name": "SAWADOGO",
            "first_names": "Aïcha",
            "sex": "F",
            "birth_date": "2015-02-10",
            "emergency_contact_name": "Aminata Sawadogo",
            "emergency_contact_phone": "+226 70 12 34 56",
        },
        follow_redirects=True,
    )
    assert "inscrit(e)" in response.get_data(as_text=True)
    with app.app_context():
        student = Student.query.filter_by(last_name="SAWADOGO").one()
        assert student.emergency_contact_name == "Aminata Sawadogo"
        assert student.emergency_contact_phone == "+226 70 12 34 56"
        assert ClassEnrollment.query.filter_by(student_id=student.id).count() == 1


def test_emergency_contact_fields_are_hidden_in_monoposte(app, client, configured_school):
    _prepare_admin(app, configured_school["admin_id"])
    _login(client, "admin", "test-password")

    response = client.get(f"/eleves?class_id={configured_school['cm2_id']}")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="emergency_contact_name"' not in html
    assert 'name="emergency_contact_phone"' not in html
