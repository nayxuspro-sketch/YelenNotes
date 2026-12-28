"""Tests fonctionnels du module emplois du temps réservé au réseau multiposte."""

from datetime import date

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_SUPER_ADMIN,
    AcademicClass,
    EstablishmentSettings,
    LicenseFeatureAvailability,
    TeacherClassAssignment,
    TimetableEntry,
    User,
    utcnow_naive,
)
from yelen_notes.services.license_feature_service import is_feature_enabled
from yelen_notes.services.license_service import LicenseEvaluation
from yelen_notes.models import LICENSE_MONOPOSTE, LICENSE_MULTIPOSTE


def _login_admin(client):
    login = client.get("/connexion")
    token = extract_csrf_token(login.data)
    return client.post(
        "/connexion",
        data={"csrf_token": token, "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )


def _slot(class_id, year_id, csrf, *, start="08:00", end="09:00", teacher_id="", room=""):
    return {
        "csrf_token": csrf,
        "year_id": str(year_id),
        "cycle": "primaire",
        "class_id": str(class_id),
        "weekday": "0",
        "start_time": start,
        "end_time": end,
        "subject_id": "",
        "activity": "Lecture guidée",
        "teacher_id": str(teacher_id),
        "room": room,
        "notes": "",
    }


def test_timetable_feature_is_hard_gated_to_network_license(app):
    with app.app_context():
        db.session.add(
            LicenseFeatureAvailability(
                license_type=LICENSE_MONOPOSTE,
                feature_code="timetables",
                is_enabled=True,
                updated_at=utcnow_naive(),
            )
        )
        db.session.commit()
        assert not is_feature_enabled("timetables", LICENSE_MONOPOSTE)
        assert is_feature_enabled("timetables", LICENSE_MULTIPOSTE)


def test_super_admin_deployment_edition_sees_timetable_navigation(app, client, monkeypatch):
    app.config["SERVER_MODE"] = "multiposte"
    evaluation = LicenseEvaluation(
        is_deployment_edition=True,
        allowed=True,
        status_code="VALID",
        status_label="Version de déploiement (Super Admin)",
        reason="Édition de déploiement valide.",
        current_machine_fingerprint="YNM-TEST",
        hostname="test-host",
        os_label="test",
    )
    monkeypatch.setattr("yelen_notes.evaluate_runtime_license", lambda *args, **kwargs: evaluation)

    with app.app_context():
        super_admin = User(
            username="superadmin_timetables",
            full_name="Super Administrateur Test",
            role=ROLE_SUPER_ADMIN,
            is_active=True,
        )
        super_admin.set_password("SuperAdminTimetables2026!")
        db.session.add(super_admin)
        db.session.commit()

    login_page = client.get("/connexion")
    login = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(login_page.data),
            "username": "superadmin_timetables",
            "password": "SuperAdminTimetables2026!",
        },
        follow_redirects=True,
    )
    assert login.status_code == 200

    timetable_page = client.get("/emplois-temps")
    assert timetable_page.status_code == 200
    assert 'href="/emplois-temps"' in timetable_page.get_data(as_text=True)


def test_teacher_timetable_print_filter_matches_teacher_and_selected_class(
    app, client, configured_school, network_license
):
    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        ce1 = db.session.get(AcademicClass, configured_school["ce1_id"])
        cm2.cycle_name = ce1.cycle_name = "Primaire"
        settings = EstablishmentSettings.get_singleton()
        settings.locality = "Ouagadougou"
        settings.cycle_directors_json = (
            '{"Primaire":{"title":"Responsable du cycle primaire",'
            '"name":"Mme Awa SAWADOGO"}}'
        )
        db.session.add(
            TeacherClassAssignment(
                user_id=configured_school["titulaire_id"],
                class_id=ce1.id,
                can_edit_grades=True,
            )
        )
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire&class_id={configured_school['cm2_id']}"
    )
    csrf = extract_csrf_token(page.data)

    cm2_lesson = _slot(
        configured_school["cm2_id"], configured_school["year_id"], csrf,
        start="08:00", end="09:00", teacher_id=configured_school["titulaire_id"],
    )
    cm2_lesson["activity"] = "Lecture CM2"
    assert client.post("/emplois-temps/enregistrer", data=cm2_lesson, follow_redirects=True).status_code == 200

    unassigned = _slot(
        configured_school["cm2_id"], configured_school["year_id"], csrf,
        start="09:00", end="10:00",
    )
    unassigned["activity"] = "Activité sans enseignant"
    assert client.post("/emplois-temps/enregistrer", data=unassigned, follow_redirects=True).status_code == 200

    ce1_lesson = _slot(
        configured_school["ce1_id"], configured_school["year_id"], csrf,
        start="10:00", end="11:00", teacher_id=configured_school["titulaire_id"],
    )
    ce1_lesson["activity"] = "Calcul CE1"
    assert client.post("/emplois-temps/enregistrer", data=ce1_lesson, follow_redirects=True).status_code == 200

    teacher_url = (
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire"
        f"&teacher_id={configured_school['titulaire_id']}&class_id={configured_school['cm2_id']}"
    )
    cm2_page = client.get(teacher_url)
    cm2_text = cm2_page.get_data(as_text=True)
    assert cm2_page.status_code == 200
    assert "Titulaire CM2" in cm2_text
    assert "Responsable du cycle primaire" in cm2_text
    assert "Mme Awa SAWADOGO" in cm2_text
    assert "Fait à <b>Ouagadougou</b>, le" in cm2_text
    assert date.today().strftime("%d/%m/%Y") in cm2_text
    assert cm2_text.index("Fait à") < cm2_text.index("Responsable du cycle primaire") < cm2_text.index("Mme Awa SAWADOGO")
    assert ".tt-signature-block i{width:85%;height:14mm" in cm2_text
    assert "Lecture CM2" in cm2_text
    assert "Activité sans enseignant" not in cm2_text
    assert "Calcul CE1" not in cm2_text

    ce1_page = client.get(teacher_url.replace(
        f"class_id={configured_school['cm2_id']}",
        f"class_id={configured_school['ce1_id']}",
    ))
    ce1_text = ce1_page.get_data(as_text=True)
    assert ce1_page.status_code == 200
    assert "Calcul CE1" in ce1_text
    assert "Lecture CM2" not in ce1_text


def test_primary_timetable_create_and_conflict_rejection(
    app, client, configured_school, network_license
):
    with app.app_context():
        cls = db.session.get(AcademicClass, configured_school["cm2_id"])
        cls.cycle_name = "Primaire"
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire&class_id={configured_school['cm2_id']}"
    )
    assert page.status_code == 200
    page_text = page.get_data(as_text=True)
    assert "Lundi" in page_text
    assert "tt-print-masthead" in page_text
    assert "EMPLOI DU TEMPS" in page_text
    assert 'counter(pages)' in page_text
    assert "size:A4 landscape;margin:6mm 6mm 10mm" in page_text
    assert ".tt-week{grid-template-columns:repeat(6,minmax(0,1fr))" in page_text
    assert ".tt-entry-title{font-size:9pt;line-height:1.2}" in page_text
    assert ".tt-entry-teacher,.tt-entry-room,.tt-entry>p{margin-top:.5mm;font-size:7.5pt" in page_text
    assert "break-inside:avoid;page-break-inside:avoid" in page_text
    csrf = extract_csrf_token(page.data)

    first = client.post(
        "/emplois-temps/enregistrer",
        data=_slot(configured_school["cm2_id"], configured_school["year_id"], csrf),
        follow_redirects=True,
    )
    assert first.status_code == 200
    assert "Créneau enregistré" in first.get_data(as_text=True)

    conflict = client.post(
        "/emplois-temps/enregistrer",
        data=_slot(configured_school["cm2_id"], configured_school["year_id"], csrf, start="08:30", end="09:30"),
        follow_redirects=True,
    )
    assert conflict.status_code == 200
    assert "déjà" in conflict.get_data(as_text=True)
    with app.app_context():
        assert TimetableEntry.query.filter_by(class_id=configured_school["cm2_id"]).count() == 1


def test_post_secondary_teacher_print_shows_all_classes_together_by_day(
    app, client, configured_school, network_license
):
    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        ce1 = db.session.get(AcademicClass, configured_school["ce1_id"])
        cm2.cycle_name = ce1.cycle_name = "Post-primaire et Secondaire"
        db.session.add(
            TeacherClassAssignment(
                user_id=configured_school["titulaire_id"],
                class_id=ce1.id,
                can_edit_grades=True,
            )
        )
        db.session.commit()

    assert _login_admin(client).status_code == 200
    page = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=post_secondaire"
    )
    csrf = extract_csrf_token(page.data)
    cm2_lesson = _slot(
        configured_school["cm2_id"], configured_school["year_id"], csrf,
        start="08:00", end="09:00", teacher_id=configured_school["titulaire_id"],
    )
    cm2_lesson.update({"cycle": "post_secondaire", "activity": "Cours CM2"})
    assert client.post("/emplois-temps/enregistrer", data=cm2_lesson, follow_redirects=True).status_code == 200

    ce1_lesson = _slot(
        configured_school["ce1_id"], configured_school["year_id"], csrf,
        start="09:00", end="10:00", teacher_id=configured_school["titulaire_id"],
    )
    ce1_lesson.update({"cycle": "post_secondaire", "activity": "Cours CE1"})
    assert client.post("/emplois-temps/enregistrer", data=ce1_lesson, follow_redirects=True).status_code == 200

    schedule = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=post_secondaire"
        f"&teacher_id={configured_school['titulaire_id']}"
    )
    text = schedule.get_data(as_text=True)
    assert schedule.status_code == 200
    assert "Toutes les classes" in text
    assert 'value="all" selected' in text
    assert "Cours CM2" in text
    assert "Cours CE1" in text
    assert '<span class="tt-entry-class">CM2 A</span>' in text
    assert '<span class="tt-entry-class">CE1</span>' in text


def test_timetable_detects_teacher_overlap_across_classes(
    app, client, configured_school, network_license
):
    with app.app_context():
        first_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        second_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        first_class.cycle_name = second_class.cycle_name = "Primaire"
        db.session.add(
            TeacherClassAssignment(
                user_id=configured_school["titulaire_id"],
                class_id=second_class.id,
                can_edit_grades=True,
            )
        )
        db.session.commit()

    _login_admin(client)
    page = client.get(f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire")
    csrf = extract_csrf_token(page.data)
    initial = client.post(
        "/emplois-temps/enregistrer",
        data=_slot(
            configured_school["cm2_id"],
            configured_school["year_id"],
            csrf,
            teacher_id=configured_school["titulaire_id"],
        ),
        follow_redirects=True,
    )
    assert initial.status_code == 200

    conflict = client.post(
        "/emplois-temps/enregistrer",
        data=_slot(
            configured_school["ce1_id"],
            configured_school["year_id"],
            csrf,
            start="08:30",
            end="09:30",
            teacher_id=configured_school["titulaire_id"],
        ),
        follow_redirects=True,
    )
    assert conflict.status_code == 200
    assert "déjà affecté(e)" in conflict.get_data(as_text=True)
    with app.app_context():
        assert TimetableEntry.query.count() == 1


def test_timetable_supports_post_primary_secondary_cycle(app, client, configured_school, network_license):
    with app.app_context():
        cls = db.session.get(AcademicClass, configured_school["cm2_id"])
        cls.cycle_name = "Post-primaire et Secondaire"
        db.session.commit()
    _login_admin(client)
    page = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=post_secondaire&class_id={configured_school['cm2_id']}"
    )
    assert page.status_code == 200
    assert "Post-primaire &amp; secondaire" in page.get_data(as_text=True)
    csrf = extract_csrf_token(page.data)
    data = _slot(configured_school["cm2_id"], configured_school["year_id"], csrf)
    data["cycle"] = "post_secondaire"
    data["subject_id"] = str(configured_school["s_lec_id"])
    response = client.post("/emplois-temps/enregistrer", data=data, follow_redirects=True)
    assert response.status_code == 200
    assert "Créneau enregistré" in response.get_data(as_text=True)


def test_timetable_detects_room_collision_and_supports_edit_delete(
    app, client, configured_school, network_license
):
    with app.app_context():
        first_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        second_class = db.session.get(AcademicClass, configured_school["ce1_id"])
        first_class.cycle_name = second_class.cycle_name = "Primaire"
        db.session.commit()
    _login_admin(client)
    page = client.get(f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire")
    csrf = extract_csrf_token(page.data)
    first_data = _slot(configured_school["cm2_id"], configured_school["year_id"], csrf, room="Salle 1")
    created = client.post("/emplois-temps/enregistrer", data=first_data, follow_redirects=True)
    assert created.status_code == 200

    with app.app_context():
        entry_id = TimetableEntry.query.one().id
    edit_page = client.get(
        f"/emplois-temps?year_id={configured_school['year_id']}&cycle=primaire&class_id={configured_school['cm2_id']}&edit_id={entry_id}"
    )
    assert edit_page.status_code == 200
    edit_csrf = extract_csrf_token(edit_page.data)
    edit_data = _slot(configured_school["cm2_id"], configured_school["year_id"], edit_csrf)
    edit_data.update({"entry_id": str(entry_id), "activity": "Lecture révisée", "room": "Salle 2"})
    updated = client.post("/emplois-temps/enregistrer", data=edit_data, follow_redirects=True)
    assert updated.status_code == 200
    with app.app_context():
        assert db.session.get(TimetableEntry, entry_id).activity == "Lecture révisée"

    other_data = _slot(configured_school["ce1_id"], configured_school["year_id"], edit_csrf, room="Salle 2")
    room_conflict = client.post("/emplois-temps/enregistrer", data=other_data, follow_redirects=True)
    assert room_conflict.status_code == 200
    assert "déjà réservée" in room_conflict.get_data(as_text=True)
    deleted = client.post(
        f"/emplois-temps/{entry_id}/supprimer",
        data={"csrf_token": edit_csrf},
        follow_redirects=True,
    )
    assert deleted.status_code == 200
    with app.app_context():
        assert db.session.get(TimetableEntry, entry_id) is None
