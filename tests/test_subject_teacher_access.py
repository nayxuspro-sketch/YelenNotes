from decimal import Decimal
from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EvaluationPeriod, Subject, User
from yelen_notes.services.student_service import create_and_enroll_student


def _login(client, username="titulaire_cm2", password="Titulaire2026!"):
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


def test_secondary_teacher_sees_and_updates_only_assigned_subjects(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        taught_subject = db.session.get(Subject, configured_school["s_lec_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        taught_subject.teacher_id = teacher.id
        other_subject = Subject(
            class_id=academic_class.id,
            name="Histoire non enseignée",
            cycle_name=academic_class.cycle_name,
            coefficient=Decimal("1"),
            min_score=Decimal("0"),
            max_score=Decimal("20"),
            reference_scale=Decimal("20"),
            display_order=99,
        )
        db.session.add(other_subject)
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="SAWADOGO",
            first_names="Issa",
            sex="M",
            birth_date=date(2015, 4, 12),
        )
        db.session.commit()
        own_subject_id = taught_subject.id
        other_subject_id = other_subject.id
        enrollment_id = enrollment.id
        class_id = academic_class.id
        period_id = period.id

    assert _login(client).status_code == 200
    notes_page = client.get(f"/notes?class_id={class_id}&period_id={period_id}")
    assert notes_page.status_code == 200
    notes_html = notes_page.get_data(as_text=True)
    assert "Lecture" in notes_html
    assert "Histoire non enseignée" not in notes_html
    assert "Toutes mes matières" in notes_html
    assert "Matières & barèmes" not in notes_html
    assert "Moy. prov." not in notes_html

    # La saisie d'une matière qui n'est pas attribuée à l'enseignant est refusée côté serveur.
    forbidden = client.post(
        "/notes/api/cellule",
        json={
            "enrollment_id": enrollment_id,
            "period_id": period_id,
            "subject_id": other_subject_id,
            "value": "12",
        },
        headers={"X-CSRFToken": extract_csrf_token(notes_page.data)},
    )
    assert forbidden.status_code == 403

    allowed = client.post(
        "/notes/api/cellule",
        json={
            "enrollment_id": enrollment_id,
            "period_id": period_id,
            "subject_id": own_subject_id,
            "value": "8",
        },
        headers={"X-CSRFToken": extract_csrf_token(notes_page.data)},
    )
    assert allowed.status_code == 200, allowed.get_json()
    response_data = allowed.get_json()
    assert "student_summary" not in response_data
    assert response_data["subject_summary"]["subject_count"] == 1

    # Les dossiers, matières de la classe et appréciations globales ne sont pas exposés.
    assert client.get(f"/eleves/{enrollment_id}").status_code == 403
    assert client.get(f"/classes/{class_id}/matieres").status_code == 403
    assert client.get(f"/notes/observations?class_id={class_id}&period_id={period_id}").status_code == 403
    students_page = client.get(f"/eleves?class_id={class_id}")
    assert "SAWADOGO" not in students_page.get_data(as_text=True)
    report = client.get(f"/resultats/releve?class_id={class_id}&period_id={period_id}")
    assert report.status_code == 200
    assert "SAWADOGO" not in report.get_data(as_text=True)
