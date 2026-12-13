from datetime import date, time
import re

import fitz

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    EvaluationPeriod,
    Role,
    Subject,
    Student,
    StudentAbsenceRecord,
    TeacherClassAssignment,
    User,
    UserRole,
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
)
from yelen_notes.security import invalidate_rbac_cache, is_strictly_scoped_teacher


def _login(client, username, password):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "username": username,
            "password": password,
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=False,
    )


def test_secondary_network_role_is_predefined_and_restricted(app):
    with app.app_context():
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_SECONDAIRE_RESEAU).one()
        codes = {link.permission.code for link in role.role_permissions}

        assert role.name == "Enseignant Secondaire Multipostes Réseau"
        assert role.is_system is True
        assert codes == {
            "grades.view",
            "grades.create",
            "grades.update",
            "grades.delete",
            "grades.remediation_assistant.view",
            "absences.view",
            "absences.create",
            "absences.update",
            "timetables.view",
        }
        assert ROLE_ENSEIGNANT != role.code


def test_primary_network_role_is_predefined_with_synoptic_only(app):
    with app.app_context():
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU).one()
        codes = {link.permission.code for link in role.role_permissions}

        assert role.name == "Enseignant Primaire Multipostes Réseau"
        assert role.is_system is True
        assert codes == {
            "grades.view",
            "grades.create",
            "grades.update",
            "grades.delete",
            "grades.remediation_assistant.view",
            "absences.view",
            "absences.create",
            "absences.update",
            "synoptic.view",
            "timetables.view",
        }
        assert "bulletins.view" not in codes


def test_secondary_network_teacher_only_sees_allowed_menus_and_grade_page(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        teacher = User(
            username="enseignant_reseau",
            full_name="M. Enseignant Réseau",
            role=ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
            establishment_id=academic_class.establishment_id,
            is_active=True,
        )
        teacher.set_password("ReseauTeacher2026!")
        db.session.add(teacher)
        db.session.flush()
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_SECONDAIRE_RESEAU).one()
        db.session.add(UserRole(user_id=teacher.id, role_id=role.id))
        db.session.add(
            TeacherClassAssignment(
                user_id=teacher.id,
                class_id=academic_class.id,
                can_edit_grades=True,
            )
        )
        subject.teacher_id = teacher.id
        student = Student(
            unique_code="SECONDARY-NETWORK-ABSENCE",
            last_name="TEST",
            first_names="Moussa",
            sex="M",
            birth_date=date(2012, 3, 4),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            roll_number=1,
        )
        db.session.add(enrollment)
        db.session.flush()
        enrollment_id = enrollment.id
        class_id = academic_class.id
        period_id = period.id
        subject_id = subject.id
        db.session.commit()
        invalidate_rbac_cache()
        assert is_strictly_scoped_teacher(teacher)

    login_response = _login(client, "enseignant_reseau", "ReseauTeacher2026!")
    assert login_response.status_code == 302
    assert login_response.headers["Location"].endswith("/notes")

    absence_page = client.get(f"/suivi-absences?class_id={class_id}")
    assert absence_page.status_code == 200
    absence_html = absence_page.get_data(as_text=True)
    assert "Absences & Discipline" in absence_html
    assert "Élèves & Inscriptions" in absence_html
    assert '<span class="yn-nav-label">Tableau de bord</span>' not in absence_html
    for hidden_menu_markup in (
        '<span class="yn-nav-label">Années & Périodes</span>',
        '<span class="yn-nav-label">Gestion pédagogique</span>',
        '<span class="yn-nav-label">Bulletins et résultats</span>',
        '<span class="yn-nav-label">Tableau synoptique</span>',
        '<span class="yn-nav-label">Établissement & Logo</span>',
        'title="Paramètres de l\'établissement"',
    ):
        assert hidden_menu_markup not in absence_html
    assert "Enregistrement élève" not in absence_html
    assert "Inscription & Réinscription" not in absence_html
    assert 'id="absence-subject"' in absence_html
    assert "M. Enseignant Réseau" in absence_html
    assert "Titulaire de la classe" not in absence_html

    create_absence_response = client.post(
        "/suivi-absences",
        data={
            "csrf_token": extract_csrf_token(absence_page.data),
            "action": "create",
            "class_id": class_id,
            "enrollment_id": enrollment_id,
            "event_date": "2026-11-25",
            "event_type": "ABSENCE",
            "subject_id": subject_id,
            "start_time": "08:15",
            "end_time": "09:45",
            "notes": "Absence pendant le cours",
        },
        follow_redirects=False,
    )
    assert create_absence_response.status_code == 302
    with app.app_context():
        saved_absence = StudentAbsenceRecord.query.filter_by(
            enrollment_id=enrollment_id, subject_id=subject_id
        ).one()
        assert saved_absence.start_time == time(8, 15)
        assert saved_absence.end_time == time(9, 45)

    secondary_register = client.get(
        "/suivi-absences/registre/pdf"
        f"?class_id={class_id}&date_start=2026-11-25&date_end=2026-11-25"
        "&signatory_title=Directeur&signatory_last_name=KABORE&signatory_first_names=Paul"
    )
    assert secondary_register.status_code == 200
    secondary_register_text = " ".join(
        page.get_text()
        for page in fitz.open(stream=secondary_register.data, filetype="pdf")
    )
    assert "Lecture" in secondary_register_text
    assert "M. Enseignant Réseau" in secondary_register_text
    assert "Mme SAWADOGO Rasmata" not in secondary_register_text
    assert "KABORE Paul" in secondary_register_text

    grade_page = client.get(f"/notes?class_id={class_id}&period_id={period_id}")
    assert grade_page.status_code == 200
    grade_html = grade_page.get_data(as_text=True)
    assert "Saisie des notes" in grade_html
    assert "Progression & remédiation" not in grade_html
    assert "Observations bulletins" not in grade_html
    assert "Historique des saisies" not in grade_html
    assert "Bilan du trimestre" not in grade_html

    for path in (
        "/",
        "/annees-scolaires",
        "/periodes",
        "/eleves",
        "/classes",
        "/notes/bilan-trimestriel?class_id={class_id}&period_id={period_id}",
        "/notes/progression-remediation",
        "/notes/observations",
        "/notes/historique",
        "/resultats/bulletins",
        "/resultats/tableau-synoptique",
        "/etablissement",
    ):
        response = client.get(path.format(class_id=class_id, period_id=period_id))
        assert response.status_code == 403, f"Accès inattendu à {path}: {response.status_code}"


def test_primary_network_teacher_gets_synoptic_but_not_bulletins(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Primaire"
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        teacher = User(
            username="enseignant_primaire_reseau",
            full_name="Mme Enseignante Réseau",
            role=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
            establishment_id=academic_class.establishment_id,
            is_active=True,
        )
        teacher.set_password("PrimaireReseau2026!")
        db.session.add(teacher)
        db.session.flush()
        role = Role.query.filter_by(code=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU).one()
        db.session.add(UserRole(user_id=teacher.id, role_id=role.id))
        db.session.add(
            TeacherClassAssignment(
                user_id=teacher.id,
                class_id=academic_class.id,
                can_edit_grades=True,
            )
        )
        student = Student(
            unique_code="PRIMARY-NETWORK-ABSENCE",
            last_name="TEST",
            first_names="Awa",
            sex="F",
            birth_date=date(2016, 3, 4),
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(
            student_id=student.id,
            class_id=academic_class.id,
            roll_number=1,
        )
        db.session.add(enrollment)
        db.session.flush()
        db.session.add_all([
            StudentAbsenceRecord(
                establishment_id=academic_class.establishment_id,
                enrollment_id=enrollment.id,
                event_date=date(2026, 4, 15),
                event_type="ABSENCE",
                start_time=time(8, 0),
                end_time=time(10, 0),
                justified=False,
                notes="Événement dans la période",
            ),
            StudentAbsenceRecord(
                establishment_id=academic_class.establishment_id,
                enrollment_id=enrollment.id,
                event_date=date(2026, 5, 1),
                event_type="RETARD",
                justified=True,
                notes="Événement hors période",
            ),
        ])
        class_id = academic_class.id
        period_id = period.id
        db.session.commit()
        invalidate_rbac_cache()
        assert is_strictly_scoped_teacher(teacher)

    login_response = _login(
        client, "enseignant_primaire_reseau", "PrimaireReseau2026!"
    )
    assert login_response.status_code == 302
    assert login_response.headers["Location"].endswith("/notes")

    absence_page = client.get(f"/suivi-absences?class_id={class_id}")
    assert absence_page.status_code == 200
    absence_html = absence_page.get_data(as_text=True)
    assert "Absences & Discipline" in absence_html
    assert "Titulaire de la classe" in absence_html
    assert "Mme SAWADOGO Rasmata" in absence_html
    assert "08:00 – 10:00" in absence_html
    assert '<span class="yn-nav-label">Tableau synoptique</span>' in absence_html
    for hidden_menu_markup in (
        '<span class="yn-nav-label">Bulletins et résultats</span>',
        '<span class="yn-nav-label">Tableau de bord</span>',
        '<span class="yn-nav-label">Années & Périodes</span>',
        '<span class="yn-nav-label">Gestion pédagogique</span>',
        '<span class="yn-nav-label">Établissement & Logo</span>',
        'title="Paramètres de l\'établissement"',
    ):
        assert hidden_menu_markup not in absence_html
    assert "Enregistrement élève" not in absence_html
    assert "Inscription & Réinscription" not in absence_html

    grade_page = client.get(f"/notes?class_id={class_id}&period_id={period_id}")
    assert grade_page.status_code == 200
    grade_html = grade_page.get_data(as_text=True)
    assert "Saisie des notes" in grade_html
    assert "Bilan du trimestre" not in grade_html
    assert "Historique des saisies" not in grade_html
    assert "Imprimer le registre vie scolaire" in absence_html
    assert 'name="date_start"' in absence_html
    assert 'name="date_end"' in absence_html
    assert 'name="signatory_title"' in absence_html
    assert 'name="signatory_last_name"' in absence_html
    assert 'name="signatory_first_names"' in absence_html

    register_response = client.get(
        "/suivi-absences/registre/pdf"
        f"?class_id={class_id}&date_start=2026-04-01&date_end=2026-04-30&signatory_title=Directeur&signatory_last_name=OUEDRAOGO&signatory_first_names=Issiaka"
    )
    assert register_response.status_code == 200
    assert register_response.mimetype == "application/pdf"
    register_text = " ".join(
        page.get_text() for page in fitz.open(stream=register_response.data, filetype="pdf")
    )
    assert "REGISTRE DE VIE SCOLAIRE" in register_text
    assert "Directeur" in register_text
    assert "OUEDRAOGO Issiaka" in register_text
    assert re.search(r"Fait à Ouagadougou, le \d{2}/\d{2}/\d{4}", register_text)
    assert "Mme SAWADOGO Rasmata" in register_text
    assert "08:00" in register_text and "10:00" in register_text
    assert "Événement dans la période" in register_text
    assert "Événement hors période" not in register_text

    empty_register_response = client.get(
        "/suivi-absences/registre/pdf"
        f"?class_id={class_id}&date_start=2026-06-01&date_end=2026-06-30&signatory_title=Directeur&signatory_last_name=OUEDRAOGO&signatory_first_names=Issiaka"
    )
    assert empty_register_response.status_code == 200
    assert empty_register_response.mimetype == "application/pdf"

    invalid_period_response = client.get(
        "/suivi-absences/registre/pdf"
        f"?class_id={class_id}&date_start=2026-05-01&date_end=2026-04-01&signatory_title=Directeur&signatory_last_name=OUEDRAOGO&signatory_first_names=Issiaka"
    )
    assert invalid_period_response.status_code == 400

    synoptic_page = client.get(
        f"/resultats/tableau-synoptique?class_id={class_id}&period_id={period_id}"
    )
    assert synoptic_page.status_code == 200
    synoptic_html = synoptic_page.get_data(as_text=True)
    assert "Tableau synoptique des résultats scolaires" in synoptic_html
    assert "Exporter Excel (.xlsx)" not in synoptic_html
    pdf_response = client.get(
        f"/resultats/tableau-synoptique/pdf?class_id={class_id}&period_id={period_id}"
    )
    assert pdf_response.status_code == 200
    assert pdf_response.mimetype == "application/pdf"

    for path in (
        "/",
        "/annees-scolaires",
        "/periodes",
        "/eleves",
        "/inscriptions",
        "/eleves/statuts",
        "/classes",
        "/notes/bilan-trimestriel?class_id={class_id}&period_id={period_id}",
        "/notes/progression-remediation",
        "/notes/observations",
        "/notes/historique",
        "/resultats/releve",
        "/resultats/classement",
        "/resultats/bulletins",
        "/resultats/tableau-synoptique/excel?class_id={class_id}&period_id={period_id}",
        "/etablissement",
    ):
        response = client.get(path.format(class_id=class_id, period_id=period_id))
        assert response.status_code == 403, f"Accès inattendu à {path}: {response.status_code}"


def test_secondary_network_role_cannot_be_combined_with_other_roles(app, configured_school):
    from yelen_notes.security import RBACSecurityError, assign_roles_to_user

    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        actor = db.session.get(User, configured_school["admin_id"])
        restricted_roles = Role.query.filter(
            Role.code.in_(
                [ROLE_ENSEIGNANT_SECONDAIRE_RESEAU, ROLE_ENSEIGNANT_PRIMAIRE_RESEAU]
            )
        ).all()
        regular_role = Role.query.filter_by(code=ROLE_ENSEIGNANT).one()

        for restricted_role in restricted_roles:
            try:
                assign_roles_to_user(
                    target_user=teacher,
                    role_ids=[restricted_role.id, regular_role.id],
                    actor=actor,
                )
            except RBACSecurityError as exc:
                assert "doit être attribué seul" in str(exc)
            else:
                raise AssertionError("Le rôle restreint doit être exclusif.")
