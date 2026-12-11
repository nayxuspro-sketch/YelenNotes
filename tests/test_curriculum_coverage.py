from datetime import date
from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    CurriculumCoverageEntry,
    EstablishmentSettings,
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    SchoolYear,
    STATUS_CLOTUREE,
    Subject,
    TeacherClassAssignment,
)
from yelen_notes.services.license_feature_service import is_feature_enabled


def _login(client, username="directeur", password="Directeur2026!"):
    login_page = client.get("/connexion")
    response = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(login_page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    return client


def test_curriculum_coverage_create_update_and_delete(app, configured_school, network_license):
    class_id = configured_school["cm2_id"]
    year_id = configured_school["year_id"]
    subject_id = configured_school["s_lec_id"]
    with app.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        academic_class.cycle_name = "primaire"
        settings = EstablishmentSettings.get_singleton()
        settings.cycle_directors_json = (
            '{"primaire":{"title":"Responsable du cycle","name":"M. Directeur Primaire"}}'
        )
        db.session.commit()
    client = _login(app.test_client())

    page = client.get(f"/couverture-programme?year_id={year_id}&class_id={class_id}")
    assert page.status_code == 200
    assert "Couverture du programme" in page.get_data(as_text=True)
    assert "Imprimer la fiche de classe" in page.get_data(as_text=True)
    page_text = page.get_data(as_text=True)
    assert "coverage-print-masthead" in page_text
    assert "COUVERTURE DU PROGRAMME" in page_text
    assert "2026-2027" in page_text
    assert "Titulaire de la classe" in page_text
    assert "Mme SAWADOGO Rasmata" in page_text
    assert "Responsable du cycle" in page_text
    assert "M. Directeur Primaire" in page_text
    assert 'content:"PAGE " counter(page) " / " counter(pages)' in page_text
    assert "font-size:11pt!important" in page_text
    assert "overflow-wrap:anywhere;hyphens:auto" in page_text
    assert "coverage-print-table tbody tr:nth-child(even)" in page_text
    assert "aucune notion enregistrée pour cette classe" in page_text.lower()
    csrf = extract_csrf_token(page.data)

    created = client.post(
        "/couverture-programme/ajouter",
        data={
            "csrf_token": csrf,
            "class_id": str(class_id),
            "year_id": str(year_id),
            "subject_id": str(subject_id),
            "topic": "Les fractions simples",
            "status": "NOT_TAUGHT",
            "note": "Manuel, page 18",
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    assert "Les fractions simples" in created.get_data(as_text=True)
    with app.app_context():
        entry = CurriculumCoverageEntry.query.one()
        assert entry.status == "NOT_TAUGHT"
        assert entry.last_taught_on is None
        entry_id = entry.id

    updated = client.post(
        f"/couverture-programme/{entry_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(created.data),
            "topic": "Fractions simples",
            "status": "COVERED",
            "note": "Exercices corrigés en classe",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200
    updated_text = updated.get_data(as_text=True)
    assert "Abordée" in updated_text
    assert 'class="coverage-print-cell">Fractions simples</span>' in updated_text
    assert f'class="coverage-print-cell coverage-print-date">{date.today().strftime("%d/%m/%Y")}</span>' in updated_text
    assert 'class="coverage-print-cell">Exercices corrigés en classe</span>' in updated_text
    assert "<th>Dernière séance</th>" in updated_text
    assert "<th>Repère pédagogique</th>" in updated_text
    assert ".coverage-col-date{width:18%!important}" in updated_text
    assert ".coverage-col-reference{width:24%!important}" in updated_text
    assert "PAGE " in updated_text and "counter(pages)" in updated_text
    with app.app_context():
        entry = db.session.get(CurriculumCoverageEntry, entry_id)
        assert entry.topic == "Fractions simples"
        assert entry.status == "COVERED"
        assert entry.last_taught_on == date.today()
        assert entry.note == "Exercices corrigés en classe"

    reviewed = client.post(
        f"/couverture-programme/{entry_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(updated.data),
            "topic": "Fractions simples",
            "status": "TO_REVIEW",
            "note": "Revoir les équivalences",
        },
        follow_redirects=True,
    )
    assert reviewed.status_code == 200
    with app.app_context():
        entry = db.session.get(CurriculumCoverageEntry, entry_id)
        assert entry.status == "TO_REVIEW"
        assert entry.last_taught_on == date.today()

    deleted = client.post(
        f"/couverture-programme/{entry_id}/supprimer",
        data={"csrf_token": extract_csrf_token(reviewed.data)},
        follow_redirects=True,
    )
    assert deleted.status_code == 200
    with app.app_context():
        assert CurriculumCoverageEntry.query.count() == 0


def test_curriculum_coverage_rejects_duplicates_and_cross_class_subjects(app, configured_school, network_license):
    class_id = configured_school["cm2_id"]
    year_id = configured_school["year_id"]
    subject_id = configured_school["s_lec_id"]
    with app.app_context():
        other_subject = Subject(
            class_id=configured_school["ce1_id"],
            name="Grammaire CE1",
            coefficient=Decimal("1"),
            min_score=Decimal("0"),
            max_score=Decimal("10"),
            reference_scale=Decimal("10"),
        )
        db.session.add(other_subject)
        db.session.commit()
        other_class_subject_id = other_subject.id
    client = _login(app.test_client())
    page = client.get(f"/couverture-programme?year_id={year_id}&class_id={class_id}")
    csrf = extract_csrf_token(page.data)
    payload = {
        "csrf_token": csrf,
        "class_id": str(class_id),
        "year_id": str(year_id),
        "subject_id": str(subject_id),
        "topic": "Lecture expressive",
        "status": "NOT_TAUGHT",
        "note": "",
    }
    assert client.post("/couverture-programme/ajouter", data=payload).status_code == 302
    duplicate = dict(payload, topic="  LECTURE EXPRESSIVE ")
    response = client.post("/couverture-programme/ajouter", data=duplicate, follow_redirects=True)
    assert "existe déjà" in response.get_data(as_text=True)
    assert client.post(
        "/couverture-programme/ajouter",
        data=dict(payload, subject_id=str(other_class_subject_id)),
    ).status_code == 404
    with app.app_context():
        assert CurriculumCoverageEntry.query.count() == 1


def test_curriculum_coverage_is_scoped_to_assigned_teacher_class(app, configured_school, network_license):
    class_id = configured_school["cm2_id"]
    year_id = configured_school["year_id"]
    subject_id = configured_school["s_lec_id"]
    client = _login(app.test_client(), "titulaire_cm2", "Titulaire2026!")
    page = client.get(f"/couverture-programme?year_id={year_id}&class_id={class_id}")
    assert page.status_code == 200
    response = client.post(
        "/couverture-programme/ajouter",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "class_id": str(class_id),
            "year_id": str(year_id),
            "subject_id": str(subject_id),
            "topic": "Mesure des longueurs",
            "status": "NOT_TAUGHT",
            "note": "",
        },
    )
    assert response.status_code == 302

    with app.app_context():
        other_class_id = configured_school["ce1_id"]
        db.session.add(
            TeacherClassAssignment(
                user_id=configured_school["titulaire_id"],
                class_id=other_class_id,
                can_edit_grades=True,
            )
        )
        db.session.commit()

    denied = client.post(
        "/couverture-programme/ajouter",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "class_id": str(other_class_id),
            "year_id": str(year_id),
            "subject_id": str(subject_id),
            "topic": "Classe non affectée",
            "status": "NOT_TAUGHT",
            "note": "",
        },
    )
    assert denied.status_code == 404
    with app.app_context():
        assert CurriculumCoverageEntry.query.count() == 1


def test_closed_school_year_is_read_only_for_curriculum_coverage(app, configured_school, network_license):
    with app.app_context():
        year = db.session.get(SchoolYear, configured_school["year_id"])
        year.status = STATUS_CLOTUREE
        db.session.commit()

    client = _login(app.test_client())
    page = client.get(
        f"/couverture-programme?year_id={configured_school['year_id']}&class_id={configured_school['cm2_id']}"
    )
    assert page.status_code == 200
    assert "coverage-subject" not in page.get_data(as_text=True)

    response = client.post(
        "/couverture-programme/ajouter",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "class_id": str(configured_school["cm2_id"]),
            "year_id": str(configured_school["year_id"]),
            "subject_id": str(configured_school["s_lec_id"]),
            "topic": "Notion en année clôturée",
            "status": "NOT_TAUGHT",
            "note": "",
        },
    )
    assert response.status_code == 403
    with app.app_context():
        assert CurriculumCoverageEntry.query.count() == 0


def test_curriculum_coverage_is_reserved_for_multiposte_network_license(app):
    with app.app_context():
        assert is_feature_enabled("curriculum_coverage", LICENSE_MONOPOSTE) is False
        assert is_feature_enabled("curriculum_coverage", LICENSE_MULTIPOSTE) is True


def test_secondary_coverage_print_is_by_subject_with_teacher_and_cycle_director(
    app, configured_school, network_license
):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "post_secondaire"
        settings = EstablishmentSettings.get_singleton()
        settings.cycle_directors_json = (
            '{"post_secondaire":{"title":"Responsable du cycle","name":"M. Directeur Cycle"}}'
        )
        lecture = db.session.get(Subject, configured_school["s_lec_id"])
        lecture.teacher_id = configured_school["titulaire_id"]
        db.session.add_all([
            CurriculumCoverageEntry(
                class_id=academic_class.id,
                subject_id=lecture.id,
                topic="Lecture des fractions",
                status="COVERED",
                note="",
                created_by_id=configured_school["admin_id"],
            ),
            CurriculumCoverageEntry(
                class_id=academic_class.id,
                subject_id=configured_school["s_calc_id"],
                topic="Calcul mental",
                status="TO_REVIEW",
                note="",
                created_by_id=configured_school["admin_id"],
            ),
        ])
        db.session.commit()

    client = _login(app.test_client())
    page = client.get(
        f"/couverture-programme?year_id={configured_school['year_id']}"
        f"&class_id={configured_school['cm2_id']}&print_subject_id={configured_school['s_lec_id']}"
    )
    assert page.status_code == 200
    content = page.get_data(as_text=True)
    assert "Enseignant(e) · Lecture" in content
    assert "Titulaire CM2" in content
    assert "Responsable du cycle" in content
    assert "M. Directeur Cycle" in content
    assert "coverage-signatory coverage-cycle-director" in content
    assert "coverage-cycle-director{grid-column:3}" in content
    assert "Titulaire de la classe" not in content
    assert "Lecture des fractions" in content
    assert "Calcul mental" not in content
    assert "window.print()" in content
