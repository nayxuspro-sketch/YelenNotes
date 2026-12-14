import json
from datetime import date

import fitz

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EstablishmentSettings, EvaluationPeriod, Subject, User
from yelen_notes.services.calculation_service import compute_annual_class_results, compute_period_class_results
from yelen_notes.services.pdf_service import generate_annual_bulletins_pdf, generate_periodic_bulletins_pdf
from yelen_notes.services.student_service import create_and_enroll_student
from yelen_notes.services.grade_service import upsert_single_grade


def test_post_primary_periodic_and_annual_bulletins_use_only_cycle_director_as_signatory(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        academic_class.titulaire_name = "Mme Titulaire Secondaire"
        academic_class.director_title = "Directeur de classe"
        academic_class.director_name = "M. Ancien Directeur"
        settings = EstablishmentSettings.get_singleton()
        settings.cycle_directors_json = json.dumps(
            {
                academic_class.cycle_name: {
                    "title": "Responsable de cycle",
                    "name": "Mme Responsable Cycle",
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

    periodic_text = " ".join(page.get_text() for page in fitz.open(stream=periodic_pdf, filetype="pdf"))
    annual_text = " ".join(page.get_text() for page in fitz.open(stream=annual_pdf, filetype="pdf"))
    for text in (periodic_text, annual_text):
        assert "Responsable de cycle" in text
        assert "Mme Responsable Cycle" in text
        assert "Mme Titulaire Secondaire" not in text
        assert "M. Ancien Directeur" not in text
        assert "Observations de l’enseignant" in text
        assert "signature du Titulaire" not in text
