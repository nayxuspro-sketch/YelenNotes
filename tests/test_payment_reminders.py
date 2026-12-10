from datetime import date
from decimal import Decimal

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, FeeSchedule, FinanceCategory
from yelen_notes.services.finance_service import record_student_payment
from yelen_notes.services.student_service import create_and_enroll_student


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={"csrf_token": extract_csrf_token(page.data), "username": "admin", "password": "AdminPass2026!"},
        follow_redirects=True,
    )


def test_payment_reminders_filter_category_and_class_and_download_cutout_pdf(
    app, client, configured_school, monkeypatch
):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        ce1 = db.session.get(AcademicClass, configured_school["ce1_id"])
        students = [
            create_and_enroll_student(
                academic_class=cm2,
                last_name=f"DEBITEUR{i}",
                first_names=f"Eleve{i}",
                sex="F" if i % 2 else "M",
                birth_date=date(2016, 1, i + 1),
            )
            for i in range(4)
        ]
        create_and_enroll_student(
            academic_class=ce1,
            last_name="AUTRECLASSE",
            first_names="Awa",
            sex="F",
            birth_date=date(2016, 2, 1),
        )
        ape = FinanceCategory(establishment_id=1, name="Cotisation APE")
        schooling = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add_all([ape, schooling])
        db.session.flush()
        ape_cm2 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=ape.id,
            name="Cotisation annuelle", academic_level="CM2", amount_due=Decimal("12000"),
        )
        ape_ce1 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=ape.id,
            name="Cotisation annuelle", academic_level="CE1", amount_due=Decimal("8000"),
        )
        tuition_cm2 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=schooling.id,
            name="Tranche de scolarité", academic_level="CM2", amount_due=Decimal("25000"),
        )
        db.session.add_all([ape_cm2, ape_ce1, tuition_cm2])
        db.session.flush()
        record_student_payment(
            enrollment=students[0], schedule=ape_cm2, amount=Decimal("2000"),
            payment_date=date(2026, 11, 25), due_date=date(2026, 12, 20),
        )
        record_student_payment(
            enrollment=students[0], schedule=tuition_cm2, amount=Decimal("25000"),
            payment_date=date(2026, 11, 25), due_date=None,
        )
        db.session.commit()
        year_id, ape_id, cm2_id = configured_school["year_id"], ape.id, cm2.id

    assert _login_admin(client).status_code == 200
    query = f"school_year_id={year_id}&category_id={ape_id}&class_id={cm2_id}&issue_date=2026-11-30&due_date=2026-12-15&signatory_name=Intendant"
    preview = client.get(f"/comptabilite/relances?{query}")
    assert preview.status_code == 200
    preview_html = preview.get_data(as_text=True)
    assert "4 redevable(s)" in preview_html
    assert "DEBITEUR0 Eleve0" in preview_html
    assert "AUTRECLASSE" not in preview_html
    assert "Générer le PDF" in preview_html

    response = client.get(f"/comptabilite/relances?{query}&format=pdf")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    import fitz

    pdf = fitz.open(stream=response.data, filetype="pdf")
    assert len(pdf) == 2  # Trois coupons par feuille A5.
    text = "\n".join(page.get_text() for page in pdf)
    assert text.count("RAPPEL DE PAIEMENT EN DATE DU 30/11/2026") == 4
    assert "COTISATION APE" in text
    assert "AUTRECLASSE" not in text
    assert "15/12/2026" in text
    assert "Intendant" in text
    assert "10 000 FCFA" in text or "10 000 FCFA" in text
