"""Fiche familiale : règles explicables, impression, SMS prudent et isolation parent/enfant."""

from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ClassEnrollment,
    FamilySmsGatewayConfig,
    FamilySmsPreference,
    Grade,
    ParentStudentLink,
    ROLE_PARENT,
    Student,
    User,
)
from yelen_notes.security import ensure_user_role_synced
from yelen_notes.services.family_followup_service import (
    build_family_followup,
    build_neutral_followup_sms,
)
from yelen_notes.services.calculation_service import compute_period_class_results
from yelen_notes.models import AcademicClass, EvaluationPeriod


def _login_parent(client, username: str, password: str) -> None:
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    response = client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": username, "password": password},
        follow_redirects=True,
    )
    assert response.status_code == 200


def test_family_followup_uses_explainable_rules_and_excludes_non_numeric_grades(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        current_period = db.session.get(EvaluationPeriod, configured_school["t2_id"])
        previous_period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        student = Student(
            unique_code="FOLLOWUP-UNIT-001",
            last_name="TEST",
            first_names="Awa",
            sex="F",
            birth_date=date(2016, 1, 1),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            school_year_id=academic_class.school_year_id,
            roll_number=91,
        )
        db.session.add(enrollment)
        db.session.flush()
        db.session.add_all([
            Grade(enrollment_id=enrollment.id, period_id=previous_period.id, subject_id=configured_school["s_lec_id"], status="NUMERIQUE", numeric_value=Decimal("4")),
            Grade(enrollment_id=enrollment.id, period_id=current_period.id, subject_id=configured_school["s_lec_id"], status="NUMERIQUE", numeric_value=Decimal("6")),
            Grade(enrollment_id=enrollment.id, period_id=previous_period.id, subject_id=configured_school["s_calc_id"], status="NUMERIQUE", numeric_value=Decimal("14")),
            Grade(enrollment_id=enrollment.id, period_id=current_period.id, subject_id=configured_school["s_calc_id"], status="NUMERIQUE", numeric_value=Decimal("8")),
            Grade(enrollment_id=enrollment.id, period_id=current_period.id, subject_id=configured_school["s_sport_id"], status="ABSENT"),
        ])
        db.session.flush()
        current = compute_period_class_results(academic_class, current_period).all_rows_by_enrollment[enrollment.id]
        previous = compute_period_class_results(academic_class, previous_period).all_rows_by_enrollment[enrollment.id]

        followup = build_family_followup(current, previous)
        assert followup.evaluated_subject_count == 2
        assert any("Lecture" in point for point in followup.progress_points)
        assert len(followup.focus_points) == 1
        assert followup.focus_points[0].subject_name == "Calcul"
        assert "baisse d’au moins 15 points" in followup.focus_points[0].reason
        assert "calculs oraux" in followup.focus_points[0].home_activity
        assert "absences, dispenses et notes non saisies" in followup.rules_note


def test_parent_can_print_only_linked_child_followup_and_sms_is_safe(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        current_period = db.session.get(EvaluationPeriod, configured_school["t2_id"])
        previous_period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        parent = User(
            username="followup_parent",
            full_name="Parent Suivi",
            role=ROLE_PARENT,
            establishment_id=1,
            is_active=True,
        )
        parent.set_password("FollowupParent2026!")
        student = Student(
            unique_code="FOLLOWUP-ROUTE-001",
            last_name="DIALLO",
            first_names="Awa",
            sex="F",
            birth_date=date(2016, 1, 1),
        )
        other_student = Student(
            unique_code="FOLLOWUP-ROUTE-002",
            last_name="SAWADOGO",
            first_names="Moussa",
            sex="M",
            birth_date=date(2015, 1, 1),
        )
        db.session.add_all([parent, student, other_student])
        db.session.flush()
        ensure_user_role_synced(parent)
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            school_year_id=academic_class.school_year_id,
            roll_number=92,
        )
        other_enrollment = ClassEnrollment(
            student_id=other_student.id,
            class_id=academic_class.id,
            school_year_id=academic_class.school_year_id,
            roll_number=93,
        )
        db.session.add_all([enrollment, other_enrollment])
        db.session.flush()
        parent_link = ParentStudentLink(user_id=parent.id, student_id=student.id)
        db.session.add(parent_link)
        db.session.add_all([
            Grade(enrollment_id=enrollment.id, period_id=previous_period.id, subject_id=configured_school["s_calc_id"], status="NUMERIQUE", numeric_value=Decimal("14")),
            Grade(enrollment_id=enrollment.id, period_id=current_period.id, subject_id=configured_school["s_calc_id"], status="NUMERIQUE", numeric_value=Decimal("8")),
        ])
        db.session.commit()
        enrollment_id = enrollment.id
        other_enrollment_id = other_enrollment.id
        student_id = student.id
        parent_link_id = parent_link.id

    client = app.test_client()
    _login_parent(client, "followup_parent", "FollowupParent2026!")
    portal = client.get("/espace-parent")
    assert portal.status_code == 200
    assert "Fiche famille T2" in portal.get_data(as_text=True)

    page = client.get(f"/espace-parent/suivi/{enrollment_id}?period_id={configured_school['t2_id']}")
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert "Fiche de suivi familial" in text
    assert "Calcul" in text
    assert "baisse d’au moins 15 points" in text
    assert "Imprimer la fiche" in text
    assert "Moussa" not in text
    assert "Message court à copier" not in text
    assert client.get(f"/espace-parent/suivi/{other_enrollment_id}?period_id={configured_school['t2_id']}").status_code == 403

    with app.app_context():
        db.session.add(FamilySmsGatewayConfig(
            establishment_id=1,
            base_url="http://192.168.1.10:8080",
            username="local-gateway",
            password_ciphertext="encrypted-test-placeholder",
        ))
        db.session.add(FamilySmsPreference(
            parent_student_link_id=parent_link_id,
            phone_number="+22670123456",
            allow_results=True,
        ))
        db.session.commit()

    sms_page = client.get(f"/espace-parent/suivi/{enrollment_id}?period_id={configured_school['t2_id']}")
    sms_text = sms_page.get_data(as_text=True)
    assert "Message court à copier" in sms_text
    assert "Bonjour, la fiche de suivi de Awa est disponible" in sms_text
    assert "6,00" not in sms_text and "8,00" not in sms_text


def test_followup_sms_draft_contains_no_results_or_detailed_advice():
    message = build_neutral_followup_sms(" Awa   Mariam ")
    assert message.startswith("Bonjour, la fiche de suivi de Awa est disponible")
    assert len(message) <= 160
    assert "note" not in message.casefold()
    assert "calcul" not in message.casefold()
