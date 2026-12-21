from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, AuditLog, PedagogicalVisit, User


def _login(client, username, password):
    page = client.get("/connexion")
    response = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    return response


def test_visit_log_is_shared_and_follow_up_is_audited(app, configured_school):
    client = app.test_client()
    _login(client, "directeur", "Directeur2026!")
    class_id = configured_school["cm2_id"]
    page = client.get(f"/accompagnement-pedagogique?class_id={class_id}")
    assert page.status_code == 200
    assert "pas à noter ou sanctionner le personnel" in page.get_data(as_text=True)

    created = client.post(
        "/accompagnement-pedagogique/ajouter",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "class_id": str(class_id),
            "visit_date": "2026-12-10",
            "purpose": "Accompagnement en lecture",
            "discussion": "Échanges sur la lecture expressive.",
            "agreed_actions": "Préparer une courte lecture guidée.",
            "follow_up_date": "2027-01-10",
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    text = created.get_data(as_text=True)
    assert "Accompagnement en lecture" in text
    assert "Préparer une courte lecture guidée." in text
    assert "Mme SAWADOGO Rasmata" not in text

    with app.app_context():
        visit = PedagogicalVisit.query.one()
        visit_id = visit.id
        assert visit.visit_date == date(2026, 12, 10)
        assert visit.follow_up_status == "TO_FOLLOW"
        assert visit.created_by.full_name == "Directeur Test"

    follow_up = client.post(
        f"/accompagnement-pedagogique/{visit_id}/suivi",
        data={
            "csrf_token": extract_csrf_token(created.data),
            "follow_up_status": "IN_PROGRESS",
            "follow_up_date": "2027-01-15",
            "follow_up_note": "Lecture guidée testée avec le groupe.",
        },
        follow_redirects=True,
    )
    assert follow_up.status_code == 200
    assert "Lecture guidée testée avec le groupe." in follow_up.get_data(as_text=True)
    with app.app_context():
        visit = db.session.get(PedagogicalVisit, visit_id)
        assert visit.follow_up_status == "IN_PROGRESS"
        assert visit.follow_up_date == date(2027, 1, 15)
        assert AuditLog.query.filter_by(action="PEDAGOGICAL_VISIT_CREATE").count() == 1
        assert AuditLog.query.filter_by(action="PEDAGOGICAL_VISIT_FOLLOW_UP").count() == 1


def test_teacher_sees_only_assigned_class_and_can_update_follow_up(app, configured_school):
    class_id = configured_school["cm2_id"]
    with app.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        director_id = User.query.filter_by(username="directeur").one().id
        visit = PedagogicalVisit(
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id,
            class_id=class_id,
            visit_date=date(2026, 12, 1),
            purpose="Échange pédagogique",
            discussion="Discussion visible à la classe autorisée.",
            agreed_actions="Essayer une activité de lecture.",
            created_by_id=director_id,
        )
        db.session.add(visit)
        db.session.commit()
        visit_id = visit.id

    client = app.test_client()
    _login(client, "titulaire_cm2", "Titulaire2026!")
    page = client.get(f"/accompagnement-pedagogique?class_id={class_id}")
    assert page.status_code == 200
    assert "Discussion visible à la classe autorisée." in page.get_data(as_text=True)
    assert "Mettre à jour le suivi" in page.get_data(as_text=True)

    forbidden = client.get(f"/accompagnement-pedagogique?class_id={configured_school['ce1_id']}")
    assert forbidden.status_code == 404

    response = client.post(
        f"/accompagnement-pedagogique/{visit_id}/suivi",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "follow_up_status": "COMPLETED",
            "follow_up_date": "",
            "follow_up_note": "Action réalisée.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Action réalisée." in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(PedagogicalVisit, visit_id).follow_up_status == "COMPLETED"
