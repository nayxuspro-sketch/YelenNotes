from datetime import date
from decimal import Decimal
from io import BytesIO
import json

import fitz
from PIL import Image, ImageDraw
from reportlab.lib.units import mm

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    Grade,
    PaperAssessment,
    PaperAssessmentSheet,
    Student,
    User,
)
from yelen_notes.services.paper_assessment_service import (
    BUBBLE_X_MM,
    QUESTION_STEP_MM,
    QUESTION_TOP_MM,
    detect_marked_answers,
)


def _login(client, username="directeur", password="Directeur2026!"):
    page = client.get("/connexion")
    response = client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    return client


def _photo_from_pdf(pdf_bytes, marked):
    page = fitz.open(stream=pdf_bytes, filetype="pdf")[0]
    pixmap = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
    image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
    draw = ImageDraw.Draw(image)
    for question_index, choice_index in marked:
        x = BUBBLE_X_MM[choice_index] * mm * 3
        y = (QUESTION_TOP_MM + question_index * QUESTION_STEP_MM) * mm * 3
        radius = 1.3 * mm * 3
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill="black")
    output = BytesIO()
    image.rotate(4, expand=True, fillcolor="white").save(output, format="JPEG", quality=94)
    return output.getvalue()


def _create_assessment(client, class_id, period_id, subject_id):
    with client.application.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        student = Student(
            unique_code=f"PHOTO-{class_id}",
            last_name="TEST",
            first_names="Élève",
            sex="F",
            birth_date=date(2015, 1, 1),
        )
        db.session.add(student)
        db.session.flush()
        db.session.add(ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            school_year_id=academic_class.school_year_id,
            roll_number=1,
            is_active=True,
        ))
        db.session.commit()
    page = client.get(
        f"/notes/evaluations-photo?class_id={class_id}&period_id={period_id}"
    )
    assert page.status_code == 200
    csrf = extract_csrf_token(page.data)
    data = {
        "csrf_token": csrf,
        "title": "Composition QCM — fractions",
        "class_id": str(class_id),
        "period_id": str(period_id),
        "subject_id": str(subject_id),
        "question_count": "5",
        "answer_1": "A",
        "answer_2": "B",
        "answer_3": "C",
        "answer_4": "D",
        "answer_5": "A",
    }
    response = client.post(
        "/notes/evaluations-photo/creer", data=data, follow_redirects=True
    )
    assert response.status_code == 200
    assert "Composition QCM" in response.get_data(as_text=True)
    with client.application.app_context():
        assessment = PaperAssessment.query.one()
        sheet = PaperAssessmentSheet.query.filter_by(assessment_id=assessment.id).join(
            ClassEnrollment
        ).order_by(ClassEnrollment.roll_number, ClassEnrollment.id).first()
        return assessment.id, sheet.id, csrf


def _scan_sheet(client, assessment_id, sheet_id, csrf, marked):
    pdf = client.get(f"/notes/evaluations-photo/{assessment_id}/grilles.pdf")
    assert pdf.status_code == 200
    assert pdf.mimetype == "application/pdf"
    photo = _photo_from_pdf(pdf.data, marked)
    uploaded = client.post(
        f"/notes/evaluations-photo/{assessment_id}/analyser",
        data={"csrf_token": csrf, "photo": (BytesIO(photo), "copie.jpg")},
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert uploaded.status_code == 302
    assert f"/copies/{sheet_id}" in uploaded.headers["Location"]
    return uploaded.headers["Location"]


def test_omr_detects_answers_from_rotated_photo_and_leaves_blank_cells_for_review(app, configured_school):
    client = _login(app.test_client())
    class_id, period_id, subject_id = (
        configured_school["cm2_id"],
        configured_school["t1_id"],
        configured_school["s_lec_id"],
    )
    assessment_id, sheet_id, csrf = _create_assessment(client, class_id, period_id, subject_id)
    location = _scan_sheet(client, assessment_id, sheet_id, csrf, [(0, 0), (1, 2), (3, 1)])
    review = client.get(location)
    assert review.status_code == 200
    assert "La validation humaine est obligatoire" in review.get_data(as_text=True)

    with app.app_context():
        sheet = db.session.get(PaperAssessmentSheet, sheet_id)
        assert json.loads(sheet.detected_answers_json) == ["A", "C", None, "B", None]
        assert sheet.status == "TO_REVIEW"
        assert Grade.query.count() == 0

    response = client.post(
        location,
        data={
            "csrf_token": extract_csrf_token(review.data),
            "answer_1": "A",
            "answer_2": "B",
            "answer_3": "C",
            "answer_4": "D",
            "answer_5": "A",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "5/5" in response.get_data(as_text=True)
    with app.app_context():
        sheet = db.session.get(PaperAssessmentSheet, sheet_id)
        grade = Grade.query.one()
        assert sheet.status == "CONFIRMED"
        assert grade.numeric_value == 10
        assert grade.comment.startswith("Évaluation QCM vérifiée")


def test_existing_grade_requires_explicit_replacement(app, configured_school):
    client = _login(app.test_client())
    class_id, period_id, subject_id = (
        configured_school["cm2_id"],
        configured_school["t1_id"],
        configured_school["s_lec_id"],
    )
    assessment_id, sheet_id, csrf = _create_assessment(client, class_id, period_id, subject_id)
    with app.app_context():
        sheet = db.session.get(PaperAssessmentSheet, sheet_id)
        actor = User.query.filter_by(username="directeur").one()
        db.session.add(Grade(
            enrollment_id=sheet.enrollment_id,
            period_id=period_id,
            subject_id=subject_id,
            status="NUMERIQUE",
            numeric_value=Decimal("8"),
            version=1,
            entered_by_id=actor.id,
            updated_by_id=actor.id,
        ))
        db.session.commit()

    location = _scan_sheet(client, assessment_id, sheet_id, csrf, [(0, 0), (1, 1), (2, 2), (3, 3), (4, 0)])
    page = client.get(location)
    answers = {
        "csrf_token": extract_csrf_token(page.data),
        "answer_1": "A", "answer_2": "B", "answer_3": "C", "answer_4": "D", "answer_5": "A",
    }
    rejected = client.post(location, data=answers, follow_redirects=True)
    assert "Confirmez explicitement son remplacement" in rejected.get_data(as_text=True)
    with app.app_context():
        assert Grade.query.one().numeric_value == 8
        assert db.session.get(PaperAssessmentSheet, sheet_id).status == "TO_REVIEW"

    answers["replace_existing"] = "1"
    saved = client.post(location, data=answers, follow_redirects=True)
    assert saved.status_code == 200
    with app.app_context():
        assert Grade.query.one().numeric_value == 10
        assert db.session.get(PaperAssessmentSheet, sheet_id).status == "CONFIRMED"


def test_omr_rejects_insufficient_qr_markers(app, configured_school):
    client = _login(app.test_client())
    class_id, period_id, subject_id = (
        configured_school["cm2_id"],
        configured_school["t1_id"],
        configured_school["s_lec_id"],
    )
    assessment_id, _sheet_id, _csrf = _create_assessment(client, class_id, period_id, subject_id)
    pdf = client.get(f"/notes/evaluations-photo/{assessment_id}/grilles.pdf")
    image = Image.open(BytesIO(fitz.open(stream=pdf.data, filetype="pdf")[0].get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")))
    crop = image.crop((0, 0, image.width // 2, image.height // 2))
    raw = BytesIO()
    crop.save(raw, format="PNG")
    try:
        detect_marked_answers(raw.getvalue(), 5)
    except ValueError as exc:
        assert "repères QR" in str(exc)
    else:
        raise AssertionError("A cropped sheet without enough markers should be rejected")


def test_user_without_paper_assessment_permission_is_denied(app, configured_school):
    client = _login(app.test_client(), "lecteur", "Lecteur2026!")
    response = client.get("/notes/evaluations-photo")
    assert response.status_code == 403
