from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EvaluationPeriod, Subject, User
from yelen_notes.services.student_service import create_and_enroll_student
from yelen_notes.services.grade_service import upsert_single_grade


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


def test_grade_entry_offers_teacher_signed_printable_subject_sheet(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        subject.teacher_id = teacher.id
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2015, 8, 8),
        )
        upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input="8.5",
            actor=teacher,
        )

    _login(client, "admin", "AdminPass2026!")
    entry = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    assert entry.status_code == 200
    assert b"Imprimer le relev\xc3\xa9 de Lecture" in entry.data

    sheet = client.get(
        "/notes/releve/imprimer"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    html = sheet.data.decode("utf-8")
    assert sheet.status_code == 200
    assert "DIALLO Fatou" in html
    assert "8,5" in html
    assert "Titulaire CM2" in html
    assert "Imprimer la fiche" in html


def test_grade_sheet_rejects_subject_from_another_class(app, client, configured_school):
    with app.app_context():
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        subject_id = subject.id

    _login(client, "admin", "AdminPass2026!")
    response = client.get(
        "/notes/releve/imprimer"
        f"?class_id={configured_school['ce1_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={subject_id}"
    )
    assert response.status_code == 403
