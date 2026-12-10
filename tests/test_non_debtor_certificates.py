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


def test_only_fully_paid_schooling_students_can_receive_certificate(
    app, client, configured_school, monkeypatch
):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        ce1 = db.session.get(AcademicClass, configured_school["ce1_id"])
        paid_enrollment = create_and_enroll_student(
            academic_class=cm2, last_name="KABORE", first_names="Lucienne", sex="F",
            birth_date=date(2015, 4, 12),
        )
        unpaid_enrollment = create_and_enroll_student(
            academic_class=cm2, last_name="SAWADOGO", first_names="Moussa", sex="M",
            birth_date=date(2015, 7, 8),
        )
        other_class_enrollment = create_and_enroll_student(
            academic_class=ce1, last_name="TRAORE", first_names="Awa", sex="F",
            birth_date=date(2016, 3, 4),
        )
        tuition = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        ape = FinanceCategory(establishment_id=1, name="Cotisation APE")
        db.session.add_all([tuition, ape])
        db.session.flush()
        tuition_cm2 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=tuition.id,
            name="Scolarité annuelle CM2", academic_level="CM2", amount_due=Decimal("30000"),
        )
        tuition_ce1 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=tuition.id,
            name="Scolarité annuelle CE1", academic_level="CE1", amount_due=Decimal("25000"),
        )
        ape_cm2 = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=ape.id,
            name="Cotisation APE annuelle", academic_level="CM2", amount_due=Decimal("5000"),
        )
        db.session.add_all([tuition_cm2, tuition_ce1, ape_cm2])
        db.session.flush()
        record_student_payment(
            enrollment=paid_enrollment, schedule=tuition_cm2, amount=Decimal("30000"),
            payment_date=date(2026, 11, 20), due_date=None,
        )
        # Une dette APE n'empêche pas l'attestation portant uniquement sur la scolarité.
        record_student_payment(
            enrollment=paid_enrollment, schedule=ape_cm2, amount=Decimal("1000"),
            payment_date=date(2026, 11, 20), due_date=date(2026, 12, 31),
        )
        record_student_payment(
            enrollment=other_class_enrollment, schedule=tuition_ce1, amount=Decimal("25000"),
            payment_date=date(2026, 11, 20), due_date=None,
        )
        db.session.commit()
        year_id = configured_school["year_id"]
        cm2_id = cm2.id
        paid_id = paid_enrollment.id
        unpaid_id = unpaid_enrollment.id

    assert _login_admin(client).status_code == 200
    query = (
        f"school_year_id={year_id}&class_id={cm2_id}&issue_date=2026-11-30"
        "&signatory_name=MALO%20DIANE%20SITA&signatory_title=La%20Comptable"
    )
    listing = client.get(f"/comptabilite/attestations-non-redevance?{query}")
    assert listing.status_code == 200
    listing_html = listing.get_data(as_text=True)
    assert "KABORE Lucienne" in listing_html
    assert "SAWADOGO Moussa" not in listing_html
    assert "TRAORE Awa" not in listing_html
    assert "Scolarité réglée" in listing_html

    certificate = client.get(
        f"/comptabilite/attestation-non-redevance/{paid_id}/pdf?{query}"
    )
    assert certificate.status_code == 200
    assert certificate.mimetype == "application/pdf"
    import fitz

    pdf = fitz.open(stream=certificate.data, filetype="pdf")
    assert len(pdf) == 1
    text = " ".join(pdf[0].get_text().split())
    assert "ATTESTATION DE NON-REDEVANCE" in text
    assert "KABORE Lucienne" in text
    assert "2026-2027" in text
    assert "30/11/2026" in text
    assert "La Comptable" in text
    assert "n'est redevable d'aucun frais de scolarité" in text

    refused = client.get(f"/comptabilite/attestation-non-redevance/{unpaid_id}/pdf?{query}")
    assert refused.status_code == 403
