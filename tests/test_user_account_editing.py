from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    AcademicClass,
    Role,
    Subject,
    TeacherClassAssignment,
    User,
)


def _login_admin(client):
    page = client.get("/connexion", follow_redirects=True)
    return client.post(
        "/connexion",
        data={
            "username": "admin",
            "password": "AdminPass2026!",
            "csrf_token": extract_csrf_token(page.data),
        },
        follow_redirects=True,
    )


def test_registered_user_account_can_be_edited(client, app, configured_school):
    assert _login_admin(client).status_code == 200
    with app.app_context():
        role_id = Role.query.filter_by(code=ROLE_ENSEIGNANT).one().id
        user = User(
            username="ancien_compte",
            full_name="Nom initial",
            role=ROLE_ENSEIGNANT,
            establishment_id=1,
            is_active=True,
        )
        user.set_password("AncienCompte2026!")
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        subject = Subject(
            class_id=academic_class.id,
            name="Matière à retirer",
            cycle_name=academic_class.cycle_name,
            coefficient=Decimal("1"),
            min_score=Decimal("0"),
            max_score=Decimal("20"),
            reference_scale=Decimal("20"),
            teacher=user,
        )
        db.session.add_all([user, subject])
        db.session.flush()
        db.session.add(TeacherClassAssignment(user_id=user.id, class_id=academic_class.id))
        db.session.commit()
        user_id = user.id
        role_id = Role.query.filter_by(code=ROLE_ENSEIGNANT).one().id

    management_page = client.get("/administration/utilisateurs")
    html = management_page.get_data(as_text=True)
    assert "Modifier" in html
    assert 'name="username"' in html
    with app.app_context():
        subject_id = Subject.query.filter_by(name="Matière à retirer").one().id
    assert f'id="u{user_id}_subj{subject_id}" checked' in html

    updated = client.post(
        f"/administration/utilisateurs/{user_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(management_page.data),
            "username": "nouveau_compte",
            "full_name": "Nom mis à jour",
            "role_ids[]": str(role_id),
            "is_active": "1",
            "student_ids_present": "1",
            "subject_ids_present": "1",
            "class_ids[]": str(configured_school["cm2_id"]),
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200
    assert "mis à jour" in updated.get_data(as_text=True)

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.username == "nouveau_compte"
        assert user.full_name == "Nom mis à jour"
        assert db.session.get(Subject, subject_id).teacher_id is None


def test_editing_network_teacher_account_can_replace_restricted_role_with_regular_teacher(
    client, app, configured_school
):
    assert _login_admin(client).status_code == 200
    with app.app_context():
        user = User(
            username="enseignante_reseau",
            full_name="Enseignante Réseau",
            role=ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
            establishment_id=1,
            is_active=True,
        )
        user.set_password("Enseignante2026!")
        db.session.add(user)
        db.session.commit()
        user_id = user.id
        teacher_role_id = Role.query.filter_by(code=ROLE_ENSEIGNANT).one().id

    management_page = client.get("/administration/utilisateurs")
    html = management_page.get_data(as_text=True)
    assert "const syncSubjectPickers = changedRole =>" in html
    assert "if (restrictedNetworkRoleCodes.includes(input.dataset.editRoleCode)) input.checked = false;" in html

    updated = client.post(
        f"/administration/utilisateurs/{user_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(management_page.data),
            "username": "enseignante_reseau",
            "full_name": "Enseignante Réseau",
            "role_ids[]": str(teacher_role_id),
            "is_active": "1",
            "student_ids_present": "1",
            "subject_ids_present": "1",
        },
        follow_redirects=True,
    )
    assert updated.status_code == 200
    assert "mis à jour" in updated.get_data(as_text=True)

    with app.app_context():
        db.session.expire_all()
        user = db.session.get(User, user_id)
        assert user.role == ROLE_ENSEIGNANT
        assert [user_role.role.code for user_role in user.user_roles] == [ROLE_ENSEIGNANT]
