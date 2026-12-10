from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    EstablishmentSettings,
    EducationalLevel,
    ROLE_ENSEIGNANT,
    Subject,
    TeacherClassAssignment,
    Titulaire,
    TitulaireCycle,
    User,
)
from yelen_notes.services.cycle_registry import ensure_educational_cycle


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


def test_subject_cycle_filters_teacher_choices_and_required_fields(app, client, configured_school):
    with app.app_context():
        settings = EstablishmentSettings.get_singleton()
        settings.educational_cycles_json = '["primaire", "post_primaire_secondaire"]'
        primary_cycle = ensure_educational_cycle(1, "Primaire", is_active=True)
        secondary_cycle = ensure_educational_cycle(1, "Post-primaire et Secondaire", is_active=True)
        primary_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        primary_class.cycle_name = "Primaire"
        secondary_class = AcademicClass(
            establishment_id=1,
            school_year_id=configured_school["year_id"],
            name="6e A",
            cycle_name="Post-primaire et Secondaire",
            level_label="6e",
            director_name="Direction Test",
            titulaire_name="M. Enseignant secondaire",
        )
        secondary_teacher = User(
            username="teacher_secondary",
            full_name="M. Enseignant secondaire",
            role=ROLE_ENSEIGNANT,
            is_active=True,
        )
        secondary_teacher.set_password("TeacherPass2026!")
        primary_titulaire = Titulaire(
            establishment_id=1,
            full_name="Titulaire CM2",
            sex="H",
            cycle_names_json='["Primaire"]',
        )
        secondary_titulaire = Titulaire(
            establishment_id=1,
            full_name="M. Enseignant secondaire",
            sex="H",
            cycle_names_json='["Post-primaire et Secondaire"]',
        )
        db.session.add_all([secondary_class, secondary_teacher, primary_titulaire, secondary_titulaire])
        db.session.flush()
        db.session.add_all(
            [
                TitulaireCycle(titulaire_id=primary_titulaire.id, cycle_id=primary_cycle.id),
                TitulaireCycle(titulaire_id=secondary_titulaire.id, cycle_id=secondary_cycle.id),
            ]
        )
        db.session.add(
            TeacherClassAssignment(
                user_id=secondary_teacher.id,
                class_id=secondary_class.id,
                can_edit_grades=True,
            )
        )
        db.session.commit()
        secondary_teacher_id = secondary_titulaire.id
        primary_teacher_id = primary_titulaire.id
        class_id = primary_class.id

    assert _login_admin(client).status_code == 200
    page = client.get(f"/classes/{class_id}/matieres")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'name="cycle_name" value="Primaire"' in html
    assert 'name="cycle_name" value="Post-primaire et Secondaire"' in html
    assert 'id="subject-level" name="level_label" required' in html
    assert 'id="subject-teacher" name="titulaire_id" required' in html
    assert "Nom abrégé de la matière" in html

    primary_teachers = client.get(
        f"/classes/{class_id}/matieres/enseignants?cycle=Primaire"
    ).get_json()["teachers"]
    secondary_teachers = client.get(
        f"/classes/{class_id}/matieres/enseignants?cycle=Post-primaire%20et%20Secondaire"
    ).get_json()["teachers"]
    assert [teacher["id"] for teacher in primary_teachers] == [primary_teacher_id]
    assert [teacher["id"] for teacher in secondary_teachers] == [secondary_teacher_id]

    form_data = {
        "csrf_token": extract_csrf_token(page.data),
        "name": "Sciences",
        "cycle_name": "Primaire",
        "level_label": "CM2",
        "titulaire_id": str(secondary_teacher_id),
        "min_score": "0",
        "max_score": "10",
        "reference_scale": "10",
        "coefficient": "1",
    }
    client.post(f"/classes/{class_id}/matieres", data=form_data, follow_redirects=True)
    with app.app_context():
        assert Subject.query.filter_by(class_id=class_id, name="Sciences").first() is None

    form_data["titulaire_id"] = str(primary_teacher_id)
    form_data["short_label"] = "Sciences"
    response = client.post(
        f"/classes/{class_id}/matieres", data=form_data, follow_redirects=True
    )
    assert response.status_code == 200
    with app.app_context():
        subject = Subject.query.filter_by(class_id=class_id, name="Sciences").one()
        assert subject.cycle_name == "Primaire"
        assert subject.cycle_id is not None
        assert subject.educational_cycle.name == "Primaire"
        assert subject.level_label == "CM2"
        assert subject.level_id is not None
        assert db.session.get(EducationalLevel, subject.level_id).name == "CM2"
        assert subject.titulaire_id == primary_teacher_id
        assert subject.teacher_id is None
        assert subject.short_label == "Sciences"
