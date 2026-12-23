from yelen_notes.extensions import db
from datetime import date

from yelen_notes.models import (
    AcademicClass,
    EducationalCycle,
    ROLE_ENSEIGNANT,
    Student,
    TeacherClassAssignment,
    Titulaire,
    TitulaireCycle,
    User,
)
from yelen_notes.services.class_titular_service import class_titular_display, class_titular_names
from yelen_notes.services.cycle_registry import ensure_educational_cycle


def _add_titular(user_id, full_name, *, is_class_titular=True):
    cycle = ensure_educational_cycle(1, "Primaire", is_active=True)
    titulaire = Titulaire(
        establishment_id=1,
        full_name=full_name,
        sex="F",
        cycle_names_json='["Primaire"]',
        user_id=user_id,
        is_class_titular=is_class_titular,
        is_active=True,
    )
    db.session.add(titulaire)
    db.session.flush()
    db.session.add(TitulaireCycle(titulaire_id=titulaire.id, cycle_id=cycle.id))
    return titulaire


def test_primary_class_uses_all_active_titular_accounts_assigned_to_class(app, configured_school):
    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        primary_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        primary_class.cycle_name = "Primaire"
        _add_titular(teacher.id, "Mme ZONGO Aïssata")

        second_teacher = User(
            username="titulaire_cm2_2",
            full_name="M. KABORÉ Paul",
            role=ROLE_ENSEIGNANT,
            establishment_id=1,
            is_active=True,
        )
        second_teacher.set_password("TeacherPass2026!")
        db.session.add(second_teacher)
        db.session.flush()
        db.session.add(
            TeacherClassAssignment(
                user_id=second_teacher.id,
                class_id=primary_class.id,
                can_edit_grades=True,
            )
        )
        _add_titular(second_teacher.id, "M. KABORÉ Paul")
        db.session.commit()

        assert class_titular_names(primary_class) == ["M. KABORÉ Paul", "Mme ZONGO Aïssata"]
        assert class_titular_display(primary_class) == "M. KABORÉ Paul / Mme ZONGO Aïssata"


def test_post_primary_class_never_displays_class_titular_even_if_legacy_name_exists(app, configured_school):
    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        secondary_class = AcademicClass(
            establishment_id=1,
            school_year_id=configured_school["year_id"],
            name="6e A",
            cycle_name="Post-primaire et Secondaire",
            level_label="6e",
            director_name="Direction Test",
            director_title="Le Directeur",
            titulaire_name="Nom historique à masquer",
        )
        db.session.add(secondary_class)
        db.session.flush()
        db.session.add(
            TeacherClassAssignment(
                user_id=teacher.id,
                class_id=secondary_class.id,
                can_edit_grades=True,
            )
        )
        _add_titular(teacher.id, "Mme ZONGO Aïssata")
        db.session.commit()

        assert class_titular_names(secondary_class) == []
        assert class_titular_display(secondary_class) == ""


def test_enrollment_class_selector_displays_linked_primary_titular_names(app, client, configured_school):
    from conftest import extract_csrf_token

    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        primary_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        primary_class.cycle_name = "Primaire"
        _add_titular(teacher.id, "Mme ZONGO Aïssata")
        student = Student(
            establishment_id=teacher.establishment_id,
            unique_code="ELV-TIT-001",
            last_name="SAWADOGO",
            first_names="Aminata",
            sex="F",
            birth_date=date(2018, 4, 12),
        )
        db.session.add(student)
        db.session.commit()
        assert class_titular_display(primary_class) == "Mme ZONGO Aïssata"

    login_page = client.get("/connexion", follow_redirects=True)
    client.post(
        "/connexion",
        data={
            "username": "admin",
            "password": "AdminPass2026!",
            "csrf_token": extract_csrf_token(login_page.data),
        },
        follow_redirects=True,
    )
    page = client.get("/inscriptions", query_string={"matricule": "ELV-TIT-001"})
    assert page.status_code == 200
    assert "CM2 A" in page.get_data(as_text=True)
    assert "Mme ZONGO Aïssata" in page.get_data(as_text=True)
