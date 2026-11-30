from datetime import date
from decimal import Decimal

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import FeeSchedule, FinanceCategory
from yelen_notes.services.finance_service import record_student_payment
from yelen_notes.services.student_service import create_and_enroll_student
from yelen_notes.models import AcademicClass


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": "admin",
            "password": "AdminPass2026!",
        },
        follow_redirects=True,
    )


def test_debtor_register_groups_outstanding_balances_by_class_and_category(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    with app.app_context():
        enrollment = create_and_enroll_student(
            academic_class=db.session.get(AcademicClass, configured_school["cm2_id"]),
            last_name="KABORE",
            first_names="Awa",
            sex="F",
            birth_date=date(2016, 4, 12),
        )
        tuition = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        ape = FinanceCategory(establishment_id=1, name="Cotisation APE")
        annexe = FinanceCategory(establishment_id=1, name="Frais annexe")
        db.session.add_all([tuition, ape, annexe])
        db.session.flush()
        schedules = [
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"], category_id=tuition.id,
                        name="Tranche scolarité 1", academic_level="CM2", amount_due=Decimal("10000")),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"], category_id=ape.id,
                        name="Cotisation annuelle APE", academic_level="CM2", amount_due=Decimal("2000")),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"], category_id=annexe.id,
                        name="Frais de dossier", academic_level="CM2", amount_due=Decimal("3000")),
        ]
        db.session.add_all(schedules)
        db.session.flush()
        record_student_payment(
            enrollment=enrollment,
            schedule=schedules[0],
            amount=Decimal("2500"),
            payment_date=date(2026, 11, 25),
            due_date=date(2026, 12, 31),
        )
        record_student_payment(
            enrollment=enrollment,
            schedule=schedules[2],
            amount=Decimal("3000"),
            payment_date=date(2026, 11, 25),
            due_date=None,
        )
        db.session.commit()

    assert _login_admin(client).status_code == 200
    response = client.get(f"/comptabilite/redevables?school_year_id={configured_school['year_id']}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "FICHE DES REDEVABLES" in html
    assert "CM2 A" in html
    assert "KABORE Awa" in html
    assert "Scolarité" in html
    assert "Cotisation APE" in html
    assert "Frais annexe" not in html  # rubrique intégralement réglée : ne figure pas parmi les redevables
    assert "Tranche scolarité 1" in html
    assert "Cotisation annuelle APE" in html
    normalized_html = html.replace(" ", "").replace("\u202f", "").replace("\u00a0", "")
    assert "7500,00" in normalized_html
    assert "2000,00" in normalized_html
    assert "Fiche des redevables" in client.get("/comptabilite").get_data(as_text=True)

    pdf_response = client.get(
        f"/comptabilite/redevables?school_year_id={configured_school['year_id']}&format=pdf"
    )
    assert pdf_response.status_code == 200
    assert pdf_response.mimetype == "application/pdf"
    assert pdf_response.headers.get("Content-Disposition", "").startswith("attachment;")
    import fitz

    pdf = fitz.open(stream=pdf_response.data, filetype="pdf")
    assert len(pdf) >= 1
    extracted = "\\n".join(page.get_text() for page in pdf)
    assert "FICHE DES REDEVABLES" in extracted
    assert "KABORE Awa" in extracted
    assert "Scolarité" in extracted
    assert "Cotisation APE" in extracted
    assert "7 500,00" in extracted or "7 500,00" in extracted
