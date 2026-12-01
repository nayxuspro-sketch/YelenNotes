from datetime import date

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, SchoolYear
from yelen_notes.services.student_service import create_and_enroll_student


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={"csrf_token": extract_csrf_token(page.data), "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )


def test_school_certificate_uses_selected_year_and_exact_student_matricule(
    app, client, configured_school, monkeypatch
):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="SEDGHO",
            first_names="Doriane Marie Ramia",
            sex="F",
            birth_date=date(2009, 6, 3),
            birth_place="Ouagadougou",
            father_name="Issa SEDGHO",
            mother_name="Aïcha SEDGHO",
        )
        year_id = configured_school["year_id"]
        enrollment_id = enrollment.id
        matricule = enrollment.student.unique_code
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

    assert _login_admin(client).status_code == 200
    query = (
        f"school_year_id={year_id}&matricule={matricule}&issue_date=2026-11-30"
        "&signatory_name=DIRECTEUR%20DE%20TEST&signatory_title=Directeur%20des%20%C3%A9tudes"
    )
    page = client.get(f"/comptabilite/certificats-scolarite?{query}")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "SEDGHO Doriane Marie Ramia" in html
    assert "CM2 A" in html
    assert "Télécharger / imprimer" in html

    response = client.get(
        f"/comptabilite/certificat-scolarite/{enrollment_id}/pdf?{query}"
    )
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    import fitz

    pdf = fitz.open(stream=response.data, filetype="pdf")
    assert len(pdf) == 1
    text = " ".join(pdf[0].get_text().split())
    assert "CERTIFICAT DE SCOLARITÉ" in text
    assert "ANNÉE SCOLAIRE 2026-2027" in text
    assert "SEDGHO Doriane Marie Ramia" in text
    assert matricule in text
    assert "CM2 A" in text
    assert "féminin" in text
    assert "03/06/2009" in text
    assert "Ouagadougou" in text
    assert "Issa SEDGHO" in text
    assert "Aïcha SEDGHO" in text
    assert "DIRECTEUR DE TEST" in text

    # Le matricule seul ne suffit pas : l'inscription doit exister dans l'année sélectionnée.
    other_year_page = client.get(
        f"/comptabilite/certificats-scolarite?school_year_id={other_year_id}&matricule={matricule}"
    )
    assert "0 inscription(s) active(s)" in other_year_page.get_data(as_text=True)
    wrong_year_certificate = client.get(
        f"/comptabilite/certificat-scolarite/{enrollment_id}/pdf?"
        f"school_year_id={other_year_id}&matricule={matricule}"
    )
    assert wrong_year_certificate.status_code == 404
