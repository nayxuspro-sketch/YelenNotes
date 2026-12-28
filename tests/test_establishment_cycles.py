import json

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, CycleDirector, EducationalCycle, EstablishmentSettings, User


def _login_admin(client):
    login_page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(login_page.data)
    return client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token},
        follow_redirects=True,
    )


def test_establishment_cycles_can_be_selected_and_custom_cycles_saved(app, client, configured_school):
    with app.app_context():
        director_user_id = User.query.filter_by(username="directeur").one().id
    assert _login_admin(client).status_code == 200
    page = client.get("/etablissement")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Pré-scolaire" in html
    assert "Primaire" in html
    assert "Post-primaire et Secondaire" in html
    token = extract_csrf_token(page.data)

    response = client.post(
        "/etablissement",
        data={
            "csrf_token": token,
            "country": "Burkina Faso",
            "motto": "La Patrie ou la Mort, nous Vaincrons",
            "establishment_motto": "Excellence",
            "ceb": "CEB de test",
            "school_name": "Établissement de test",
            "school_code": "TEST",
            "locality": "Ouagadougou",
            "address": "Adresse de test",
            "phone": "70000000",
            "email": "test@example.com",
            "educational_cycles": ["prescolaire", "primaire", "post_primaire_secondaire"],
            "custom_cycle_names": ["Formation professionnelle", "Arts et métiers", "Formation professionnelle", ""],
            "selected_custom_cycles": ["Formation professionnelle"],
            "cycle_director_cycle": ["Pré-scolaire", "Primaire", "Post-primaire et Secondaire", "Formation professionnelle"],
            "cycle_director_title": ["La Directrice", "Le Directeur", "Le Proviseur", "Le Directeur de formation"],
            "cycle_director_name": ["Mme Préscolaire", "M. Primaire", "M. Secondaire", "Mme Formation"],
            "cycle_director_user_id": ["", str(director_user_id), "", ""],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "paramètres de l&#39;établissement ont été enregistrés" in response.get_data(as_text=True)

    with app.app_context():
        settings = EstablishmentSettings.get_singleton()
        assert json.loads(settings.educational_cycles_json) == ["prescolaire", "primaire", "post_primaire_secondaire"]
        assert json.loads(settings.custom_cycles_json) == ["Formation professionnelle", "Arts et métiers"]
        assert json.loads(settings.selected_custom_cycles_json) == ["Formation professionnelle"]
        assert json.loads(settings.cycle_directors_json)["Primaire"] == {
            "title": "Le Directeur",
            "name": "M. Primaire",
        }
        primary_cycle = EducationalCycle.query.filter_by(establishment_id=1, name="Primaire").one()
        primary_director = db.session.get(CycleDirector, primary_cycle.id)
        assert primary_cycle.is_active is True
        assert primary_director.title == "Le Directeur"
        assert primary_director.full_name == "M. Primaire"
        assert primary_director.user_id == director_user_id
        db.session.add(
            AcademicClass(
                establishment_id=1,
                school_year_id=configured_school["year_id"],
                name="Classe d'un ancien cycle",
                cycle_name="Ancien cycle",
                director_name="Direction Test",
                titulaire_name="Titulaire Test",
            )
        )
        db.session.commit()
        db.session.expire_all()

    saved_page = client.get("/etablissement")
    saved_html = saved_page.get_data(as_text=True)
    assert 'id="cycle_prescolaire" name="educational_cycles" value="prescolaire" checked' in saved_html
    assert 'id="cycle_primaire" name="educational_cycles" value="primaire" checked' in saved_html
    assert 'name="selected_custom_cycles" value="Formation professionnelle" checked' in saved_html
    assert 'name="selected_custom_cycles" value="Arts et métiers" checked' not in saved_html
    assert 'name="cycle_director_user_id"' in saved_html
    assert "Directeur Test · directeur" in saved_html

    class_page = client.get(f"/classes?year_id={configured_school['year_id']}")
    class_html = class_page.get_data(as_text=True)
    assert "Cycles existants dans l'établissement" in class_html
    for cycle in ("Pré-scolaire", "Primaire", "Post-primaire et Secondaire", "Formation professionnelle", "Ancien cycle"):
        assert cycle in class_html
    assert 'name="cycle_name" value="Formation professionnelle"' in class_html
    assert 'name="cycle_name" value="Ancien cycle"' in class_html
    assert 'name="titulaire_name"' not in class_html
    class_response = client.post(
        "/classes",
        data={
            "csrf_token": extract_csrf_token(class_page.data),
            "year_id": configured_school["year_id"],
            "name": "Classe professionnelle",
            "cycle_name": "Formation professionnelle",
            "level_label": "FP1",
            "director_name": "Direction Test",
            "director_title": "Le Directeur",
            "display_order": "5",
        },
        follow_redirects=True,
    )
    assert class_response.status_code == 200
    with app.app_context():
        created_class = AcademicClass.query.filter_by(name="Classe professionnelle").one()
        assert created_class.cycle_name == "Formation professionnelle"
        assert created_class.cycle_id == EducationalCycle.query.filter_by(name="Formation professionnelle").one().id
        assert created_class.director_title == "Le Directeur de formation"
        assert created_class.director_name == "Mme Formation"
        assert created_class.titulaire_name == ""
