"""Tests de l'assistant de remédiation déterministe, local et réservé au réseau."""

from datetime import date
from decimal import Decimal
import hashlib
from pathlib import Path

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    CurriculumCoverageEntry,
    EvaluationPeriod,
    Grade,
    LicenseFeatureAvailability,
    PedagogicalResource,
    Permission,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    Role,
    Student,
    StudentAbsenceRecord,
    Subject,
    TeacherClassAssignment,
    UserPermissionOverride,
    User,
    UserRole,
    LICENSE_MONOPOSTE,
)
from yelen_notes.security import invalidate_rbac_cache
from yelen_notes.services.pedagogical_library_service import resource_file_path
from yelen_notes.services.pedagogy_service import RemediationSignal
from yelen_notes.services.remediation_assistant_service import (
    build_remediation_plan,
    match_library_resources,
)


def _login(client, username="admin", password="AdminPass2026!"):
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


def _create_test_resource(app, class_id, subject_id, title="Exercice de compréhension", notion="Compréhension"):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        subject = db.session.get(Subject, subject_id)
        actor = User.query.filter_by(username="admin").one()
        content = b"%PDF-1.4\n% test local resource\n"
        storage_key = f"{hashlib.sha256(title.encode('utf-8')).hexdigest()[:32]}.pdf"
        establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
        resource = PedagogicalResource(
            establishment_id=establishment_id,
            title=title,
            description="Support court pour la séance de reprise.",
            educational_level=academic_class.level_label or academic_class.name,
            subject=subject.name,
            notion=notion,
            storage_key=storage_key,
            original_filename=f"{storage_key[:8]}.pdf",
            file_extension=".pdf",
            media_type="application/pdf",
            file_size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            created_by_id=actor.id,
        )
        db.session.add(resource)
        db.session.flush()
        resource_id = resource.id
        path = resource_file_path(app.config["RUNTIME_PATHS"], establishment_id, storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(content)
        db.session.commit()
        return resource_id, path


def test_rule_plan_explains_triggers_and_gives_teacher_controlled_steps():
    signal = RemediationSignal(
        student_name="Élève test",
        roll_number=3,
        subject_name="Lecture",
        current_score=Decimal("4"),
        reference_scale=Decimal("10"),
        score_percent=Decimal("40"),
        previous_score=Decimal("8"),
        change_points=Decimal("-40"),
        reason="Résultat inférieur à la moitié ; baisse marquée",
        suggestion="Piste générale.",
    )
    plan = build_remediation_plan(signal)
    assert [rule.code for rule in plan.rules] == ["LOW_SCORE", "DECLINE"]
    assert "40 %" in plan.rules[0].explanation
    assert "-40 points" in plan.rules[1].explanation
    assert len(plan.steps) == 3
    assert "diagnostic" not in " ".join(plan.steps).casefold()


def test_attendance_context_never_changes_numeric_triggers_or_claims_causation():
    signal = RemediationSignal(
        student_name="Élève test",
        roll_number=3,
        subject_name="Lecture",
        current_score=Decimal("6"),
        reference_scale=Decimal("10"),
        score_percent=Decimal("60"),
        previous_score=None,
        change_points=None,
        reason="",
        suggestion="",
    )
    without_attendance = build_remediation_plan(signal)
    with_attendance = build_remediation_plan(signal, attendance_context=True)

    assert with_attendance.rules == without_attendance.rules == ()
    assert "ne pas supposer que cela explique le résultat" in with_attendance.steps[0]
    assert len(with_attendance.steps) == len(without_attendance.steps) + 1


def test_library_matching_uses_exact_normalized_subject_level_and_review_topic(app, configured_school):
    class_id = configured_school["cm2_id"]
    subject_id = configured_school["s_lec_id"]
    matching_id, _ = _create_test_resource(app, class_id, subject_id, notion="Compréhension")
    general_id, _ = _create_test_resource(app, class_id, subject_id, title="Fiche générale", notion="")
    wrong_notion_id, _ = _create_test_resource(app, class_id, subject_id, title="Grammaire", notion="Grammaire")

    with app.app_context():
        resources = PedagogicalResource.query.order_by(PedagogicalResource.title).all()
        matches = match_library_resources(
            resources,
            level_labels=("CM2", "CM2 A"),
            subject_name="lecture",
            review_topics=("COMPREHENSION",),
        )
        assert [match.resource.id for match in matches] == [matching_id, general_id]
        assert "notion marquée" in matches[0].reason.casefold()
        assert wrong_notion_id not in [match.resource.id for match in matches]


def test_network_license_assistant_shows_rules_and_only_scoped_recommended_downloads(
    app, client, configured_school, network_license
):
    class_id, t1_id, t2_id, subject_id = (
        configured_school["cm2_id"],
        configured_school["t1_id"],
        configured_school["t2_id"],
        configured_school["s_lec_id"],
    )
    with app.app_context():
        academic_class = db.session.get(AcademicClass, class_id)
        subject = db.session.get(Subject, subject_id)
        admin = db.session.query(User).filter_by(username="admin").one()
        academic_class.cycle_name = "Post-primaire et Secondaire"
        teacher = User(
            username="assistant_reseau",
            full_name="Enseignante Réseau",
            role=ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
            establishment_id=academic_class.establishment_id,
            is_active=True,
        )
        teacher.set_password("AssistantReseau2026!")
        db.session.add(teacher)
        db.session.flush()
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_SECONDAIRE_RESEAU).one()
        db.session.add(UserRole(user_id=teacher.id, role_id=role.id))
        db.session.add(TeacherClassAssignment(
            user_id=teacher.id,
            class_id=class_id,
            can_edit_grades=True,
        ))
        subject.teacher_id = teacher.id
        student = Student(
            unique_code="REM-ASSISTANT-01",
            last_name="KABORE",
            first_names="Aminata",
            sex="F",
            birth_date=date(2015, 5, 4),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=class_id,
            school_year_id=academic_class.school_year_id,
            roll_number=7,
            is_active=True,
        )
        db.session.add(enrollment)
        db.session.flush()
        from yelen_notes.services.grade_service import upsert_single_grade
        upsert_single_grade(
            enrollment=enrollment,
            period=db.session.get(EvaluationPeriod, t1_id),
            subject=subject,
            raw_input="8",
            actor=admin,
        )
        upsert_single_grade(
            enrollment=enrollment,
            period=db.session.get(EvaluationPeriod, t2_id),
            subject=subject,
            raw_input="4",
            actor=admin,
        )
        db.session.add(CurriculumCoverageEntry(
            class_id=class_id,
            subject_id=subject_id,
            topic="Compréhension",
            status="TO_REVIEW",
            created_by_id=admin.id,
        ))
        db.session.add_all([
            StudentAbsenceRecord(
                establishment_id=academic_class.establishment_id or 1,
                enrollment_id=enrollment.id,
                event_date=date(2026, 11, 5),
                event_type="ABSENCE",
                recorded_by_id=admin.id,
            ),
            StudentAbsenceRecord(
                establishment_id=academic_class.establishment_id or 1,
                enrollment_id=enrollment.id,
                event_date=date(2026, 11, 8),
                event_type="RETARD",
                recorded_by_id=admin.id,
            ),
        ])
        enrollment_id = enrollment.id
        db.session.commit()
        invalidate_rbac_cache()

    resource_id, resource_path = _create_test_resource(app, class_id, subject_id)
    _login(client, "assistant_reseau", "AssistantReseau2026!")
    page = client.get(f"/notes/assistant-remediation?class_id={class_id}&period_id={t2_id}")
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert "Assistant de remédiation hors ligne" in text
    assert "Imprimer la fiche" in text
    assert "remediation-printout" in text
    assert "Fiche de remédiation" in text
    assert "@media print" in text
    assert "Résultat inférieur à 50 %" in text
    assert "Baisse d&#39;au moins 15 points" in text
    assert "Exercice de compréhension" in text
    assert "Commencer par « Compréhension »" in text
    assert "1 absence(s), 1 retard(s)" in text
    assert "Cette information ne constitue pas une explication du résultat" in text
    assert "Aucune décision n'est prise à la place de l'enseignant" in text
    assert "Assistant de remédiation" in page.get_data(as_text=True)
    with app.app_context():
        assert Grade.query.filter_by(enrollment_id=enrollment_id).count() == 2

    unauthorized_class = client.get(
        f"/notes/assistant-remediation?class_id={configured_school['ce1_id']}&period_id={t2_id}"
    )
    assert unauthorized_class.status_code == 404

    resource_page = client.get(
        f"/notes/assistant-remediation/ressource/{resource_id}?class_id={class_id}&period_id={t2_id}"
    )
    assert resource_page.status_code == 200
    assert resource_page.data.startswith(b"%PDF-1.4")
    assert resource_path.is_file()

    forged_resource = client.get(
        f"/notes/assistant-remediation/ressource/{resource_id}?class_id={configured_school['ce1_id']}&period_id={t2_id}"
    )
    assert forged_resource.status_code == 404

    with app.app_context():
        teacher = User.query.filter_by(username="assistant_reseau").one()
        admin = User.query.filter_by(username="admin").one()
        absence_permission = Permission.query.filter_by(code="absences.view").one()
        db.session.add(UserPermissionOverride(
            user_id=teacher.id,
            permission_id=absence_permission.id,
            effect="DENY",
            reason="Vérifier le cloisonnement du contexte d’assiduité",
            granted_by_id=admin.id,
        ))
        db.session.commit()
        invalidate_rbac_cache()
    page_without_attendance_right = client.get(
        f"/notes/assistant-remediation?class_id={class_id}&period_id={t2_id}"
    )
    assert page_without_attendance_right.status_code == 200
    restricted_text = page_without_attendance_right.get_data(as_text=True)
    assert "Le contexte d’assiduité n’est pas inclus" in restricted_text
    assert "1 absence(s), 1 retard(s)" not in restricted_text


def test_remediation_assistant_is_unavailable_on_monoposte_even_if_override_is_enabled(
    app, client, configured_school
):
    with app.app_context():
        db.session.add(LicenseFeatureAvailability(
            license_type=LICENSE_MONOPOSTE,
            feature_code="grades.remediation_assistant",
            is_enabled=True,
        ))
        db.session.commit()
    _login(client)
    response = client.get("/notes/assistant-remediation")
    assert response.status_code == 403

    with app.app_context():
        from yelen_notes.services.license_feature_service import is_feature_enabled
        assert is_feature_enabled("grades.remediation_assistant", LICENSE_MONOPOSTE) is False
