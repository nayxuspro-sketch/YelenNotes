import html

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    MultigradePlan,
    MultigradePlanSession,
    TeacherClassAssignment,
    User,
)


def _login(client, username, password):
    page = client.get("/connexion")
    csrf = extract_csrf_token(page.data)
    response = client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": username, "password": password},
        follow_redirects=True,
    )
    assert response.status_code == 200
    return client


def _create_plan(client, csrf, year_id, class_ids):
    return client.post(
        "/planificateur-multigrade",
        data={
            "csrf_token": csrf,
            "year_id": str(year_id),
            "title": "Journée lecture-calcul",
            "plan_date": "2026-11-30",
            "class_ids": [str(class_id) for class_id in class_ids],
        },
        follow_redirects=False,
    )


def test_planner_creates_multigrade_day_and_differentiated_rotation(app, configured_school):
    with app.app_context():
        year_id = configured_school["year_id"]
        class_ids = [configured_school["cm2_id"], configured_school["ce1_id"]]
        db.session.commit()

    client = _login(app.test_client(), "directeur", "Directeur2026!")
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    assert listing.status_code == 200
    assert "Planificateur multigrade" in listing.get_data(as_text=True)
    csrf = extract_csrf_token(listing.data)
    created = _create_plan(client, csrf, year_id, class_ids)
    assert created.status_code == 302
    assert "/planificateur-multigrade/" in created.headers["Location"]

    with app.app_context():
        plan = MultigradePlan.query.one()
        assert plan.title == "Journée lecture-calcul"
        assert len(plan.class_links) == 2
        plan_id = plan.id

    detail = client.get(f"/planificateur-multigrade/{plan_id}")
    csrf = extract_csrf_token(detail.data)
    response = client.post(
        f"/planificateur-multigrade/{plan_id}",
        data={
            "csrf_token": csrf,
            "action": "add_session",
            "start_time": "08:00",
            "end_time": "08:45",
            "subject": "Lecture",
            "shared_activity": "Découverte d'un texte court",
            "teacher_focus_class_id": str(class_ids[0]),
            "teacher_activity": "Lecture guidée et repérage des sons",
            f"activity_{class_ids[0]}": "Relire le texte avec l'enseignant",
            f"activity_{class_ids[1]}": "Lecture autonome et dessin d'un personnage",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    content = html.unescape(response.get_data(as_text=True))
    assert "08:00–08:45" in content
    assert "Lecture guidée et repérage des sons" in content
    assert "Lecture autonome et dessin d'un personnage" in content, content[-3000:]
    with app.app_context():
        assert MultigradePlanSession.query.filter_by(plan_id=plan_id).count() == 1
        session_id = MultigradePlanSession.query.filter_by(plan_id=plan_id).one().id

    detail = client.get(f"/planificateur-multigrade/{plan_id}")
    updated = client.post(
        f"/planificateur-multigrade/{plan_id}",
        data={
            "csrf_token": extract_csrf_token(detail.data),
            "action": "update_session",
            "session_id": str(session_id),
            "start_time": "08:05",
            "end_time": "08:50",
            "subject": "Lecture expressive",
            "shared_activity": "Lecture à voix haute",
            "teacher_focus_class_id": str(class_ids[1]),
            "teacher_activity": "Travail sur la fluidité",
            f"activity_{class_ids[0]}": "Copie autonome de mots-clés",
            f"activity_{class_ids[1]}": "Lecture guidée par l'enseignant",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200
    updated_content = html.unescape(updated.get_data(as_text=True))
    assert "08:05–08:50" in updated_content
    assert "Lecture expressive" in updated_content
    with app.app_context():
        slot = MultigradePlanSession.query.filter_by(plan_id=plan_id).one()
        assert slot.subject == "Lecture expressive"
        assert slot.teacher_focus_class_id == class_ids[1]
        assert len(slot.group_activities) == 2


def test_planner_requires_two_accessible_classes_and_rejects_overlapping_blocks(app, configured_school):
    with app.app_context():
        year_id = configured_school["year_id"]
        class_ids = [configured_school["cm2_id"], configured_school["ce1_id"]]

    client = _login(app.test_client(), "directeur", "Directeur2026!")
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    csrf = extract_csrf_token(listing.data)
    invalid = _create_plan(client, csrf, year_id, class_ids[:1])
    assert invalid.status_code == 200
    assert "Sélectionnez au moins deux classes" in invalid.get_data(as_text=True)
    with app.app_context():
        assert MultigradePlan.query.count() == 0

    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    created = _create_plan(client, extract_csrf_token(listing.data), year_id, class_ids)
    plan_id = int(created.headers["Location"].rsplit("/", 1)[1])
    detail = client.get(f"/planificateur-multigrade/{plan_id}")
    csrf = extract_csrf_token(detail.data)
    first = client.post(
        f"/planificateur-multigrade/{plan_id}",
        data={
            "csrf_token": csrf, "action": "add_session", "start_time": "08:00", "end_time": "08:45",
            "subject": "Calcul", "shared_activity": "Comptage collectif",
        }, follow_redirects=True,
    )
    assert first.status_code == 200
    detail = client.get(f"/planificateur-multigrade/{plan_id}")
    overlap = client.post(
        f"/planificateur-multigrade/{plan_id}",
        data={
            "csrf_token": extract_csrf_token(detail.data), "action": "add_session",
            "start_time": "08:30", "end_time": "09:00", "subject": "Lecture",
            "shared_activity": "Lecture commune",
        }, follow_redirects=True,
    )
    assert overlap.status_code == 200
    assert "chevauche" in overlap.get_data(as_text=True).lower()
    with app.app_context():
        assert MultigradePlanSession.query.filter_by(plan_id=plan_id).count() == 1


def test_teacher_cannot_plan_or_view_unassigned_classes(app, configured_school):
    with app.app_context():
        year_id = configured_school["year_id"]
        cm2_id = configured_school["cm2_id"]
        ce1_id = configured_school["ce1_id"]
        teacher = User.query.filter_by(username="titulaire_cm2").one()
        teacher_id = teacher.id
        db.session.add(TeacherClassAssignment(user_id=teacher_id, class_id=ce1_id, can_edit_grades=True))
        db.session.commit()

    client = _login(app.test_client(), "titulaire_cm2", "Titulaire2026!")
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    assert listing.status_code == 200
    csrf = extract_csrf_token(listing.data)
    created = _create_plan(client, csrf, year_id, [cm2_id, ce1_id])
    assert created.status_code == 302
    with app.app_context():
        assert MultigradePlan.query.count() == 1
        plan_id = MultigradePlan.query.one().id

    # Remove one assignment: both list and detail scope must now deny this mixed-level plan.
    with app.app_context():
        TeacherClassAssignment.query.filter_by(user_id=teacher_id, class_id=ce1_id).delete()
        db.session.commit()
    denied = client.get(f"/planificateur-multigrade/{plan_id}")
    assert denied.status_code == 403


def test_planner_escapes_activity_text_in_print_view(app, configured_school):
    with app.app_context():
        year_id = configured_school["year_id"]
        class_ids = [configured_school["cm2_id"], configured_school["ce1_id"]]

    client = _login(app.test_client(), "directeur", "Directeur2026!")
    listing = client.get(f"/planificateur-multigrade?year_id={year_id}")
    created = _create_plan(client, extract_csrf_token(listing.data), year_id, class_ids)
    plan_id = int(created.headers["Location"].rsplit("/", 1)[1])
    detail = client.get(f"/planificateur-multigrade/{plan_id}")
    csrf = extract_csrf_token(detail.data)
    response = client.post(
        f"/planificateur-multigrade/{plan_id}",
        data={
            "csrf_token": csrf, "action": "add_session", "start_time": "09:00", "end_time": "09:30",
            "subject": "Lecture", "shared_activity": "<script>alert(1)</script>",
        }, follow_redirects=True,
    )
    body = response.get_data(as_text=True)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "<script>alert(1)</script>" not in body
