"""Tests fonctionnels du module emplois du temps réservé au réseau multiposte."""

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, LicenseFeatureAvailability, TeacherClassAssignment, TimetableEntry, utcnow_naive
from yelen_notes.services.license_feature_service import is_feature_enabled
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
