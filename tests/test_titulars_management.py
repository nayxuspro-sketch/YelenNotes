import json

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    EstablishmentSettings,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    Role,
    Titulaire,
    User,
    UserRole,
)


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
    assert 'name="is_class_titular"' in html
    assert 'name="user_id"' in html
    assert "Est Titulaire de classe" in html
    assert "Gestion de Classe" in html and "Gestion des Titulaires" in html

    response = client.post(
        "/titulaires",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "full_name": "Mme ZONGO Aïssata",
            "sex": "F",
            "cycle_names": ["Primaire", "Pré-scolaire"],
            "user_id": str(configured_school["titulaire_id"]),
            "is_class_titular": "1",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        titulaire = Titulaire.query.filter_by(full_name="Mme ZONGO Aïssata").one()
        titulaire_id = titulaire.id
        assert titulaire.sex == "F"
        assert titulaire.user_id == configured_school["titulaire_id"]
        assert titulaire.is_class_titular is True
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


def test_primary_network_teacher_account_can_be_linked_as_titular(app, client, configured_school):
    with app.app_context():
        settings = EstablishmentSettings.get_singleton()
        settings.educational_cycles_json = '["primaire"]'
        network_teacher = User(
            username="jacques.lompo",
            full_name="LOMPO Jacques",
            role=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
            establishment_id=1,
            is_active=True,
        )
        network_teacher.set_password("JacquesPass2026!")
        db.session.add(network_teacher)
        db.session.flush()
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU).one()
        db.session.add(UserRole(user_id=network_teacher.id, role_id=role.id))
        db.session.commit()
        network_teacher_id = network_teacher.id

    assert _login_admin(client).status_code == 200
    page = client.get("/titulaires")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "LOMPO Jacques · jacques.lompo" in html
    assert "rôles enseignant primaire et secondaire du réseau sont reconnus" in html

    response = client.post(
        "/titulaires",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "full_name": "LOMPO Jacques",
            "sex": "H",
            "cycle_names": ["Primaire"],
            "user_id": str(network_teacher_id),
            "is_class_titular": "1",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        titulaire = Titulaire.query.filter_by(full_name="LOMPO Jacques").one()
        assert titulaire.user_id == network_teacher_id
        assert titulaire.is_class_titular is True


def test_class_titular_flag_is_restricted_to_primary_cycle(app, client, configured_school):
    with app.app_context():
        settings = EstablishmentSettings.get_singleton()
        settings.educational_cycles_json = '["primaire", "post_primaire_secondaire"]'
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get("/titulaires")
    response = client.post(
        "/titulaires",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "full_name": "M. ENSEIGNANT Secondaire",
            "sex": "H",
            "cycle_names": ["Post-primaire et Secondaire"],
            "user_id": str(configured_school["titulaire_id"]),
            "is_class_titular": "1",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Un titulaire de classe doit être associé au cycle Primaire." in response.get_data(as_text=True)
    with app.app_context():
        assert Titulaire.query.filter_by(full_name="M. ENSEIGNANT Secondaire").count() == 0
