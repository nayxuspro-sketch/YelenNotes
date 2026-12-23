"""Suggestions hebdomadaires multigrades : progression réelle, couverture et contrôle d'accès."""

from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    CurriculumCoverageEntry,
    EvaluationPeriod,
    Grade,
    MultigradePlan,
    Student,
    Subject,
)
from yelen_notes.services.multigrade_suggestion_service import build_weekly_multigrade_suggestion


def _seed_multigrade_progress(configured_school):
    year_id = configured_school["year_id"]
    classes = [
        db.session.get(AcademicClass, configured_school["cm2_id"]),
        db.session.get(AcademicClass, configured_school["ce1_id"]),
    ]
    t1 = db.session.get(EvaluationPeriod, configured_school["t1_id"])
    t2 = db.session.get(EvaluationPeriod, configured_school["t2_id"])
    cm2_subject = db.session.get(Subject, configured_school["s_calc_id"])
    ce1_subject = Subject(
        class_id=classes[1].id,
        name="Calcul",
        short_label="Calc.",
        coefficient=Decimal("1"),
        min_score=Decimal("0"),
        max_score=Decimal("20"),
        reference_scale=Decimal("10"),
        allow_exemption=False,
        display_order=1,
    )
    db.session.add(ce1_subject)
    db.session.flush()

    enrollments = []
    subjects_by_class = {classes[0].id: cm2_subject, classes[1].id: ce1_subject}
    for index, academic_class in enumerate(classes, start=1):
        student = Student(
            unique_code=f"MG-WEEK-{index}",
            last_name=f"ÉLÈVE{index}",
            first_names="Test",
            sex="F" if index == 1 else "M",
            birth_date=date(2015, 1, index),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            school_year_id=year_id,
            roll_number=70 + index,
        )
        db.session.add(enrollment)
        db.session.flush()
        enrollments.append(enrollment)
        subject = subjects_by_class[academic_class.id]
        previous_score, current_score = ((14, 8) if index == 1 else (12, 14))
        db.session.add_all([
            Grade(enrollment_id=enrollment.id, period_id=t1.id, subject_id=subject.id, status="NUMERIQUE", numeric_value=Decimal(previous_score)),
            Grade(enrollment_id=enrollment.id, period_id=t2.id, subject_id=subject.id, status="NUMERIQUE", numeric_value=Decimal(current_score)),
            CurriculumCoverageEntry(
                class_id=academic_class.id,
                subject_id=subject.id,
                topic="Fractions simples",
                status="TO_REVIEW",
                created_by_id=configured_school["titulaire_id"],
            ),
        ])
    db.session.commit()
    return classes, enrollments, subjects_by_class


def test_suggestion_uses_evaluation_signals_and_only_shared_recorded_topics(app, configured_school):
    with app.app_context():
        classes, enrollments, subjects_by_class = _seed_multigrade_progress(configured_school)
        before_plans = MultigradePlan.query.count()
        suggestion = build_weekly_multigrade_suggestion(
            classes,
            date(2026, 12, 14),
            {class_id: {subject.id} for class_id, subject in subjects_by_class.items()},
        )

        assert suggestion["period"].id == configured_school["t2_id"]
        assert suggestion["previous_period"].id == configured_school["t1_id"]
        assert suggestion["shared_theme"] == "Calcul · Fractions simples"
        cm2_summary = next(item for item in suggestion["classes"] if item["id"] == classes[0].id)
        ce1_summary = next(item for item in suggestion["classes"] if item["id"] == classes[1].id)
        assert cm2_summary["focus_subject"] == "Calcul"
        assert cm2_summary["has_progress_signal"] is True
        assert ce1_summary["has_progress_signal"] is False
        assert "aucun signal" in ce1_summary["data_basis"].lower()
        assert len(suggestion["days"]) == 5
        assert suggestion["days"][0]["name"] == "Lundi"
        assert suggestion["days"][1]["teacher_focus"] is not None
        assert "Fractions simples" in suggestion["days"][0]["common_activity"]
        assert all("ÉLÈVE" not in str(day) for day in suggestion["days"])
        assert MultigradePlan.query.count() == before_plans
        assert len(enrollments) == 2


def test_suggestion_without_numeric_data_does_not_invent_progress(app, configured_school):
    with app.app_context():
        classes = [
            db.session.get(AcademicClass, configured_school["cm2_id"]),
            db.session.get(AcademicClass, configured_school["ce1_id"]),
        ]
        allowed_subjects = {
            academic_class.id: {subject.id for subject in academic_class.subjects if subject.is_active}
            for academic_class in classes
        }
        suggestion = build_weekly_multigrade_suggestion(
            classes,
            date(2026, 12, 14),
            allowed_subjects,
        )
        assert suggestion["period"] is None
        assert all("Aucune note numérique disponible" in item["data_basis"] for item in suggestion["classes"])
        assert all(not item["has_progress_signal"] for item in suggestion["classes"])


def test_suggestion_requires_a_monday_and_rejects_insufficient_classes(app, configured_school):
    with app.app_context():
        classes, _enrollments, subjects_by_class = _seed_multigrade_progress(configured_school)
        allowed_subjects = {class_id: {subject.id} for class_id, subject in subjects_by_class.items()}
        import pytest

        with pytest.raises(ValueError, match="lundi"):
            build_weekly_multigrade_suggestion(classes, date(2026, 12, 15), allowed_subjects)
        with pytest.raises(ValueError, match="deux classes"):
            build_weekly_multigrade_suggestion(classes[:1], date(2026, 12, 14), allowed_subjects)


def test_director_can_generate_week_preview_without_saving_a_plan(app, configured_school):
    with app.app_context():
        classes, _enrollments, _subjects_by_class = _seed_multigrade_progress(configured_school)
        class_ids = [str(item.id) for item in classes]
        year_id = configured_school["year_id"]
        before_plans = MultigradePlan.query.count()

    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    login = client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": "directeur", "password": "Directeur2026!"},
        follow_redirects=True,
    )
    assert login.status_code == 200
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    assert "Assistant de planification de semaine" in listing.get_data(as_text=True)
    response = client.post(
        "/planificateur-multigrade/suggestion-semaine",
        data={
            "csrf_token": extract_csrf_token(listing.data),
            "year_id": str(year_id),
            "week_start": "2026-12-14",
            "class_ids": class_ids,
        },
    )
    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert "Organisation multigrade de la semaine" in content
    assert "Fractions simples" in content
    assert "Aucun nom ni score individuel" in content
    assert "ÉLÈVE1" not in content and "ÉLÈVE2" not in content
    assert "7,00" not in content and "4,00" not in content
    with app.app_context():
        assert MultigradePlan.query.count() == before_plans


def test_teacher_cannot_generate_suggestion_for_unassigned_class(app, configured_school):
    with app.app_context():
        _, _enrollments, _subjects_by_class = _seed_multigrade_progress(configured_school)
        year_id = configured_school["year_id"]
        class_ids = [str(configured_school["cm2_id"]), str(configured_school["ce1_id"])]

    client = app.test_client()
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": "titulaire_cm2", "password": "Titulaire2026!"},
        follow_redirects=True,
    )
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    response = client.post(
        "/planificateur-multigrade/suggestion-semaine",
        data={
            "csrf_token": extract_csrf_token(listing.data),
            "year_id": str(year_id),
            "week_start": "2026-12-14",
            "class_ids": class_ids,
        },
    )
    assert response.status_code == 403
