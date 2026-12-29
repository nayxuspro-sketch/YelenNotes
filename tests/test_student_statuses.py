from datetime import date

import pytest

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, ClassEnrollment, StudentStatus
from yelen_notes.services.student_status_service import (
    StudentStatusError,
    ensure_default_student_statuses,
    replace_enrollment_student_statuses,
    validate_student_status_ids,
)
from yelen_notes.services.student_service import create_and_enroll_student
from conftest import extract_csrf_token


def _login(client):
    page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(page.data)
    return client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token},
        follow_redirects=True,
    )


def test_default_catalog_supports_multiple_statuses_per_enrollment(app, configured_school):
    with app.app_context():
        defaults = ensure_default_student_statuses(1)
        assert [status.label for status in defaults] == ["PDI", "Exonéré", "Affecté", "Non affecté"]

        enrollment = create_and_enroll_student(
            academic_class=db.session.get(AcademicClass, configured_school["cm2_id"]),
            last_name="OUEDRAOGO",
            first_names="Aminata",
            sex="F",
            birth_date=date(2016, 1, 1),
        )
        chosen = validate_student_status_ids([str(defaults[0].id), str(defaults[2].id)], 1)
        replace_enrollment_student_statuses(enrollment.id, chosen)
        db.session.commit()

        enrollment = db.session.get(ClassEnrollment, enrollment.id)
        assert {status.label for status in enrollment.student_statuses} == {"PDI", "Affecté"}


def test_status_selection_is_required_when_enrolling_and_cannot_be_cleared(app, configured_school):
    with app.app_context():
        with pytest.raises(StudentStatusError, match="au moins un statut"):
            validate_student_status_ids([], 1, require_at_least_one=True)
        enrollment = create_and_enroll_student(
            academic_class=db.session.get(AcademicClass, configured_school["cm2_id"]),
            last_name="TESTSTATUS",
            first_names="Élève",
            sex="F",
            birth_date=date(2016, 1, 1),
        )
        with pytest.raises(StudentStatusError, match="au moins un statut"):
            replace_enrollment_student_statuses(enrollment.id, [])
        db.session.rollback()


def test_status_selection_rejects_other_establishment_and_new_inactive_status(app):
    with app.app_context():
        status = StudentStatus(establishment_id=1, label="Exonéré", display_order=1, is_active=False)
        db.session.add(status)
        db.session.commit()
        with pytest.raises(StudentStatusError):
            validate_student_status_ids([str(status.id)], 1)
        with pytest.raises(StudentStatusError):
            validate_student_status_ids([str(status.id)], 2)


def test_student_status_catalog_and_student_form_render(app, client, configured_school):
    assert _login(client).status_code == 200
    catalog = client.get(f"/eleves/statuts?class_id={configured_school['cm2_id']}")
    assert catalog.status_code == 200
    catalog_html = catalog.get_data(as_text=True)
    assert "Statuts Élève" in catalog_html
    assert "Non affecté" in catalog_html
    assert "Scolarité obligatoire" in catalog_html
    assert 'name="is_schooling_mandatory"' in catalog_html

    listing = client.get("/eleves")
    registration_token = extract_csrf_token(listing.data)
    registered = client.post(
        "/eleves",
        data={
            "csrf_token": registration_token,
            "last_name": "FORMTEST",
            "first_names": "Élève",
            "sex": "F",
            "birth_date": "2016-04-01",
        },
        follow_redirects=True,
    )
    assert registered.status_code == 200
    with app.app_context():
        from yelen_notes.models import Student

        matricule = Student.query.filter_by(last_name="FORMTEST").one().unique_code
    enrollment_form = client.get(
        f"/inscriptions?class_id={configured_school['cm2_id']}&matricule={matricule}"
    )
    assert enrollment_form.status_code == 200
    assert "student_status_ids" in enrollment_form.get_data(as_text=True)


def test_new_student_status_can_be_created_as_mandatory_schooling(client, app, configured_school):
    assert _login(client).status_code == 200
    page = client.get(f"/eleves/statuts?class_id={configured_school['cm2_id']}")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/eleves/statuts",
        data={
            "csrf_token": token,
            "class_id": configured_school["cm2_id"],
            "action": "add",
            "label": "PDI scolaire obligatoire",
            "is_schooling_mandatory": "1",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Scolarité obligatoire" in response.get_data(as_text=True)
    with app.app_context():
        status = StudentStatus.query.filter_by(
            establishment_id=1, label="PDI scolaire obligatoire"
        ).one()
        assert status.is_schooling_mandatory is True
        status_id = status.id

    registration_page = client.get("/eleves")
    registration_token = extract_csrf_token(registration_page.data)
    registered = client.post(
        "/eleves",
        data={
            "csrf_token": registration_token,
            "last_name": "TESTBLOCK",
            "first_names": "Élève",
            "sex": "F",
            "birth_date": "2016-04-01",
        },
        follow_redirects=True,
    )
    assert registered.status_code == 200
    with app.app_context():
        from yelen_notes.models import Student

        matricule = Student.query.filter_by(last_name="TESTBLOCK").one().unique_code
    enrollment_form = client.get(f"/inscriptions?class_id={configured_school['cm2_id']}&matricule={matricule}")
    assert "Scolarité obligatoire" in enrollment_form.get_data(as_text=True)
    enrollment_token = extract_csrf_token(enrollment_form.data)
    form_html = enrollment_form.get_data(as_text=True)
    assert "obligatoire, plusieurs choix possibles" in form_html
    missing_status = client.post(
        "/inscriptions",
        data={
            "csrf_token": enrollment_token,
            "class_id": configured_school["cm2_id"],
            "unique_code": matricule,
        },
        follow_redirects=True,
    )
    assert "Choisissez au moins un statut" in missing_status.get_data(as_text=True)
    with app.app_context():
        from yelen_notes.models import Student
        student = Student.query.filter_by(last_name="TESTBLOCK").one()
        assert student.enrollments == []

    enrolled = client.post(
        "/inscriptions",
        data={
            "csrf_token": enrollment_token,
            "class_id": configured_school["cm2_id"],
            "unique_code": matricule,
            "student_status_ids": [str(status_id)],
        },
        follow_redirects=True,
    )
    assert enrolled.status_code == 200
    with app.app_context():
        from yelen_notes.services.finance_service import financially_blocked_enrollment_ids
        from yelen_notes.models import Student

        enrollment = (
            ClassEnrollment.query.join(Student)
            .filter(Student.last_name == "TESTBLOCK")
            .one()
        )
        assert status_id in {item.id for item in enrollment.student_statuses}
        assert financially_blocked_enrollment_ids([enrollment.id]) == {enrollment.id}
