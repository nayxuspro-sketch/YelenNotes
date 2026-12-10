import json

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import EstablishmentSettings, Titulaire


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


def test_titulars_can_be_created_and_updated_with_multiple_cycles(app, client, configured_school):
    with app.app_context():
        settings = EstablishmentSettings.get_singleton()
        settings.educational_cycles_json = '["primaire", "prescolaire"]'
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get("/titulaires")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Gestion des Titulaires" in html
    assert "Gestion de Classe" in html
    assert 'name="full_name"' in html
    assert 'name="sex"' in html
    assert 'name="cycle_names" value="Primaire"' in html
    assert 'name="cycle_names" value="Pré-scolaire"' in html
    assert "Gestion de Classe" in html and "Gestion des Titulaires" in html

    response = client.post(
        "/titulaires",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "full_name": "Mme ZONGO Aïssata",
            "sex": "F",
            "cycle_names": ["Primaire", "Pré-scolaire"],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        titulaire = Titulaire.query.filter_by(full_name="Mme ZONGO Aïssata").one()
        titulaire_id = titulaire.id
        assert titulaire.sex == "F"
        assert json.loads(titulaire.cycle_names_json) == ["Primaire", "Pré-scolaire"]
        assert {cycle.name for cycle in titulaire.cycles} == {"Primaire", "Pré-scolaire"}

    updated_page = client.get("/titulaires")
    response = client.post(
        f"/titulaires/{titulaire_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(updated_page.data),
            "full_name": "M. ZONGO Aïssata",
            "sex": "H",
            "cycle_names": ["Primaire"],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        titulaire = db.session.get(Titulaire, titulaire_id)
        assert titulaire.full_name == "M. ZONGO Aïssata"
        assert titulaire.sex == "H"
        assert json.loads(titulaire.cycle_names_json) == ["Primaire"]
        assert titulaire.is_active is False
