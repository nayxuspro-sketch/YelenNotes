from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass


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


def test_class_management_no_longer_assigns_a_titulaire(app, client, configured_school):
    assert _login(client, "directeur", "Directeur2026!").status_code == 200
    class_id = configured_school["cm2_id"]
    page = client.get(f"/classes?year_id={configured_school['year_id']}")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Modifier la classe" in html
    assert "Changer le titulaire" not in html
    assert 'name="titulaire_name"' not in html
    assert 'for="titulaire_name"' not in html

    updated_class = client.post(
        f"/classes/{class_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "name": "CM2 A rénovée",
            "cycle_name": "Primaire",
            "level_label": "CM2",
            "director_name": "Directeur rénové",
            "director_title": "Le Directeur",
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
        # Les données historiques sont conservées mais ne sont plus modifiables ici.
        assert changed.titulaire_name == "Mme SAWADOGO Rasmata"

    retired_endpoint = client.post(
        f"/classes/{class_id}/titulaire",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "titulaire_name": "M. OUÉDRAOGO Issa",
        },
    )
    assert retired_endpoint.status_code == 404
