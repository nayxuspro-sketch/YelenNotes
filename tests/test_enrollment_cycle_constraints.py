from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, ClassEnrollment
from yelen_notes.services.student_service import create_and_enroll_student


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


def test_database_prevents_more_than_one_enrollment_per_student_and_school_year(
    app, client, configured_school
):
    with app.app_context():
        primary = db.session.get(AcademicClass, configured_school["cm2_id"])
        other_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        primary.cycle_name = "Primaire"
        other_class.cycle_name = "Primaire"
        enrollment = create_and_enroll_student(
            academic_class=primary,
            last_name="TEST",
            first_names="Aïcha",
            sex="F",
            birth_date=date(2015, 4, 12),
            commit=True,
        )
        student_id = enrollment.student_id
        other_class_id = other_class.id
        year_id = other_class.school_year_id
        duplicate = ClassEnrollment(
            student_id=student_id,
            class_id=other_class_id,
            roll_number=1,
        )
        db.session.add(duplicate)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert ClassEnrollment.query.filter_by(student_id=student_id, school_year_id=year_id).count() == 1

    assert _login_admin(client).status_code == 200
    page = client.get("/eleves/passage-annee")
    assert page.status_code == 200
    assert 'name="target_cycle_name" value="Primaire"' in page.get_data(as_text=True)
