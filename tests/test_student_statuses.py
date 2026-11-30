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


def test_status_selection_rejects_other_establishment_and_new_inactive_status(app):
    with app.app_context():
        status = StudentStatus(establishment_id=1, label="Exonéré", display_order=1, is_active=False)
        db.session.add(status)
        db.session.commit()
        with pytest.raises(StudentStatusError):
            validate_student_status_ids([str(status.id)], 1)
        with pytest.raises(StudentStatusError):
            validate_student_status_ids([str(status.id)], 2)


def test_student_status_catalog_and_student_form_render(client, configured_school):
    assert _login(client).status_code == 200
    catalog = client.get(f"/eleves/statuts?class_id={configured_school['cm2_id']}")
    assert catalog.status_code == 200
    assert "Statuts Élève" in catalog.get_data(as_text=True)
    assert "Non affecté" in catalog.get_data(as_text=True)

    listing = client.get(f"/eleves?class_id={configured_school['cm2_id']}")
    assert listing.status_code == 200
    assert "student_status_ids" in listing.get_data(as_text=True)
