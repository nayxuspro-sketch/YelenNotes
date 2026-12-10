from datetime import date

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, AuditLog, Grade, GRADE_NON_SAISIE, Subject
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


def test_configured_subject_can_be_deleted_when_no_grades_reference_it(app, client, configured_school):
    assert _login_admin(client).status_code == 200
    subject_id = configured_school["s_sport_id"]
    page = client.get(f"/classes/{configured_school['cm2_id']}/matieres")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Matières configurées" in html
    assert f"/matieres/{subject_id}/supprimer" in html

    response = client.post(
        f"/matieres/{subject_id}/supprimer",
        data={"csrf_token": extract_csrf_token(page.data)},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "supprimée" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Subject, subject_id) is None
        assert AuditLog.query.filter_by(action="SUBJECT_DELETE", target_id=subject_id).one()


def test_subject_with_grade_history_cannot_be_deleted(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="TEST",
            first_names="Élève",
            sex="F",
            birth_date=date(2015, 4, 12),
            commit=True,
        )
        grade = Grade(
            enrollment_id=enrollment.id,
            period_id=configured_school["t1_id"],
            subject_id=configured_school["s_sport_id"],
            status=GRADE_NON_SAISIE,
            version=1,
        )
        db.session.add(grade)
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get(f"/classes/{configured_school['cm2_id']}/matieres")
    response = client.post(
        f"/matieres/{configured_school['s_sport_id']}/supprimer",
        data={"csrf_token": extract_csrf_token(page.data)},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "des notes ou saisies y sont déjà associées" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Subject, configured_school["s_sport_id"]) is not None
        assert Grade.query.filter_by(subject_id=configured_school["s_sport_id"]).count() == 1
