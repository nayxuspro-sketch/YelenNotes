from datetime import date
import json

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EstablishmentSettings, EvaluationPeriod, Grade, Subject, User
from yelen_notes.services.calculation_service import (
    compute_period_class_results,
    format_compact_decimal_fr,
)
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.student_service import create_and_enroll_student


def _login(client, username, password):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "username": username,
            "password": password,
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_grade_navigation_shortcuts_without_context_return_to_grade_selection(app, client, configured_school):
    _login(client, "admin", "AdminPass2026!")

    for path in (
        "/notes/bilan-trimestriel",
        "/notes/releve/imprimer",
        "/notes/releve-vierge/imprimer",
    ):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["Location"].startswith("/notes")


def test_grade_entry_offers_teacher_signed_printable_subject_sheet(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        subject.teacher_id = teacher.id
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2015, 8, 8),
        )
        enrollment.roll_number = 8
        upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input="8.5",
            actor=teacher,
        )

    _login(client, "admin", "AdminPass2026!")
    entry = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    assert entry.status_code == 200
    assert b"Imprimer le relev\xc3\xa9 de Lecture" in entry.data
    entry_html = entry.get_data(as_text=True)
    assert "grade-matrix-frozen-name" in entry_html
    assert "grade-matrix-frozen-sex" in entry_html

    sheet = client.get(
        "/notes/releve/imprimer"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    html = sheet.data.decode("utf-8")
    assert sheet.status_code == 200
    assert "DIALLO Fatou" in html
    assert 'class="number">1</td>' in html
    assert "N° d’ordre" in html
    assert "8,5" in html
    assert "Titulaire CM2" in html
    assert "Imprimer la fiche" in html

    report = client.get(
        "/resultats/releve"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    report_html = report.get_data(as_text=True)
    assert report.status_code == 200
    assert "N° d’ordre" in report_html
    assert '<td class="text-center yn-tabular">1</td>' in report_html


def test_primary_prints_all_subjects_with_class_teacher_as_signatory(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Primaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        lecture = db.session.get(Subject, configured_school["s_lec_id"])
        calcul = db.session.get(Subject, configured_school["s_calc_id"])
        sport = db.session.get(Subject, configured_school["s_sport_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2015, 8, 8),
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=lecture, raw_input="8.5", actor=teacher
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=calcul, raw_input="17", actor=teacher
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=sport, raw_input="9", actor=teacher
        )
        second_enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="TRAORÉ",
            first_names="Issa",
            sex="M",
            birth_date=date(2015, 8, 8),
        )
        for subject, value in ((lecture, "6"), (calcul, "12"), (sport, "7")):
            upsert_single_grade(
                enrollment=second_enrollment, period=period, subject=subject, raw_input=value, actor=teacher
            )
        results = compute_period_class_results(academic_class, period)
        row = results.all_rows_by_enrollment[enrollment.id]
        second_row = results.all_rows_by_enrollment[second_enrollment.id]
        expected_total = format_compact_decimal_fr(row.total_weighted_points)
        expected_average = row.display_average
        expected_rank = row.rank_label
        expected_second_rank = second_row.rank_label
        enrollment_id = enrollment.id
        lecture_id = lecture.id
        lecture_grade = Grade.query.filter_by(
            enrollment_id=enrollment.id, subject_id=lecture.id, period_id=period.id
        ).one()
        lecture_version = lecture_grade.version

    _login(client, "admin", "AdminPass2026!")
    entry = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert entry.status_code == 200
    assert b"Imprimer le relev\xc3\xa9 complet" in entry.data
    assert b"Fiche de contr\xc3\xb4le des notes pond\xc3\xa9r\xc3\xa9es" not in entry.data
    assert b"Fiche vierge \xc3\xa0 imprimer" in entry.data
    entry_html = entry.data.decode("utf-8")
    assert '<th class="text-center" style="min-width: 92px;">Total</th>' in entry_html
    assert expected_total in entry_html

    blank_sheet = client.get(
        "/notes/releve-vierge/imprimer?all=1"
        f"&class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    blank_html = blank_sheet.data.decode("utf-8")
    assert blank_sheet.status_code == 200
    assert "Lecture" in blank_html and "Calcul" in blank_html and "Sport" in blank_html
    assert "Mme SAWADOGO Rasmata" in blank_html
    assert "8,5" not in blank_html and ">17<" not in blank_html
    assert '<th class="col-total">TOTAL</th>' in blank_html
    assert blank_html.index('class="col-total">TOTAL') < blank_html.index('class="col-average">MOYENNE')
    assert "size:A4 landscape" in blank_html
    print_css = client.get("/static/css/app.css").data.decode("utf-8")
    assert 'counter(page) "/" counter(pages)' in print_css

    sheet = client.get(
        "/notes/releve/imprimer?all=1"
        f"&class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    html = sheet.data.decode("utf-8")
    assert sheet.status_code == 200
    assert "Lecture" in html and "Calcul" in html and "Sport" in html
    assert "8,5" in html and "17" in html
    assert '<th class="score total-points">TOTAL</th>' in html
    assert '<th class="score student-average">MOYENNE</th>' in html
    assert '<th class="score student-rank">RANG</th>' in html
    assert html.index('class="score total-points">TOTAL') < html.index('class="score student-average">MOYENNE')
    assert html.index('class="score student-average">MOYENNE') < html.index('class="score student-rank">RANG')
    assert html.index("DIALLO Fatou") < html.index("TRAORÉ Issa")
    assert expected_rank in html and expected_second_rank in html
    assert ".grade-sheet-all .grade-sheet-table th.total-points{background:#173b52;color:#fff}" in html
    assert expected_total in html
    assert expected_average in html
    assert "Mme SAWADOGO Rasmata" in html
    assert html.index("Visa de l’enseignant(e)") < html.index("signature-line") < html.index("Mme SAWADOGO Rasmata")
    assert ".signature-line{height:24mm}" in html
    assert "size:A4 landscape" in html

    saved = client.post(
        "/notes/api/cellule",
        json={
            "enrollment_id": enrollment_id,
            "period_id": configured_school["t1_id"],
            "subject_id": lecture_id,
            "value": "9",
            "version": lecture_version,
        },
        headers={"X-CSRFToken": extract_csrf_token(entry.data)},
    )
    assert saved.status_code == 200
    saved_data = saved.get_json()
    assert "display_total_points" in saved_data["student_summary"]
    with app.app_context():
        updated_results = compute_period_class_results(
            db.session.get(AcademicClass, configured_school["cm2_id"]),
            db.session.get(EvaluationPeriod, configured_school["t1_id"]),
        )
        updated_row = updated_results.all_rows_by_enrollment[enrollment_id]
        updated_total = format_compact_decimal_fr(updated_row.total_weighted_points)
    assert saved_data["student_summary"]["display_total_points"] == updated_total


def test_secondary_average_check_sheet_shows_subject_averages_and_cycle_signature(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        lecture = db.session.get(Subject, configured_school["s_lec_id"])
        calcul = db.session.get(Subject, configured_school["s_calc_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2015, 8, 8),
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=lecture, raw_input="8.5", actor=teacher
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=calcul, raw_input="17", actor=teacher
        )
        settings = EstablishmentSettings.get_singleton()
        settings.locality = "Ouagadougou"
        settings.cycle_directors_json = json.dumps({
            "Post-primaire et Secondaire": {
                "title": "Le Proviseur",
                "name": "M. OUEDRAOGO Karim",
            }
        })
        db.session.commit()

    _login(client, "admin", "AdminPass2026!")
    entry = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert entry.status_code == 200
    assert b"Fiche de contr\xc3\xb4le des moyennes" in entry.data
    assert b"Fiche de contr\xc3\xb4le des notes pond\xc3\xa9r\xc3\xa9es" in entry.data

    query = f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    average_response = client.get("/notes/fiche-controle-moyennes" + query)
    average_html = average_response.get_data(as_text=True)
    assert average_response.status_code == 200
    assert "Fiche de contrôle des moyennes" in average_html
    assert "DIALLO Fatou" in average_html
    assert "Moyenne / 10" in average_html and "Moyenne / 20" in average_html
    assert "8,5" in average_html and "17" in average_html
    assert "TOTAL<br><small>pondéré</small>" not in average_html
    assert "setAverageCheckPrintDate" in average_html
    assert "Fait à Ouagadougou le <span id=\"average-check-print-date\">" in average_html
    assert "Date d’impression du document" in average_html

    weighted_response = client.get("/notes/fiche-controle-notes-ponderees" + query)
    weighted_html = weighted_response.get_data(as_text=True)
    assert weighted_response.status_code == 200
    assert "Fiche de contrôle des notes pondérées" in weighted_html
    assert "DIALLO Fatou" in weighted_html
    assert "Barème / 10 · coef. 2" in weighted_html and "Barème / 20 · coef. 2" in weighted_html
    assert "TOTAL<br><small>pondéré</small>" in weighted_html
    assert "17,00" in weighted_html
    assert 'class="weighted-total-value">34<' in weighted_html
    assert "—" in weighted_html
    assert "M. OUEDRAOGO Karim" in weighted_html
    assert "Le Proviseur" in weighted_html
    assert (
        weighted_html.index('<strong class="signature-title">Le Proviseur</strong>')
        < weighted_html.index('<div class="signature-blank"></div>')
        < weighted_html.index('<strong class="signature-name">M. OUEDRAOGO Karim</strong>')
    )
    assert "Ouagadougou" in weighted_html
    assert (
        average_html.index('<strong class="signature-title">Le Proviseur</strong>')
        < average_html.index('<div class="signature-blank"></div>')
        < average_html.index('<strong class="signature-name">M. OUEDRAOGO Karim</strong>')
    )
    assert "Fait à Ouagadougou le <span id=\"average-check-print-date\">" in weighted_html
    assert "Date d’impression du document" in weighted_html
    assert "setAverageCheckPrintDate" in weighted_html
    assert "size:A4 landscape" in weighted_html


def test_secondary_average_check_sheet_is_forbidden_for_primary_classes(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Primaire"

    _login(client, "admin", "AdminPass2026!")
    query = f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    for path in ("/notes/fiche-controle-moyennes", "/notes/fiche-controle-notes-ponderees"):
        response = client.get(path + query)
        assert response.status_code == 403


def test_grade_sheet_rejects_subject_from_another_class(app, client, configured_school):
    with app.app_context():
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        subject_id = subject.id

    _login(client, "admin", "AdminPass2026!")
    response = client.get(
        "/notes/releve/imprimer"
        f"?class_id={configured_school['ce1_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={subject_id}"
    )
    assert response.status_code == 403


def test_secondary_blank_sheet_is_empty_and_signed_by_subject_teacher(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et secondaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        subject.teacher_id = teacher.id
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="DIALLO",
            first_names="Fatou",
            sex="F",
            birth_date=date(2015, 8, 8),
        )
        upsert_single_grade(
            enrollment=enrollment, period=period, subject=subject, raw_input="8.5", actor=teacher
        )

    _login(client, "admin", "AdminPass2026!")
    entry = client.get(
        f"/notes?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    assert entry.status_code == 200
    assert b"Fiche vierge \xc3\xa0 imprimer" in entry.data

    sheet = client.get(
        "/notes/releve-vierge/imprimer"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    html = sheet.data.decode("utf-8")
    assert sheet.status_code == 200
    assert "DIALLO Fatou" in html
    assert "Titulaire CM2" in html
    assert "D1" in html and "D2" in html and "D3" in html
    assert "NOTE<br>CLASSE" in html and "COMPOS." in html and "NOTE<br>POND." in html
    assert "8,5" not in html
    assert "Imprimer la fiche vierge" in html


def test_blank_grade_sheet_is_forbidden_outside_post_primary_secondary(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Primaire"

    _login(client, "admin", "AdminPass2026!")
    response = client.get(
        "/notes/releve-vierge/imprimer"
        f"?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&subject_id={configured_school['s_lec_id']}"
    )
    assert response.status_code == 403
