from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EvaluationPeriod, Subject, User
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.student_service import create_and_enroll_student


def _login(client):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "username": "admin",
            "password": "AdminPass2026!",
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_average_distribution_sheet_counts_students_by_range_and_gender(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        second_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        academic_class.cycle_name = "Primaire"
        second_class.cycle_name = "Primaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subjects = [
            db.session.get(Subject, configured_school[key])
            for key in ("s_lec_id", "s_calc_id", "s_sport_id")
        ]
        admin = db.session.get(User, configured_school["admin_id"])

        for last_name, first_names, sex, target_average in (
            ("DIALLO", "Awa", "F", Decimal("2")),
            ("KABORE", "Mariam", "F", Decimal("6")),
            ("TRAORE", "Issa", "M", Decimal("9")),
        ):
            enrollment = create_and_enroll_student(
                academic_class=academic_class,
                last_name=last_name,
                first_names=first_names,
                sex=sex,
                birth_date=date(2015, 8, 8),
            )
            for subject in subjects:
                raw_score = target_average * Decimal(subject.max_score) / Decimal("10")
                upsert_single_grade(
                    enrollment=enrollment,
                    period=period,
                    subject=subject,
                    raw_input=str(raw_score),
                    actor=admin,
                )

    _login(client)
    context = f"class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    entry = client.get("/notes?" + context)
    assert entry.status_code == 200
    assert "Répartition des moyennes" in entry.get_data(as_text=True)

    query = (
        context + "&range_min=0&range_max=5&range_min=5&range_max=10"
    )
    response = client.get("/notes/repartition-moyennes?" + query)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Répartition des effectifs" in html
    assert "CM2 A" in html and "CE1" in html and "Premier Trimestre" in html
    assert '<option value="primaire" selected>Primaire</option>' in html
    assert "0 – 5 / 10" in html and "5 – 10 / 10" in html
    assert '<td class="count-cell girls-count">1</td>' in html
    assert '<td class="count-cell girls-count">1</td><td class="count-cell boys-count">1</td>' in html
    assert '<tr class="class-total"><th>TOTAL DE LA CLASSE</th><td>2</td><td>1</td><td>0</td><td>3</td></tr>' in html
    assert "Imprimer la fiche A4" in html
    assert "background:#fff!important;color:#17394d!important" in html


def test_average_distribution_sheet_rejects_overlapping_ranges(app, client, configured_school):
    _login(client)
    query = (
        f"class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        "&range_min=0&range_max=6&range_min=5&range_max=10"
    )
    response = client.get("/notes/repartition-moyennes?" + query)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Les tranches ne doivent pas se chevaucher." in html
    assert '<main class="distribution-sheet">' not in html
