import json
from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    EstablishmentSettings,
    EvaluationPeriod,
    Subject,
    User,
)
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.student_service import create_and_enroll_student


def _login(client, username, password):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "username": username,
            "password": password,
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_primary_class_balance_has_offline_analysis_and_two_signatories(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Primaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        admin = db.session.get(User, configured_school["admin_id"])
        settings = EstablishmentSettings.get_singleton()
        settings.cycle_directors_json = json.dumps(
            {"Primaire": {"title": "Responsable pédagogique", "name": "Mme Cycle Test"}}
        )
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Aïcha",
            sex="F",
            birth_date=date(2015, 2, 10),
        )
        for subject_id, mark in (
            (configured_school["s_lec_id"], "2"),
            (configured_school["s_calc_id"], "4"),
            (configured_school["s_sport_id"], "2"),
        ):
            subject = db.session.get(Subject, subject_id)
            upsert_single_grade(
                enrollment=enrollment,
                period=period,
                subject=subject,
                raw_input=mark,
                actor=admin,
            )

    _login(client, "admin", "AdminPass2026!")
    response = client.get(
        "/notes/bilan-trimestriel"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    html = response.data.decode("utf-8")
    assert response.status_code == 200
    assert "BILAN TRIMESTRIEL DE LA CLASSE" in html
    assert "Moteur expert pédagogique local hors ligne" not in html
    assert "Résultats individuels et classement" in html
    assert "Total pondéré" in html
    assert "Récapitulatif des résultats" in html
    assert "Prioriser un diagnostic" in html
    assert "Titulaire de la classe" in html
    assert "Mme SAWADOGO Rasmata" in html
    assert "Responsable pédagogique" in html
    assert "Responsable du cycle" not in html
    assert "Mme Cycle Test" in html
    assert "Imprimer le bilan" in html
    assert 'counter(page) " / " counter(pages)' in html


def test_secondary_class_balance_only_has_cycle_signatory(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        settings = EstablishmentSettings.get_singleton()
        settings.cycle_directors_json = json.dumps(
            {"Post-primaire et Secondaire": {"title": "Coordonnateur", "name": "M. Cycle Test"}}
        )
        db.session.commit()

    _login(client, "admin", "AdminPass2026!")
    response = client.get(
        "/notes/bilan-trimestriel"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    html = response.data.decode("utf-8")
    assert response.status_code == 200
    assert "Coordonnateur" in html
    assert "Responsable du cycle" not in html
    assert "M. Cycle Test" in html
    assert "Titulaire de la classe" not in html


def test_subject_limited_teacher_cannot_open_full_class_balance(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        teacher = db.session.get(User, configured_school["titulaire_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        subject.teacher_id = teacher.id
        db.session.commit()

    _login(client, "titulaire_cm2", "Titulaire2026!")
    response = client.get(
        "/notes/bilan-trimestriel"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert response.status_code == 403
