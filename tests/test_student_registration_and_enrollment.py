import re
from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, ClassEnrollment, Student
from yelen_notes.services.student_service import generate_student_code


def test_compact_student_code_generation_uses_year_and_highest_sequence(app):
    with app.app_context():
        db.session.add_all(
            [
                Student(
                    unique_code="E26-009",
                    last_name="TEST",
                    first_names="Premier",
                    sex="F",
                    birth_date=date(2015, 1, 1),
                ),
                Student(
                    unique_code="E26-003",
                    last_name="TEST",
                    first_names="Second",
                    sex="M",
                    birth_date=date(2015, 1, 2),
                ),
                Student(
                    unique_code="ELV-2026-0010",
                    last_name="TEST",
                    first_names="Legacy",
                    sex="F",
                    birth_date=date(2015, 1, 3),
                ),
            ]
        )
        db.session.flush()

        next_code = generate_student_code(2026)
        assert next_code == "E26-010"
        db.session.add(
            Student(
                unique_code=next_code,
                last_name="TEST",
                first_names="Third",
                sex="F",
                birth_date=date(2015, 1, 4),
            )
        )
        db.session.flush()
        assert generate_student_code(2026) == "E26-011"
        assert generate_student_code(2027) == "E27-001"

        db.session.add(
            Student(
                unique_code="E26-999",
                last_name="TEST",
                first_names="Four digits",
                sex="M",
                birth_date=date(2015, 1, 5),
            )
        )
        db.session.flush()
        assert generate_student_code(2026) == "E26-1000"
        db.session.rollback()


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


def test_student_record_is_created_unassigned_then_enrolled_by_matricule(app, client, configured_school):
    assert _login_admin(client).status_code == 200

    registry = client.get("/eleves")
    assert registry.status_code == 200
    registry_html = registry.get_data(as_text=True)
    assert "Enregistrement élève" in registry_html
    assert "Inscription & Réinscription" in registry_html
    registration = client.post(
        "/eleves",
        data={
            "csrf_token": extract_csrf_token(registry.data),
            "last_name": "KABORÉ",
            "first_names": "Awa",
            "sex": "F",
            "birth_date": "2015-09-30",
        },
        follow_redirects=True,
    )
    assert registration.status_code == 200
    assert "Dossier de KABORÉ Awa enregistré" in registration.get_data(as_text=True)

    with app.app_context():
        student = Student.query.filter_by(last_name="KABORÉ", first_names="Awa").one()
        student_id = student.id
        matricule = student.unique_code
        assert re.fullmatch(r"E\d{2}-\d{3,}", matricule)
        assert student.enrollments == []

    enrollment_page = client.get(
        f"/inscriptions?class_id={configured_school['cm2_id']}&matricule={matricule}"
    )
    assert enrollment_page.status_code == 200
    enrollment_html = enrollment_page.get_data(as_text=True)
    assert matricule in enrollment_html
    assert "Awa" in enrollment_html
    enrollment_token = extract_csrf_token(enrollment_page.data)
    missing_status = client.post(
        "/inscriptions",
        data={
            "csrf_token": enrollment_token,
            "class_id": str(configured_school["cm2_id"]),
            "unique_code": matricule,
        },
        follow_redirects=True,
    )
    assert "Choisissez au moins un statut" in missing_status.get_data(as_text=True)
    with app.app_context():
        assert ClassEnrollment.query.filter_by(student_id=student_id).count() == 0
        from yelen_notes.services.student_status_service import ensure_default_student_statuses
        default_status_id = ensure_default_student_statuses(1)[0].id
    enrolled = client.post(
        "/inscriptions",
        data={
            "csrf_token": enrollment_token,
            "class_id": str(configured_school["cm2_id"]),
            "unique_code": matricule,
            "student_status_ids": [str(default_status_id)],
        },
        follow_redirects=True,
    )
    assert enrolled.status_code == 200
    assert "inscrit(e) en CM2" in enrolled.get_data(as_text=True)

    with app.app_context():
        student = db.session.get(Student, student_id)
        assert len(student.enrollments) == 1
        enrollment = student.enrollments[0]
        assert enrollment.class_id == configured_school["cm2_id"]
        assert enrollment.school_year_id == configured_school["year_id"]


def test_same_student_cannot_be_assigned_to_two_classes_in_one_year(client, app, configured_school):
    assert _login_admin(client).status_code == 200
    page = client.get("/eleves")
    client.post(
        "/eleves",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "last_name": "SAWADOGO",
            "first_names": "Issouf",
            "sex": "M",
            "birth_date": "2015-04-12",
        },
        follow_redirects=True,
    )
    with app.app_context():
        student = Student.query.filter_by(last_name="SAWADOGO", first_names="Issouf").one()
        student_id = student.id
        matricule = student.unique_code
        other_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        assert other_class.school_year_id == configured_school["year_id"]

    first_form = client.get(f"/inscriptions?class_id={configured_school['cm2_id']}&matricule={matricule}")
    with app.app_context():
        from yelen_notes.services.student_status_service import ensure_default_student_statuses
        default_status_id = ensure_default_student_statuses(1)[0].id
    first = client.post(
        "/inscriptions",
        data={
            "csrf_token": extract_csrf_token(first_form.data),
            "class_id": str(configured_school["cm2_id"]),
            "unique_code": matricule,
            "student_status_ids": [str(default_status_id)],
        },
        follow_redirects=True,
    )
    assert first.status_code == 200

    second_form = client.get(f"/inscriptions?class_id={configured_school['ce1_id']}&matricule={matricule}")
    second_html = second_form.get_data(as_text=True)
    assert "déjà inscrit en" in second_html
    assert "CM2" in second_html
    with app.app_context():
        assert ClassEnrollment.query.filter_by(
            student_id=student_id,
            school_year_id=configured_school["year_id"],
        ).count() == 1
