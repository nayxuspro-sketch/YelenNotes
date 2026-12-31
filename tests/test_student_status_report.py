from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass
from yelen_notes.services.student_service import create_and_enroll_student
from yelen_notes.services.student_status_service import (
    ensure_default_student_statuses,
    replace_enrollment_student_statuses,
)


def _login(client, username="admin", password="AdminPass2026!"):
    page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(page.data)
    return client.post(
        "/connexion",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=True,
    )


def _prepare_report_population(app, configured_school):
    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        ce1 = db.session.get(AcademicClass, configured_school["ce1_id"])
        statuses = ensure_default_student_statuses(1)
        pdi = next(status for status in statuses if status.label == "PDI")
        affecte = next(status for status in statuses if status.label == "Affecté")

        female_cm2 = create_and_enroll_student(
            academic_class=cm2,
            last_name="KABORE",
            first_names="Aminata",
            sex="F",
            birth_date=date(2016, 1, 1),
        )
        male_cm2 = create_and_enroll_student(
            academic_class=cm2,
            last_name="SAWADOGO",
            first_names="Issa",
            sex="M",
            birth_date=date(2015, 2, 1),
        )
        inactive_cm2 = create_and_enroll_student(
            academic_class=cm2,
            last_name="SANOU",
            first_names="Paul",
            sex="M",
            birth_date=date(2015, 3, 1),
            is_active=False,
        )
        female_ce1 = create_and_enroll_student(
            academic_class=ce1,
            last_name="ZONGO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2017, 4, 1),
        )
        replace_enrollment_student_statuses(female_cm2.id, [pdi])
        replace_enrollment_student_statuses(male_cm2.id, [pdi, affecte])
        replace_enrollment_student_statuses(inactive_cm2.id, [pdi])
        replace_enrollment_student_statuses(female_ce1.id, [affecte])
        db.session.commit()


def test_student_status_report_groups_active_enrollments_by_year_class_status_and_gender(
    app, client, configured_school
):
    _prepare_report_population(app, configured_school)
    assert _login(client).status_code == 200

    response = client.get(f"/eleves/etat-par-statut?year_id={configured_school['year_id']}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "État par statut d'élève" in html
    assert "Année scolaire 2026-2027" in html
    assert "un élève peut porter plusieurs statuts" in html
    assert "CM2 A" in html and "CE1" in html
    assert "Synthèse annuelle par statut" in html
    assert "Exporter Excel" in html
    assert "-webkit-print-color-adjust: exact !important" in html
    assert "print-color-adjust: exact !important" in html
    assert "color: #983555 !important" in html
    assert "font-size: 9pt !important" in html

    export_response = client.get(
        f"/eleves/etat-par-statut/excel?year_id={configured_school['year_id']}"
    )
    assert export_response.status_code == 200
    assert export_response.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    workbook = load_workbook(BytesIO(export_response.data), data_only=True)
    detail = workbook["Par classe"]
    summary = workbook["Total année"]
    assert detail["A1"].value == "ÉTAT PAR STATUT D'ÉLÈVE"

    detail_rows = list(detail.iter_rows(values_only=True))
    pdi_cm2 = next(row for row in detail_rows if row[0] == "CM2 A" and row[1] == "PDI")
    affecte_cm2 = next(row for row in detail_rows if row[0] == "CM2 A" and row[1] == "Affecté")
    cm2_unique = next(row for row in detail_rows if row[0] == "CM2 A" and row[1] == "EFFECTIF UNIQUE DE LA CLASSE")
    assert pdi_cm2[2:] == (1, 1, 2)
    assert affecte_cm2[2:] == (0, 1, 1)
    assert cm2_unique[2:] == (1, 1, 2)

    summary_rows = list(summary.iter_rows(values_only=True))
    pdi_year = next(row for row in summary_rows if row[0] == "PDI")
    affecte_year = next(row for row in summary_rows if row[0] == "Affecté")
    unique_year = next(row for row in summary_rows if row[0] == "EFFECTIF UNIQUE DE L'ANNÉE")
    assert pdi_year[1:] == (1, 1, 2)
    assert affecte_year[1:] == (1, 1, 2)
    assert unique_year[1:] == (2, 1, 3)


def test_student_status_report_respects_teacher_class_scope_and_rejects_other_year(
    app, client, configured_school
):
    _prepare_report_population(app, configured_school)
    assert _login(client, "titulaire_cm2", "Titulaire2026!").status_code == 200

    response = client.get(f"/eleves/etat-par-statut?year_id={configured_school['year_id']}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "CM2 A" in html
    assert "CE1" not in html

    forbidden = client.get("/eleves/etat-par-statut?year_id=999999")
    assert forbidden.status_code == 403
