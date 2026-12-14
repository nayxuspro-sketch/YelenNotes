from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    GRADE_NUMERIQUE,
    AcademicClass,
    ClassEnrollment,
    Grade,
    GradeHistory,
    Subject,
)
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


def test_class_correction_keeps_enrollment_and_remaps_grade_history(app, client, configured_school):
    with app.app_context():
        source_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        target_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        source_subject = Subject.query.filter_by(class_id=source_class.id, name="Lecture").one()
        target_subject = Subject(
            class_id=target_class.id,
            name="Lecture",
            short_label="Lect.",
            coefficient=Decimal("2"),
            min_score=Decimal("0"),
            max_score=Decimal("10"),
            reference_scale=Decimal("10"),
            allow_exemption=False,
            display_order=1,
        )
        db.session.add(target_subject)
        db.session.flush()
        enrollment = create_and_enroll_student(
            academic_class=source_class,
            last_name="TRAORÉ",
            first_names="Aïcha",
            sex="F",
            birth_date=date(2015, 4, 12),
            roll_number=3,
            commit=False,
        )
        db.session.flush()
        grade = Grade(
            enrollment_id=enrollment.id,
            period_id=configured_school["t1_id"],
            subject_id=source_subject.id,
            status=GRADE_NUMERIQUE,
            numeric_value=Decimal("8.5"),
            version=1,
        )
        db.session.add(grade)
        db.session.flush()
        history = GradeHistory(
            grade_id=grade.id,
            enrollment_id=enrollment.id,
            period_id=configured_school["t1_id"],
            subject_id=source_subject.id,
            old_status=None,
            old_value=None,
            new_status=GRADE_NUMERIQUE,
            new_value=Decimal("8.5"),
            changed_by_username="saisie-test",
        )
        db.session.add(history)
        db.session.commit()
        enrollment_id = enrollment.id
        source_class_id = source_class.id
        target_class_id = target_class.id
        target_subject_id = target_subject.id
        source_subject_id = source_subject.id
        grade_id = grade.id
        history_id = history.id

    assert _login_admin(client).status_code == 200
    correction_url = f"/eleves/inscriptions/{enrollment_id}/corriger-classe"
    page = client.get(correction_url)
    assert page.status_code == 200
    token = extract_csrf_token(page.data)
    response = client.post(
        correction_url,
        data={
            "csrf_token": token,
            "target_class_id": str(target_class_id),
            f"subject_map_{source_subject_id}": str(target_subject_id),
            "roll_number": "",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "est maintenant dans CE1" in response.get_data(as_text=True)

    with app.app_context():
        moved = db.session.get(ClassEnrollment, enrollment_id)
        assert moved.class_id == target_class_id
        assert moved.school_year_id == configured_school["year_id"]
        assert moved.roll_number == 1
        assert moved.grades[0].id == grade_id
        assert moved.grades[0].subject_id == target_subject_id
        moved_history = db.session.get(GradeHistory, history_id)
        assert moved_history.subject_id == target_subject_id
        assert ClassEnrollment.query.filter_by(student_id=moved.student_id, school_year_id=moved.school_year_id).count() == 1
        assert db.session.get(AcademicClass, source_class_id).id == source_class_id


def test_class_correction_rejects_incompatible_grade_scale(app, client, configured_school):
    with app.app_context():
        source_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        target_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        source_subject = Subject.query.filter_by(class_id=source_class.id, name="Calcul").one()
        target_subject = Subject(
            class_id=target_class.id,
            name="Calcul",
            short_label="Calc.",
            coefficient=Decimal("2"),
            min_score=Decimal("0"),
            max_score=Decimal("10"),
            reference_scale=Decimal("10"),
            allow_exemption=False,
            display_order=1,
        )
        db.session.add(target_subject)
        db.session.flush()
        enrollment = create_and_enroll_student(
            academic_class=source_class,
            last_name="KABORÉ",
            first_names="Moussa",
            sex="M",
            birth_date=date(2014, 8, 9),
            commit=False,
        )
        db.session.flush()
        db.session.add(
            Grade(
                enrollment_id=enrollment.id,
                period_id=configured_school["t1_id"],
                subject_id=source_subject.id,
                status=GRADE_NUMERIQUE,
                numeric_value=Decimal("15"),
                version=1,
            )
        )
        db.session.commit()
        enrollment_id = enrollment.id
        target_class_id = target_class.id
        source_subject_id = source_subject.id
        target_subject_id = target_subject.id

    assert _login_admin(client).status_code == 200
    correction_url = f"/eleves/inscriptions/{enrollment_id}/corriger-classe"
    token = extract_csrf_token(client.get(correction_url).data)
    response = client.post(
        correction_url,
        data={
            "csrf_token": token,
            "target_class_id": str(target_class_id),
            f"subject_map_{source_subject_id}": str(target_subject_id),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "n’est pas compatible avec le barème" in response.get_data(as_text=True)
    with app.app_context():
        moved = db.session.get(ClassEnrollment, enrollment_id)
        assert moved.class_id == configured_school["cm2_id"]
