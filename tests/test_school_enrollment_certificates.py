from datetime import date

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EstablishmentSettings, SchoolYear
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
        settings = EstablishmentSettings.get_singleton()
        settings.motto = "DEVise nationale à ne pas imprimer"
        settings.establishment_motto = "Excellence, Discipline, Réussite"
        db.session.commit()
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
    page = pdf[0]
    assert abs(page.rect.width - 419.53) < 1
    assert abs(page.rect.height - 595.28) < 1
    text = " ".join(page.get_text().split())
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
    assert "EXCELLENCE, DISCIPLINE, RÉUSSITE" in text
    assert "DEVISE NATIONALE À NE PAS IMPRIMER" not in text
    assert "DIRECTEUR DE TEST" in text
    assert "OviCloud Notes — Édition du " in text
    assert " par Admin Test" in text

    location_word = next(word for word in page.get_text("words") if word[4].startswith("Fait"))
    assert location_word[0] > page.rect.width / 2
    words = page.get_text("words")
    title_word = next(word for word in words if word[4] == "études" and word[1] > location_word[1])
    signer_word = next(word for word in words if word[4] == "DIRECTEUR" and word[1] > title_word[1])
    assert location_word[1] < title_word[1] < signer_word[1]

    import zxingcpp
    from PIL import Image

    rendered = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
    rendered_image = Image.frombytes("RGB", (rendered.width, rendered.height), rendered.samples)
    qr_codes = zxingcpp.read_barcodes(rendered_image, formats=zxingcpp.BarcodeFormat.QRCode)
    assert len(qr_codes) == 1
    assert qr_codes[0].text == (
        f"Matricule : {matricule}\n"
        "Nom et prénom : SEDGHO Doriane Marie Ramia\n"
        "Classe : CM2 A"
    )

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
