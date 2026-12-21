"""Tests ciblés des repères de progression et des pistes de remédiation."""

from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EvaluationPeriod, Subject, User
from yelen_notes.services.calculation_service import compute_period_class_results
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.pedagogy_service import (
    build_remediation_signals,
    build_subject_progress,
    simulate_remediation_scenario,
)
from yelen_notes.services.student_service import create_and_enroll_student


def test_progress_report_flags_low_score_and_decline_but_ignores_absence(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        t1 = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        t2 = db.session.get(EvaluationPeriod, configured_school["t2_id"])
        reading = db.session.get(Subject, configured_school["s_lec_id"])
        sport = db.session.get(Subject, configured_school["s_sport_id"])
        admin = db.session.get(User, configured_school["admin_id"])

        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="KABORÉ",
            first_names="Aïcha",
            sex="F",
            birth_date=date(2015, 4, 5),
        )
        upsert_single_grade(enrollment=enrollment, period=t1, subject=reading, raw_input="8", actor=admin)
        upsert_single_grade(enrollment=enrollment, period=t2, subject=reading, raw_input="4", actor=admin)
        upsert_single_grade(enrollment=enrollment, period=t2, subject=sport, raw_input="ABS", actor=admin)

        current = compute_period_class_results(academic_class, t2)
        previous = compute_period_class_results(academic_class, t1)
        signals = build_remediation_signals(current, previous)
        progress = build_subject_progress(current, previous)
        scenario = simulate_remediation_scenario(
            current,
            expected_gain_points=Decimal("10"),
        )

        assert scenario.below_threshold_cases == 1
        assert scenario.below_threshold_students == 1
        assert scenario.threshold_reached_cases == 1
        assert scenario.threshold_reached_students == 1
        assert scenario.still_below_cases == 0
        assert next(item for item in scenario.subjects if item.subject_name == "Lecture").threshold_reached_cases == 1

        reading_progress = next(item for item in progress if item.subject_name == "Lecture")
        assert reading_progress.current_average_percent == Decimal("40.00")
        assert reading_progress.previous_average_percent == Decimal("80.00")
        assert reading_progress.change_points == Decimal("-40.00")
        assert reading_progress.evaluated_count == 1

        assert len(signals) == 1
        signal = signals[0]
        assert signal.student_name == "KABORÉ Aïcha"
        assert signal.subject_name == "Lecture"
        assert signal.current_score == Decimal("4.00")
        assert signal.reference_scale == Decimal("10.000")
        assert signal.score_percent == Decimal("40.00")
        assert signal.change_points == Decimal("-40.00")
        assert "inférieur à la moitié" in signal.reason
        assert "baisse de 40" in signal.reason.lower()
        assert "court texte" in signal.suggestion


def test_progress_remediation_page_requires_auth_and_renders_report(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        admin = db.session.get(User, configured_school["admin_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="ZONGO",
            first_names="Mariam",
            sex="F",
            birth_date=date(2015, 8, 2),
        )
        upsert_single_grade(enrollment=enrollment, period=period, subject=subject, raw_input="4", actor=admin)

    login_page = client.get("/connexion")
    token = extract_csrf_token(login_page.data)
    response = client.post(
        "/connexion",
        data={"csrf_token": token, "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )
    assert response.status_code == 200

    page = client.get(
        f"/notes/progression-remediation?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert "Progression &amp; remédiation" in text or "Progression & remédiation" in text
    assert "notes absentes, dispensées ou non saisies" in text
    assert "Imprimer les pistes" in text
    assert "ZONGO Mariam" in text
    assert "Et si les résultats progressaient ?" in text
    assert "FRANCHIRAIENT 50 %" in text
    assert "Scénario, pas prévision." in text
    assert "SIMULATION HYPOTHÉTIQUE" in text
    assert "Faire lire ou relire" in text
    assert "Page 1 / 2" in text
    assert "Page 2 / 2" in text
    assert ".remediation-print-page{font-size:10pt}" in text

    invalid_scenario = client.get(
        f"/notes/progression-remediation?class_id={configured_school['cm2_id']}"
        f"&period_id={configured_school['t1_id']}&scenario_gain=75"
    )
    assert "Saisissez un gain hypothétique entre 0 et 50 points." in invalid_scenario.get_data(as_text=True)
