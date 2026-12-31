from datetime import date
from decimal import Decimal

import fitz

from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    ConductCategory,
    ConductPeriodPolicy,
    Student,
    StudentConductEvent,
)
from yelen_notes.services.conduct_service import conduct_score
from conftest import extract_csrf_token


def _login(client):
    page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(page.data)
    return client.post("/connexion", data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token}, follow_redirects=True)


def _post(client, endpoint, token, data):
    return client.post(endpoint, data={"csrf_token": token, **data}, follow_redirects=True)


def test_conduct_scale_categories_pending_approval_and_bulletin_preview(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire"
        student = Student(
            unique_code="COND-001", last_name="KABORE", first_names="Awa", sex="F",
            birth_date=date(2010, 4, 3),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            school_year_id=configured_school["year_id"],
            roll_number=1,
            is_active=True,
        )
        db.session.add(enrollment)
        db.session.commit()
        enrollment_id = enrollment.id

    assert _login(client).status_code == 200
    url = f"/conduite?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    page = client.get(url)
    assert page.status_code == 200
    assert "Suivi de la conduite" in page.get_data(as_text=True)
    token = extract_csrf_token(page.data)

    configured = _post(client, "/conduite", token, {
        "action": "configure_policy", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "initial_score": "18",
        "minimum_score": "0", "maximum_score": "20", "validator_ids": [str(configured_school["admin_id"])],
    })
    assert configured.status_code == 200
    category_response = _post(client, "/conduite", token, {
        "action": "save_category", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "label": "Absence non justifiée",
        "kind": "PENALTY", "points": "2.5", "source_type": "MANUAL",
        "justification_filter": "ANY", "active": "1",
    })
    assert category_response.status_code == 200
    with app.app_context():
        category = ConductCategory.query.filter_by(label="Absence non justifiée").one()
        category_id = category.id

    submitted = _post(client, "/conduite", token, {
        "action": "submit_event", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "enrollment_id": str(enrollment_id),
        "category_id": str(category_id), "event_date": "2026-11-15", "description": "Absence constatée",
        "refer_to_council": "1",
    })
    assert submitted.status_code == 200
    with app.app_context():
        event = StudentConductEvent.query.one()
        event_id = event.id
        assert event.status == "PENDING"
        assert conduct_score(enrollment_id, configured_school["t1_id"])["score"] == Decimal("18.00")

    approved = _post(client, "/conduite", token, {
        "action": "approve", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "event_id": str(event_id),
        "validation_note": "Vérifié",
    })
    assert approved.status_code == 200
    with app.app_context():
        result = conduct_score(enrollment_id, configured_school["t1_id"])
        assert result["penalties"] == Decimal("2.50")
        assert result["score"] == Decimal("15.50")
        policy = ConductPeriodPolicy.query.filter_by(period_id=configured_school["t1_id"]).one()
        assert policy.validators[0].user_id == configured_school["admin_id"]
        assert event.council_status == "REFERRED"

    council_decision = _post(client, "/conduite", token, {
        "action": "decide_council", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "event_id": str(event_id),
        "council_decision_note": "Mesure éducative décidée par le conseil.",
    })
    assert council_decision.status_code == 200
    with app.app_context():
        assert db.session.get(StudentConductEvent, event_id).council_status == "DECIDED"

    bonus_response = _post(client, "/conduite", token, {
        "action": "save_category", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "label": "Effort remarquable",
        "kind": "BONUS", "points": "1.5", "source_type": "BEHAVIOR",
        "justification_filter": "ANY", "active": "1",
    })
    assert bonus_response.status_code == 200
    with app.app_context():
        bonus_category_id = ConductCategory.query.filter_by(label="Effort remarquable").one().id
    bonus_event_response = _post(client, "/conduite", token, {
        "action": "submit_event", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "enrollment_id": str(enrollment_id),
        "category_id": str(bonus_category_id), "event_date": "2026-12-10", "description": "Aide à ses camarades",
    })
    assert bonus_event_response.status_code == 200
    with app.app_context():
        bonus_event = StudentConductEvent.query.filter_by(category_id=bonus_category_id).one()
        bonus_event_id = bonus_event.id
    bonus_approval = _post(client, "/conduite", token, {
        "action": "approve", "class_id": configured_school["cm2_id"],
        "period_id": configured_school["t1_id"], "event_id": str(bonus_event_id),
    })
    assert bonus_approval.status_code == 200
    with app.app_context():
        result = conduct_score(enrollment_id, configured_school["t1_id"])
        assert result["penalties"] == Decimal("2.50")
        assert result["bonuses"] == Decimal("1.50")
        assert result["score"] == Decimal("17.00")

    bulletin = client.get(
        f"/resultats/bulletins?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
    )
    assert bulletin.status_code == 200
    assert "CONDUITE · Premier Trimestre" in bulletin.get_data(as_text=True)
    pdf_response = client.get(
        f"/resultats/bulletins/pdf?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}"
        f"&scope=PERIODE&enrollment_id={enrollment_id}"
    )
    assert pdf_response.status_code == 200
    with fitz.open(stream=pdf_response.data, filetype="pdf") as document:
        pdf_text = "\\n".join(page.get_text() for page in document)
    assert "NOTE DE CONDUITE" in pdf_text
    assert "17 / 20" in pdf_text


def test_conduct_feature_rejects_primary_classes(app, client, configured_school):
    _login(client)
    page = client.get(f"/conduite?class_id={configured_school['cm2_id']}&period_id={configured_school['t1_id']}")
    assert page.status_code == 200
    # The fixture's CM2 class has no post-primary or secondary cycle configured.
    assert "Aucune classe de post-primaire ou secondaire" in page.get_data(as_text=True)
