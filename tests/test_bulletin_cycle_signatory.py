import json
from datetime import date

import fitz

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EstablishmentSettings, EvaluationPeriod, Subject, User
from yelen_notes.services.calculation_service import compute_annual_class_results, compute_period_class_results
from yelen_notes.services.bulletin_signature_service import export_bulletin_public_key, verify_bulletin_pdf
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.pdf_service import generate_annual_bulletins_pdf, generate_periodic_bulletins_pdf
from yelen_notes.services.student_service import create_and_enroll_student


def test_post_primary_bulletins_show_local_analysis_print_place_date_and_signed_qr(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        academic_class.titulaire_name = "Mme Titulaire Secondaire"
        academic_class.director_title = "Directeur de classe"
        academic_class.director_name = "M. Ancien Directeur"
        settings = EstablishmentSettings.get_singleton()
        settings.locality = "Bobo-Dioulasso"
        settings.cycle_directors_json = json.dumps(
            {
                academic_class.cycle_name: {
                    "title": "Responsable du post-primaire et du secondaire",
                    "name": "Mariam Aïcha Traoré",
                }
            },
            ensure_ascii=False,
        )
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        teacher = db.session.get(User, configured_school["titulaire_id"])
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="OUÉDRAOGO",
            first_names="Aminata",
            sex="F",
            birth_date=date(2012, 5, 10),
            commit=False,
        )
        db.session.flush()
        upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input="8.5",
            actor=teacher,
        )
        periodic = compute_period_class_results(academic_class, period)
        annual = compute_annual_class_results(academic_class)
        paths = app.config["RUNTIME_PATHS"]
        periodic_pdf = generate_periodic_bulletins_pdf(settings, paths, periodic)
        annual_pdf = generate_annual_bulletins_pdf(settings, paths, annual)
        trusted_public_key, _key_id = export_bulletin_public_key(paths)

    periodic_text = " ".join(page.get_text() for page in fitz.open(stream=periodic_pdf, filetype="pdf"))
    annual_text = " ".join(page.get_text() for page in fitz.open(stream=annual_pdf, filetype="pdf"))
    for pdf_bytes, text in ((periodic_pdf, periodic_text), (annual_pdf, annual_text)):
        assert "Mme Titulaire Secondaire" not in text
        assert "M. Ancien Directeur" not in text
        assert "Analyse du travail de l’élève" in text
        assert "Recommandations pédagogiques" in text
        assert "moyenne descriptive normalisée" in text
        assert "Consolider les acquis" in text
        assert "Observations de l’enseignant" not in text
        assert "Décision et signature du responsable de cycle" not in text
        assert "Responsable du post-primaire et du secondaire" in text
        assert "Mariam Aïcha Traoré" in text
        assert text.index("Fait à Bobo-Dioulasso, le") < text.index("Responsable du post-primaire et du secondaire")
        assert text.index("Responsable du post-primaire et du secondaire") < text.index("Mariam Aïcha Traoré")
        pages = fitz.open(stream=pdf_bytes, filetype="pdf")
        signature_gap = None
        for page in pages:
            title_rects = page.search_for("Responsable du post-primaire et du secondaire")
            name_rects = page.search_for("Mariam Aïcha Traoré")
            if title_rects and name_rects:
                signature_gap = name_rects[0].y0 - title_rects[0].y1
                break
        assert signature_gap is not None and signature_gap >= 40
        assert verify_bulletin_pdf(pdf_bytes, trusted_public_key_pem=trusted_public_key)["bulletin_count"] == 1
