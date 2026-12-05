from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, Role, Subject, TeacherClassAssignment, User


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


def test_teacher_creation_shows_and_assigns_secondary_subjects(app, client, configured_school):
    with app.app_context():
        class_id = configured_school["cm2_id"]
        academic_class = db.session.get(AcademicClass, class_id)
        academic_class.cycle_name = "Post-primaire et Secondaire"
        subject = Subject(
            class_id=class_id,
            name="Mathématiques",
            cycle_name="Post-primaire et Secondaire",
            coefficient=Decimal("2"),
            min_score=Decimal("0"),
            max_score=Decimal("20"),
            reference_scale=Decimal("20"),
            display_order=1,
        )
        db.session.add(subject)
        db.session.commit()
        subject_id = subject.id
        role_id = Role.query.filter_by(code="ENSEIGNANT").one().id

    assert _login_admin(client).status_code == 200
    page = client.get("/administration/utilisateurs")
    assert page.status_code == 200
    assert "Mathématiques" in page.get_data(as_text=True)

    response = client.post(
        "/administration/utilisateurs",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": "prof_math",
            "full_name": "Professeur Mathématiques",
            "password": "ProfMath2026!Secure",
            "must_change_password": "1",
            "role_ids[]": str(role_id),
            "class_ids[]": str(class_id),
            "subject_ids[]": str(subject_id),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "créé avec succès" in response.get_data(as_text=True)

    with app.app_context():
        teacher = User.query.filter_by(username="prof_math").one()
        assert TeacherClassAssignment.query.filter_by(user_id=teacher.id, class_id=class_id).count() == 1
        assert db.session.get(Subject, subject_id).teacher_id == teacher.id


def test_non_secondary_class_subject_cannot_be_assigned_during_teacher_creation(app, client, configured_school):
    with app.app_context():
        class_id = configured_school["cm2_id"]
        academic_class = db.session.get(AcademicClass, class_id)
        academic_class.cycle_name = "Primaire"
        subject = Subject(
            class_id=class_id,
            name="Lecture primaire test",
            cycle_name="Primaire",
            coefficient=Decimal("1"),
            min_score=Decimal("0"),
            max_score=Decimal("10"),
            reference_scale=Decimal("10"),
            display_order=1,
        )
        db.session.add(subject)
        db.session.commit()
        subject_id = subject.id
        role_id = Role.query.filter_by(code="ENSEIGNANT").one().id

    assert _login_admin(client).status_code == 200
    page = client.get("/administration/utilisateurs")
    html = page.get_data(as_text=True)
    assert "Lecture primaire test" not in html

    response = client.post(
        "/administration/utilisateurs",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": "prof_primaire",
            "full_name": "Professeur Primaire",
            "password": "ProfPrimaire2026!",
            "must_change_password": "1",
            "role_ids[]": str(role_id),
            "class_ids[]": str(class_id),
            "subject_ids[]": str(subject_id),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(Subject, subject_id).teacher_id is None
