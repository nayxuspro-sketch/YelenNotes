from datetime import date
from decimal import Decimal

import pytest

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    EnrollmentStudentStatus,
    EvaluationPeriod,
    FeeCategoryTotal,
    FeeSchedule,
    FinanceCategory,
    LicenseFeatureAvailability,
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    StudentPayment,
    StudentPaymentReceipt,
    StudentStatus,
    SchoolYear,
)
from yelen_notes.services.finance_service import (
    FinanceValidationError,
    financially_blocked_enrollment_ids,
    remaining_for_schedule,
    record_student_payment,
)
from yelen_notes.services.calculation_service import compute_period_class_results
from yelen_notes.services.license_feature_service import all_feature_codes
from yelen_notes.services.student_service import create_and_enroll_student


@pytest.fixture(autouse=True)
def _enable_accounting_feature_for_finance_tests(app, request):
    """Ces tests valident le module financier indépendamment de sa matrice de licence."""
    if request.node.name == "test_finance_module_is_hidden_and_denied_without_network_license":
        return
    with app.app_context():
        accounting_codes = {
            code for code in all_feature_codes()
            if code == "accounting" or code.startswith("accounting.")
        }
        for license_type in (LICENSE_MONOPOSTE, LICENSE_MULTIPOSTE):
            for feature_code in accounting_codes:
                row = LicenseFeatureAvailability.query.filter_by(
                    license_type=license_type,
                    feature_code=feature_code,
                ).first()
                if row is None:
                    row = LicenseFeatureAvailability(
                        license_type=license_type,
                        feature_code=feature_code,
                    )
                    db.session.add(row)
                row.is_enabled = True
        db.session.commit()


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(page.data)
    return client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token},
        follow_redirects=True,
    )


def _enrollment(configured_school):
    return create_and_enroll_student(
        academic_class=db.session.get(AcademicClass, configured_school["cm2_id"]),
        last_name="SAWADOGO",
        first_names="Mariam",
        sex="F",
        birth_date=date(2016, 3, 12),
    )


def test_schooling_payment_unlocks_mandatory_student_and_balances_are_automatic(app, configured_school):
    with app.app_context():
        enrollment = _enrollment(configured_school)
        status = StudentStatus(establishment_id=1, label="PDI obligatoire", display_order=1, is_schooling_mandatory=True)
        category = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add_all([status, category])
        db.session.flush()
        db.session.add(EnrollmentStudentStatus(enrollment_id=enrollment.id, status_id=status.id))
        schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=enrollment.academic_class.school_year_id,
            category_id=category.id,
            name="Tranche 1",
            academic_level="CM2",
            amount_due=Decimal("10000.00"),
            due_date=date(2027, 1, 31),
        )
        db.session.add(schedule)
        db.session.commit()

        assert financially_blocked_enrollment_ids([enrollment.id]) == {enrollment.id}
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        assert enrollment.id not in compute_period_class_results(enrollment.academic_class, period).all_rows_by_enrollment
        with pytest.raises(FinanceValidationError, match="échéance"):
            record_student_payment(
                enrollment=enrollment,
                schedule=schedule,
                amount=Decimal("2500"),
                payment_date=date(2026, 11, 25),
                due_date=None,
            )

        payment = record_student_payment(
            enrollment=enrollment,
            schedule=schedule,
            amount=Decimal("2500"),
            payment_date=date(2026, 11, 25),
            due_date=date(2026, 12, 25),
        )
        db.session.commit()
        assert payment.receipt_number.startswith("REC-2026-")
        assert payment.payment_method == "Espèces"
        assert remaining_for_schedule(enrollment.id, schedule) == Decimal("7500.00")
        assert financially_blocked_enrollment_ids([enrollment.id]) == set()
        assert enrollment.id in compute_period_class_results(enrollment.academic_class, period).all_rows_by_enrollment

        with pytest.raises(FinanceValidationError, match="dépasse"):
            record_student_payment(
                enrollment=enrollment,
                schedule=schedule,
                amount=Decimal("8000"),
                payment_date=date(2026, 12, 1),
                due_date=None,
            )

        final_payment = record_student_payment(
            enrollment=enrollment,
            schedule=schedule,
            amount=Decimal("7500"),
            payment_date=date(2026, 12, 1),
            due_date=None,
        )
        db.session.commit()
        assert final_payment.due_date is None
        assert remaining_for_schedule(enrollment.id, schedule) == Decimal("0.00")
        assert db.session.query(StudentPayment).filter_by(enrollment_id=enrollment.id).count() == 2


def test_finance_views_and_printable_receipt_render_for_network_license(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        category = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add(category)
        db.session.flush()
        schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=enrollment.academic_class.school_year_id,
            category_id=category.id,
            name="Tranche",
            academic_level=None,
            amount_due=Decimal("5000.00"),
        )
        db.session.add(schedule)
        db.session.commit()
        enrollment_id, schedule_id = enrollment.id, schedule.id

    catalog = client.get("/comptabilite/rubriques")
    assert catalog.status_code == 200
    assert "Rubriques et catégories de frais" in catalog.get_data(as_text=True)
    payment_page = client.get("/comptabilite/paiement")
    assert payment_page.status_code == 200
    payment_page_html = payment_page.get_data(as_text=True)
    assert "Enregistrer un paiement élève" in payment_page_html
    assert 'id="enrollment-search"' in payment_page_html
    assert "Rechercher un élève inscrit" in payment_page_html

    pay_page = client.get(f"/comptabilite/paiement?enrollment_id={enrollment_id}&schedule_id={schedule_id}")
    assert pay_page.status_code == 200
    payment_html = pay_page.get_data(as_text=True)
    assert "Montant dû" in payment_html and "Solde à payer" in payment_html
    token = extract_csrf_token(pay_page.data)
    invalid_payment = client.post(
        "/comptabilite/paiement",
        data={
            "csrf_token": token,
            "enrollment_id": enrollment_id,
            "fee_schedule_id": schedule_id,
            "amount": "5000",
            "payment_date": "2026-09-30",
            "payment_method": "Mobile Money",
            "due_date": "",
        },
        follow_redirects=True,
    )
    invalid_html = invalid_payment.get_data(as_text=True)
    assert "précède le début" in invalid_html and "2026-2027" in invalid_html
    with app.app_context():
        assert StudentPayment.query.filter_by(enrollment_id=enrollment_id).count() == 0

    response = client.post(
        "/comptabilite/paiement",
        data={
            "csrf_token": token,
            "enrollment_id": enrollment_id,
            "fee_schedule_id": schedule_id,
            "amount": "5000",
            "payment_date": "2026-11-25",
            "payment_method": "Mobile Money",
            "due_date": "",
        },
    )
    assert response.status_code == 302
    receipt = client.get(response.headers["Location"])
    assert receipt.status_code == 200
    receipt_html = receipt.get_data(as_text=True)
    assert "REÇU DE PAIEMENT" in receipt_html
    assert "REC-2026-" in receipt_html
    assert "MODE DE PAIEMENT" in receipt_html and "Mobile Money" in receipt_html
    assert "TOTAL DÛ" in receipt_html and "TOTAL VERSÉ" in receipt_html and "RESTE À PAYER" in receipt_html
    assert "data:image/png;base64," in receipt_html
    assert "OviCloud Notes — Logiciel de gestion scolaire" in receipt_html
    assert "Imprimé par Admin Test" in receipt_html
    assert "class=\"receipt-signature-place-date\"" in receipt_html
    assert "class=\"receipt-signature-title\"" in receipt_html
    assert "class=\"receipt-signature-name\"" in receipt_html
    assert ".receipt-signature-row{display:flex;justify-content:flex-end;margin:0;break-inside:avoid;page-break-inside:avoid}" in receipt_html
    assert ".receipt-footer{display:flex;justify-content:flex-start;align-items:flex-end;gap:16px;margin-top:6px;padding-top:0;border-top:0}" in receipt_html
    assert receipt_html.index("</table>") < receipt_html.index('class="receipt-signature-row"')
    assert "min-height:136mm" in receipt_html
    assert "@page{size:A5 landscape;margin:6mm}" in receipt_html
    assert "@media screen and (max-width:700px)" in receipt_html
    assert ".receipt-number-box{grid-column:auto;padding:5px 7px;border-radius:5px}" in receipt_html
    assert "École Primaire Publique de Tanghin" in receipt_html
    assert ".receipt-paid-hero" in receipt_html and "MONTANT ENCAISSÉ SUR CE REÇU" in receipt_html
    assert ".receipt-school h1{margin:0 0 5px;font-size:22px;font-weight:900" in receipt_html
    assert "YELEN SCHOOL" not in receipt_html


def test_receipt_hero_shows_only_the_current_receipt_amount(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        category = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add(category)
        db.session.flush()
        schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=enrollment.academic_class.school_year_id,
            category_id=category.id,
            name="Tranche",
            academic_level=None,
            amount_due=Decimal("10000.00"),
        )
        db.session.add(schedule)
        db.session.commit()
        first_payment = record_student_payment(
            enrollment=enrollment,
            schedule=schedule,
            amount=Decimal("2500.00"),
            payment_date=date(2026, 11, 25),
            due_date=date(2026, 12, 25),
        )
        db.session.commit()
        first_payment_id = first_payment.id
        second_payment = record_student_payment(
            enrollment=enrollment,
            schedule=schedule,
            amount=Decimal("1500.00"),
            payment_date=date(2026, 12, 1),
            due_date=date(2026, 12, 25),
        )
        db.session.commit()
        second_payment_id = second_payment.id

    for payment_id, expected_amount in ((first_payment_id, "2500,00"), (second_payment_id, "1500,00")):
        response = client.get(f"/comptabilite/recu/{payment_id}")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        hero_start = html.index('<section class="receipt-paid-hero"')
        hero_end = html.index("</section>", hero_start)
        assert f"<strong>{expected_amount} <small>FCFA</small></strong>" in html[hero_start:hero_end]


def test_student_can_pay_outstanding_credit_from_a_previous_school_year(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        current_enrollment = _enrollment(configured_school)
        old_year = SchoolYear(
            establishment_id=1,
            label="2025-2026",
            start_date=date(2025, 10, 1),
            end_date=date(2026, 6, 30),
            age_reference_date=date(2025, 10, 1),
            status="CLOTUREE",
        )
        db.session.add(old_year)
        db.session.flush()
        old_class = AcademicClass(
            establishment_id=1,
            school_year_id=old_year.id,
            name="CM2 A 2025-2026",
            level_label="CM2",
            director_name="Directeur Test",
            titulaire_name="Titulaire Test",
        )
        db.session.add(old_class)
        db.session.flush()
        old_enrollment = ClassEnrollment(
            student_id=current_enrollment.student_id,
            class_id=old_class.id,
            roll_number=1,
            is_active=False,
        )
        category = FinanceCategory(establishment_id=1, name="Scolarité antérieure", is_schooling=True)
        db.session.add_all([old_enrollment, category])
        db.session.flush()
        schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=old_year.id,
            category_id=category.id,
            name="Tranche ancienne",
            academic_level="CM2",
            amount_due=Decimal("8000.00"),
            is_active=True,
        )
        db.session.add(schedule)
        db.session.commit()
        record_student_payment(
            enrollment=old_enrollment,
            schedule=schedule,
            amount=Decimal("3000.00"),
            payment_date=date(2026, 3, 10),
            due_date=date(2026, 6, 30),
        )
        db.session.commit()
        schedule.is_active = False
        db.session.commit()
        enrollment_id, year_id, schedule_id = old_enrollment.id, old_year.id, schedule.id
        student_name = current_enrollment.student.full_name

    page = client.get(f"/comptabilite/paiement?school_year_id={year_id}&enrollment_id={enrollment_id}")
    assert page.status_code == 200
    page_html = page.get_data(as_text=True)
    assert student_name in page_html
    assert "solde d’une année antérieure" in page_html
    assert "5000,00 FCFA" in page_html
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/paiement",
        data={
            "csrf_token": token,
            "school_year_id": year_id,
            "enrollment_id": enrollment_id,
            "fee_schedule_ids": [schedule_id],
            f"payment_amount_{schedule_id}": "5000",
            "payment_date": "2026-11-25",
            "payment_method": "Espèces",
            "due_date": "",
        },
    )
    assert response.status_code == 302
    receipt_page = client.get(response.headers["Location"])
    assert receipt_page.status_code == 200
    assert "5000,00 <small>FCFA</small>" in receipt_page.get_data(as_text=True)
    with app.app_context():
        new_payment = StudentPayment.query.filter_by(enrollment_id=enrollment_id).order_by(StudentPayment.id.desc()).first()
        assert new_payment.payment_date == date(2026, 11, 25)
        assert new_payment.fee_schedule.school_year.label == "2025-2026"


def test_finance_module_is_hidden_and_denied_without_network_license(app, client, configured_school):
    assert _login_admin(client).status_code == 200
    dashboard = client.get("/").get_data(as_text=True)
    assert "Comptabilité scolaire" not in dashboard
    assert client.get("/comptabilite").status_code == 403
    assert client.get("/comptabilite/rubriques").status_code == 403


def test_category_total_by_level_caps_sum_of_fee_tranches(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    with app.app_context():
        category = FinanceCategory.query.filter_by(establishment_id=1, name="Scolarité").one()
        category_id = category.id

    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token,
            "action": "set_category_total",
            "category_id": category_id,
            "academic_level": "CM2",
            "total_amount": "10000",
        },
        follow_redirects=True,
    )
    assert "Montant total de la catégorie enregistré" in response.get_data(as_text=True)
    with app.app_context():
        total = FeeCategoryTotal.query.filter_by(
            school_year_id=configured_school["year_id"], category_id=category_id, academic_level="CM2"
        ).one()
        total_id = total.id

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token,
            "action": "add_schedule",
            "fee_total_id": total_id,
            "schedule_name": "Tranche 1",
            "amount_due": "6000",
            "due_date": "",
        },
        follow_redirects=True,
    )
    assert "Tranche de frais ajoutée" in response.get_data(as_text=True)

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token,
            "action": "add_schedule",
            "fee_total_id": total_id,
            "schedule_name": "Tranche 2",
            "amount_due": "5000",
            "due_date": "",
        },
        follow_redirects=True,
    )
    assert "Montant encore disponible : 4000.00 FCFA" in response.get_data(as_text=True)
    with app.app_context():
        schedules = FeeSchedule.query.filter_by(
            school_year_id=configured_school["year_id"], category_id=category_id, academic_level="CM2"
        ).all()
        assert sum((Decimal(str(item.amount_due)) for item in schedules), Decimal("0.00")) == Decimal("6000.00")

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token,
            "action": "set_category_total",
            "category_id": category_id,
            "academic_level": "CM2",
            "total_amount": "5000",
        },
        follow_redirects=True,
    )
    assert "Le total ne peut pas être inférieur aux tranches déjà configurées" in response.get_data(as_text=True)


def test_multiple_fee_lines_are_saved_and_printed_on_one_receipt(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        tuition = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        canteen = FinanceCategory(establishment_id=1, name="Cantine", is_schooling=False)
        ape = FinanceCategory(establishment_id=1, name="Cotisation APE", is_schooling=False)
        extras = FinanceCategory(establishment_id=1, name="Frais annexes", is_schooling=False)
        db.session.add_all([tuition, canteen, ape, extras])
        db.session.flush()
        schedules = [
            FeeSchedule(establishment_id=1, school_year_id=enrollment.academic_class.school_year_id,
                        category_id=tuition.id, name="Scolarité CM2", academic_level="CM2", amount_due=Decimal("10000")),
            FeeSchedule(establishment_id=1, school_year_id=enrollment.academic_class.school_year_id,
                        category_id=canteen.id, name="Cantine novembre", academic_level="CM2", amount_due=Decimal("3000")),
            FeeSchedule(establishment_id=1, school_year_id=enrollment.academic_class.school_year_id,
                        category_id=ape.id, name="Cotisation annuelle", academic_level="CM2", amount_due=Decimal("2000")),
            FeeSchedule(establishment_id=1, school_year_id=enrollment.academic_class.school_year_id,
                        category_id=extras.id, name="Assurance scolaire", academic_level="CM2", amount_due=Decimal("2500")),
        ]
        db.session.add_all(schedules)
        db.session.commit()
        enrollment_id = enrollment.id
        schedule_ids = [item.id for item in schedules]

    page = client.get(f"/comptabilite/paiement?enrollment_id={enrollment_id}")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/paiement",
        data={
            "csrf_token": token,
            "enrollment_id": enrollment_id,
            "fee_schedule_ids": schedule_ids,
            f"payment_amount_{schedule_ids[0]}": "10000",
            f"payment_amount_{schedule_ids[1]}": "3000",
            f"payment_amount_{schedule_ids[2]}": "1000",
            f"payment_amount_{schedule_ids[3]}": "0",
            "payment_date": "2026-11-25",
            "payment_method": "Mobile Money",
            "due_date": "2026-12-25",
        },
    )
    assert response.status_code == 302
    receipt_page = client.get(response.headers["Location"])
    receipt_html = receipt_page.get_data(as_text=True)
    assert receipt_page.status_code == 200
    assert "Scolarité" in receipt_html and "Scolarité CM2" in receipt_html
    assert "Cantine" in receipt_html and "Cantine novembre" in receipt_html
    assert "Cotisation APE" in receipt_html and "Cotisation annuelle" in receipt_html
    assert "Assurance scolaire" in receipt_html
    assert '<table class="receipt-breakdown">' in receipt_html, receipt_html[:5000]
    assert "Soldé" in receipt_html and "En cours" in receipt_html and "Non payé" in receipt_html
    breakdown_start = receipt_html.index('<table class="receipt-breakdown">')
    breakdown_end = receipt_html.index("</table>", breakdown_start)
    breakdown = receipt_html[breakdown_start:breakdown_end]
    assert "17500,00" in breakdown
    assert "14000,00" in breakdown
    assert "3500,00" in breakdown

    with app.app_context():
        payments = StudentPayment.query.filter_by(enrollment_id=enrollment_id).order_by(StudentPayment.id).all()
        assert len(payments) == 3
        assert payments[0].receipt_id == payments[1].receipt_id
        receipt = db.session.get(StudentPaymentReceipt, payments[0].receipt_id)
        assert receipt.receipt_number.startswith("REC-2026-")
        assert len(receipt.payments) == 3
        payment_id = payments[0].id
        receipt_number = receipt.receipt_number

    accounting_html = client.get(
        "/comptabilite", query_string={"receipt_search": receipt_number}
    ).get_data(as_text=True)
    assert accounting_html.count('/comptabilite/recu/') == 2
    assert "3 ligne(s)" in accounting_html
    assert "Imprimer" in accounting_html
    assert receipt_number in accounting_html
    printable_receipt = client.get(f"/comptabilite/recu/{payment_id}?print=1")
    assert printable_receipt.status_code == 200
    assert "window.print();" in printable_receipt.get_data(as_text=True)


def test_accounting_recovery_tab_shows_rubric_totals_and_rate(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200

    with app.app_context():
        first_enrollment = _enrollment(configured_school)
        create_and_enroll_student(
            academic_class=db.session.get(AcademicClass, configured_school["cm2_id"]),
            last_name="TRAORE",
            first_names="Aminata",
            sex="F",
            birth_date=date(2016, 5, 1),
        )
        category = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add(category)
        db.session.flush()
        schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=configured_school["year_id"],
            category_id=category.id,
            name="Tranche de rentrée",
            academic_level="CM2",
            amount_due=Decimal("10000.00"),
            due_date=date(2026, 12, 31),
        )
        db.session.add(schedule)
        db.session.flush()
        record_student_payment(
            enrollment=first_enrollment,
            schedule=schedule,
            amount=Decimal("2500.00"),
            payment_date=date(2026, 11, 25),
            due_date=date(2026, 12, 31),
            recorded_by_id=configured_school["admin_id"],
        )
        db.session.commit()

    page = client.get("/comptabilite?tab=recovery")
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert 'id="accounting-recovery" role="tabpanel"' in text
    assert "Recouvrement par rubrique" in text
    assert "Imprimer la fiche" in text
    assert "ÉTAT DU RECOUVREMENT" in text
    assert "collection-print-summary" in text
    assert "size:A4 portrait;margin:12mm" in text
    assert "color-scheme:light!important" in text
    assert "#accounting-recovery .collection-card .card-body{background:#fff!important;color:#17384b!important}" in text
    assert ".collection-card .small{font-size:9pt!important}" in text
    assert "Scolarité" in text
    assert "Tranche de rentrée" in text
    assert "20000,00 FCFA" in text
    assert "2500,00 FCFA" in text
    assert "17500,00 FCFA" in text
    assert "12,5 %" in text


def test_fee_tranche_can_be_modified_with_payment_history_preserved(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        category = FinanceCategory(establishment_id=1, name="Scolarité", is_schooling=True)
        db.session.add(category)
        db.session.flush()
        total = FeeCategoryTotal(
            establishment_id=1, school_year_id=configured_school["year_id"],
            category_id=category.id, academic_level="CM2", total_amount=Decimal("10000"),
        )
        schedule = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=category.id,
            name="Tranche initiale", academic_level="CM2", amount_due=Decimal("10000"),
        )
        db.session.add_all([total, schedule])
        db.session.flush()
        payment = record_student_payment(
            enrollment=enrollment, schedule=schedule, amount=Decimal("5000"),
            payment_date=date(2026, 11, 25), due_date=date(2026, 12, 25),
        )
        db.session.commit()
        schedule_id, enrollment_id, payment_id = schedule.id, enrollment.id, payment.id

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token, "action": "update_schedule", "schedule_id": schedule_id,
            "schedule_name": "Scolarité révisée", "academic_level": "CM2",
            "amount_due": "8000", "due_date": "2027-01-31",
        },
        follow_redirects=True,
    )
    assert "Rubrique modifiée" in response.get_data(as_text=True)
    with app.app_context():
        schedule = db.session.get(FeeSchedule, schedule_id)
        payment = db.session.get(StudentPayment, payment_id)
        assert schedule.name == "Scolarité révisée"
        assert schedule.amount_due == Decimal("8000.00")
        assert payment.fee_name_snapshot == "Tranche initiale"

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token, "action": "update_schedule", "schedule_id": schedule_id,
            "schedule_name": "Scolarité révisée", "academic_level": "CM2",
            "amount_due": "4000", "due_date": "2027-01-31",
        },
        follow_redirects=True,
    )
    assert "ne peut pas être inférieur au versement déjà encaissé" in response.get_data(as_text=True)

    page = client.get("/comptabilite/rubriques")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/comptabilite/rubriques",
        data={
            "csrf_token": token, "action": "update_schedule", "schedule_id": schedule_id,
            "schedule_name": "Scolarité révisée", "academic_level": "CE1",
            "amount_due": "8000", "due_date": "2027-01-31",
        },
        follow_redirects=True,
    )
    with app.app_context():
        assert db.session.get(FeeSchedule, schedule_id).academic_level == "CM2"


def test_mandatory_schooling_status_excludes_student_from_grades_and_individual_bulletins(
    app, client, configured_school
):
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        status = StudentStatus(
            establishment_id=1,
            label="Scolarité obligatoire",
            display_order=1,
            is_schooling_mandatory=True,
        )
        db.session.add(status)
        db.session.flush()
        db.session.add(EnrollmentStudentStatus(enrollment_id=enrollment.id, status_id=status.id))
        db.session.commit()
        enrollment_id = enrollment.id
        class_id = enrollment.class_id
        full_name = enrollment.student.full_name

    grades_page = client.get(
        f"/notes?class_id={class_id}&period_id={configured_school['t1_id']}"
    )
    assert grades_page.status_code == 200
    assert full_name not in grades_page.get_data(as_text=True)

    bulletin_page = client.get(
        f"/resultats/bulletins?class_id={class_id}&period_id={configured_school['t1_id']}"
    )
    assert bulletin_page.status_code == 200
    individual_pdf = client.get(
        f"/resultats/bulletins/pdf?class_id={class_id}&period_id={configured_school['t1_id']}&enrollment_id={enrollment_id}"
    )
    assert individual_pdf.status_code == 403


def test_fee_schedules_are_grouped_by_academic_level(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        category = FinanceCategory(establishment_id=1, name="Frais communs", is_schooling=False)
        db.session.add(category)
        db.session.flush()
        db.session.add_all([
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"],
                        category_id=category.id, name="Tranche sans niveau", academic_level=None,
                        amount_due=Decimal("1000")),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"],
                        category_id=category.id, name="Tranche CM2", academic_level="CM2",
                        amount_due=Decimal("2000")),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"],
                        category_id=category.id, name="Deuxième tranche CM2", academic_level="CM2",
                        amount_due=Decimal("500")),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"],
                        category_id=category.id, name="Tranche CM2 désactivée", academic_level="CM2",
                        amount_due=Decimal("4000"), is_active=False),
            FeeSchedule(establishment_id=1, school_year_id=configured_school["year_id"],
                        category_id=category.id, name="Tranche CE1", academic_level="CE1",
                        amount_due=Decimal("1500")),
        ])
        db.session.commit()

    html = client.get("/comptabilite/rubriques").get_data(as_text=True)
    all_levels = html.index("Niveau : Tous les niveaux")
    ce1 = html.index("Niveau : CE1")
    cm2 = html.index("Niveau : CM2")
    assert all_levels < ce1 < cm2
    assert "Tranche sans niveau" in html and "Tranche CE1" in html and "Tranche CM2" in html
    assert "Total à payer (tranches actives) : 1000,00 FCFA" in html
    assert "Total à payer (tranches actives) : 1500,00 FCFA" in html
    assert "Total à payer (tranches actives) : 2500,00 FCFA" in html
    assert "Imprimer la fiche des tranches" in html
    print_sheet = html.split('<section class="fee-schedules-print"', 1)[1].split("</section>", 1)[0]
    for heading in ("Tranche", "Catégorie", "Niveau", "Montant de la tranche", "Échéance initiale"):
        assert f"<th>{heading}</th>" in print_sheet
    assert "Tranche CM2 désactivée" not in print_sheet
    assert "Tranche CM2" in print_sheet and "2000,00 FCFA" in print_sheet
    assert "Tous les niveaux" in print_sheet
    assert "Niveau · Tous les niveaux" in print_sheet
    assert "Niveau · CE1" in print_sheet and "Niveau · CM2" in print_sheet
    assert "<strong>1000,00 FCFA</strong>" in print_sheet
    assert "<strong>1500,00 FCFA</strong>" in print_sheet
    assert "<strong>2500,00 FCFA</strong>" in print_sheet


def test_payment_report_filters_school_year_and_inclusive_date_range(app, client, configured_school, monkeypatch):
    import yelen_notes.blueprints.operations as operations

    monkeypatch.setattr(operations, "_require_network_finance_license", lambda: None)
    assert _login_admin(client).status_code == 200
    with app.app_context():
        enrollment = _enrollment(configured_school)
        category = FinanceCategory(establishment_id=1, name="Frais rapport", is_schooling=False)
        db.session.add(category)
        db.session.flush()
        schedule = FeeSchedule(
            establishment_id=1, school_year_id=configured_school["year_id"], category_id=category.id,
            name="Frais divers", academic_level="CM2", amount_due=Decimal("20000"),
        )
        db.session.add(schedule)
        db.session.flush()
        for amount, paid_date in [
            (Decimal("4000"), date(2026, 11, 1)),
            (Decimal("5000"), date(2026, 12, 31)),
            (Decimal("3000"), date(2027, 1, 3)),
        ]:
            record_student_payment(
                enrollment=enrollment, schedule=schedule, amount=amount,
                payment_date=paid_date, due_date=date(2027, 2, 1),
            )
        db.session.commit()
        year_id = configured_school["year_id"]

    response = client.get(
        f"/comptabilite/etat-paiements?school_year_id={year_id}&date_start=2026-11-01&date_end=2026-12-31"
    )
    report_html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "ÉTAT DES PAIEMENTS" in report_html
    assert "9000,00" in report_html
    assert report_html.count("REC-2026-") == 4  # Chaque reçu est rendu pour l’écran et pour l’imprimé.
    assert "2027-01-03" not in report_html
    assert "window.print()" in report_html
    assert "border:3px solid #000!important" in report_html
    assert "font-size:20pt!important" in report_html
    assert "font-size:11pt;line-height:1.4" in report_html
    assert "@page{size:A4 portrait" in report_html
    assert 'class="report-print-list"' in report_html
    assert 'class="print-receipt"' in report_html
    assert "Reçu · mode · agent" in report_html
