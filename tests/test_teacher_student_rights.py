from datetime import date
import re

from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    Student,
    TeacherClassAssignment,
    User,
)
from yelen_notes.security import (
    has_permission,
    user_can_create_class_students,
    user_can_edit_class_students,
)
from yelen_notes.services.student_service import create_and_enroll_student


def _login(client, username, password):
    page = client.get("/connexion")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    payload = {"username": username, "password": password}
    if token:
        payload["csrf_token"] = token.group(1).decode()
    assert client.post("/connexion", data=payload).status_code == 302


def test_teacher_can_create_edit_and_toggle_students_in_assigned_class(
    app, client, configured_school
):
    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        teacher.set_password("teacher-password")
        teacher.is_active = True
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        assignment = TeacherClassAssignment.query.filter_by(
            user_id=teacher.id, class_id=academic_class.id
        ).one()
        # Student administration in an assigned class must not depend on grade-entry flag.
        assignment.can_edit_grades = False
        enrollment = create_and_enroll_student(
            academic_class=academic_class,
            last_name="BADO",
            first_names="Issa",
            sex="M",
            birth_date=date(2015, 6, 4),
            commit=True,
        )
        teacher_id, enrollment_id, class_id = teacher.id, enrollment.id, academic_class.id
        assert has_permission(teacher, "students.create")
        assert has_permission(teacher, "students.update")
        assert has_permission(teacher, "students.delete")
        assert user_can_create_class_students(teacher, academic_class)
        assert user_can_edit_class_students(teacher, academic_class)

    _login(client, "titulaire_cm2", "teacher-password")
    page = client.get(f"/eleves/{enrollment_id}")
    assert page.status_code == 200
    csrf = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page.data).group(1).decode()
    response = client.post(
        f"/eleves/{enrollment_id}/statut",
        data={"csrf_token": csrf, "is_active": "0", "reason": "Sortie"},
    )
    assert response.status_code == 302
    with app.app_context():
        enrollment = db.session.get(ClassEnrollment, enrollment_id)
        assert enrollment.is_active is False


def test_teacher_cannot_edit_students_outside_assigned_classes(app, configured_school):
    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        unassigned = db.session.get(AcademicClass, configured_school["ce1_id"])

        assert user_can_create_class_students(teacher, unassigned) is False
        assert user_can_edit_class_students(teacher, unassigned) is False
