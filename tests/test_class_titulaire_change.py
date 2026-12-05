from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, AuditLog


def _login(client, username, password):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )


def test_director_can_change_class_titulaire_from_classes_screen(app, client, configured_school):
    assert _login(client, "directeur", "Directeur2026!").status_code == 200
    class_id = configured_school["cm2_id"]
    page = client.get(f"/classes?year_id={configured_school['year_id']}")
    assert page.status_code == 200
    assert "Changer le titulaire" in page.get_data(as_text=True)
    assert "Modifier la classe" in page.get_data(as_text=True)

    updated_class = client.post(
        f"/classes/{class_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "name": "CM2 A rénovée",
            "cycle_name": "Primaire",
            "level_label": "CM2",
            "director_name": "Directeur rénové",
            "director_title": "Le Directeur",
            "titulaire_name": "Mme SAWADOGO Rasmata",
            "display_order": "2",
            "is_active": "1",
        },
        follow_redirects=True,
    )
    assert updated_class.status_code == 200
    with app.app_context():
        changed = db.session.get(AcademicClass, class_id)
        assert changed.name == "CM2 A rénovée"
        assert changed.cycle_name == "Primaire"
        assert changed.director_name == "Directeur rénové"
        assert changed.display_order == 2

    updated = client.post(
        f"/classes/{class_id}/titulaire",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "titulaire_name": "M. OUÉDRAOGO Issa",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200
    assert "Titulaire de « CM2 A rénovée » mis à jour." in updated.get_data(as_text=True)
    with app.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        assert academic_class.titulaire_name == "M. OUÉDRAOGO Issa"
        audit = AuditLog.query.filter_by(
            action="CLASS_TITULAR_UPDATE", target_type="AcademicClass", target_id=class_id
        ).first()
        assert audit is not None


def test_teacher_cannot_change_titulaire_and_blank_name_is_rejected(app, configured_school):
    teacher_client = app.test_client()
    login_page = teacher_client.get("/connexion", follow_redirects=True)
    teacher_client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(login_page.data),
            "username": "titulaire_cm2",
            "password": "Titulaire2026!",
        },
        follow_redirects=True,
    )
    teacher_page = teacher_client.get(f"/classes?year_id={configured_school['year_id']}")
    denied = teacher_client.post(
        f"/classes/{configured_school['cm2_id']}/titulaire",
        data={
            "csrf_token": extract_csrf_token(teacher_page.data),
            "titulaire_name": "Autre titulaire",
        },
    )
    assert denied.status_code == 403

    director_client = app.test_client()
    _login(director_client, "directeur", "Directeur2026!")
    page = director_client.get(f"/classes?year_id={configured_school['year_id']}")
    rejected = director_client.post(
        f"/classes/{configured_school['cm2_id']}/titulaire",
        data={"csrf_token": extract_csrf_token(page.data), "titulaire_name": "   "},
        follow_redirects=True,
    )
    assert rejected.status_code == 200
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        assert academic_class.titulaire_name == "Mme SAWADOGO Rasmata"
