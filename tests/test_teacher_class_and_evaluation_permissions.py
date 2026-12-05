from datetime import date

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    EvaluationPeriod,
    Role,
    SchoolYear,
    TeacherClassAssignment,
    User,
    ROLE_ENSEIGNANT,
)


def _login_teacher(client):
    page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(page.data)
    return client.post(
        "/connexion",
        data={
            "username": "titulaire_cm2",
            "password": "Titulaire2026!",
            "csrf_token": token,
        },
        follow_redirects=True,
    )


def test_teacher_role_has_narrow_class_and_period_permissions(app):
    with app.app_context():
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT).one()
        permission_codes = {rp.permission.code for rp in role.role_permissions}
        assert {"classes.create", "periods.create", "periods.update", "periods.close"} <= permission_codes
        # Le rôle enseignant ne reçoit pas les droits d'administration des années scolaires.
        assert "evaluations.create" not in permission_codes
        assert "evaluations.update" not in permission_codes
        assert "evaluations.manage" not in permission_codes


def test_teacher_can_create_class_and_is_assigned_to_it(app, client, configured_school):
    assert _login_teacher(client).status_code == 200
    page = client.get(f"/classes?year_id={configured_school['year_id']}")
    assert page.status_code == 200
    assert "Créer une classe" in page.get_data(as_text=True)
    response = client.post(
        "/classes",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "year_id": configured_school["year_id"],
            "name": "CM1 B",
            "cycle_name": "Primaire",
            "level_label": "CM1",
            "director_name": "Direction Test",
            "director_title": "Le Directeur",
            "titulaire_name": "Titulaire CM2",
            "display_order": "3",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        academic_class = AcademicClass.query.filter_by(
            school_year_id=configured_school["year_id"], name="CM1 B"
        ).one()
        assignment = TeacherClassAssignment.query.filter_by(
            user_id=configured_school["titulaire_id"], class_id=academic_class.id
        ).one()
        assert academic_class.cycle_name == "Primaire"
        assert assignment.can_edit_grades is True


def test_personnel_cycles_are_derived_from_all_assigned_classes(app, client, configured_school):
    with app.app_context():
        primary_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        primary_class.cycle_name = "Primaire"
        second_cycle_class = AcademicClass(
            establishment_id=1,
            school_year_id=configured_school["year_id"],
            name="6e A",
            cycle_name="Post-primaire et Secondaire",
            level_label="6e",
            director_name="Direction Test",
            director_title="Le Directeur",
            titulaire_name="Titulaire Test",
        )
        db.session.add(second_cycle_class)
        db.session.flush()
        db.session.add(TeacherClassAssignment(
            user_id=configured_school["titulaire_id"],
            class_id=second_cycle_class.id,
            can_edit_grades=True,
        ))
        db.session.commit()
        assigned_cycles = db.session.get(User, configured_school["titulaire_id"]).assigned_cycles
        assert assigned_cycles == ["Post-primaire et Secondaire", "Primaire"]

    login_page = client.get("/connexion", follow_redirects=True)
    client.post(
        "/connexion",
        data={
            "username": "admin",
            "password": "AdminPass2026!",
            "csrf_token": extract_csrf_token(login_page.data),
        },
        follow_redirects=True,
    )
    users_page = client.get("/administration/utilisateurs")
    assert users_page.status_code == 200
    users_html = users_page.get_data(as_text=True)
    assert "Post-primaire et Secondaire" in users_html
    assert "Primaire" in users_html


def test_class_creation_requires_exactly_one_enabled_cycle(app, client, configured_school):
    assert _login_teacher(client).status_code == 200
    page = client.get(f"/classes?year_id={configured_school['year_id']}")
    response = client.post(
        "/classes",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "year_id": configured_school["year_id"],
            "name": "CM1 sans cycle",
            "level_label": "CM1",
            "director_name": "Direction Test",
            "director_title": "Le Directeur",
            "titulaire_name": "Titulaire CM2",
            "display_order": "4",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Cochez exactement un cycle activé" in response.get_data(as_text=True)
    with app.app_context():
        assert AcademicClass.query.filter_by(name="CM1 sans cycle").first() is None


def test_teacher_can_create_and_manage_periods_only_in_assigned_year(app, client, configured_school):
    assert _login_teacher(client).status_code == 200
    page = client.get(f"/periodes?year_id={configured_school['year_id']}")
    assert page.status_code == 200
    page_html = page.get_data(as_text=True)
    assert "Ajouter une période" in page_html
    assert "Modifier" in page_html
    assert "Clôturer" in page_html

    created = client.post(
        "/periodes",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "year_id": configured_school["year_id"],
            "name": "Évaluation de mi-trimestre",
            "short_code": "EMT",
            "display_order": "3",
            "annual_weight": "1",
            "status": "BROUILLON",
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    with app.app_context():
        period = EvaluationPeriod.query.filter_by(
            school_year_id=configured_school["year_id"], short_code="EMT"
        ).one()
        period_id = period.id
        other_year = SchoolYear(
            establishment_id=1,
            label="2025-2026",
            start_date=date(2025, 10, 1),
            end_date=date(2026, 6, 30),
            age_reference_date=date(2025, 10, 1),
        )
        db.session.add(other_year)
        db.session.commit()
        other_year_id = other_year.id

    # Les changements de période restent limités à une année où l'enseignant est affecté.
    edit_page = client.get(f"/periodes?year_id={configured_school['year_id']}")
    edit_response = client.post(
        f"/periodes/{period_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(edit_page.data),
            "name": "Évaluation de mi-trimestre modifiée",
            "short_code": "EMTM",
            "display_order": "3",
            "annual_weight": "1",
            "start_date": "",
            "end_date": "",
        },
        follow_redirects=True,
    )
    assert edit_response.status_code == 200
    with app.app_context():
        assert db.session.get(EvaluationPeriod, period_id).name == "Évaluation de mi-trimestre modifiée"

    close_page = client.get(f"/periodes?year_id={configured_school['year_id']}")
    close_response = client.post(
        f"/periodes/{period_id}/statut",
        data={
            "csrf_token": extract_csrf_token(close_page.data),
            "status": "CLOTUREE",
        },
        follow_redirects=True,
    )
    assert close_response.status_code == 200
    with app.app_context():
        assert db.session.get(EvaluationPeriod, period_id).status == "CLOTUREE"

    other_year_page = client.get(f"/periodes?year_id={other_year_id}")
    assert other_year_page.status_code == 200
    assert "Ajouter une période" not in other_year_page.get_data(as_text=True)
    denied = client.post(
        "/periodes",
        data={
            "csrf_token": extract_csrf_token(other_year_page.data),
            "year_id": other_year_id,
            "name": "Période hors affectation",
            "short_code": "PH",
            "display_order": "1",
            "annual_weight": "1",
        },
    )
    assert denied.status_code == 403

    # La création d'une année scolaire entière reste réservée aux rôles administratifs.
    year_page = client.get("/annees-scolaires")
    year_denied = client.post(
        "/annees-scolaires",
        data={
            "csrf_token": extract_csrf_token(year_page.data),
            "label": "2028-2029",
        },
    )
    assert year_denied.status_code == 403
