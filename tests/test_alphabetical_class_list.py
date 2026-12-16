from datetime import date
import re

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, User
from yelen_notes.services.student_service import create_and_enroll_student


def _login_admin(client):
    page = client.get("/connexion")
    match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    data = {"username": "admin", "password": "AdminPass2026!"}
    if match:
        data["csrf_token"] = match.group(1).decode()
    assert client.post("/connexion", data=data).status_code == 302


def test_alphabetical_list_and_gender_age_statistics(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        create_and_enroll_student(
            academic_class=academic_class, last_name="ZONGO", first_names="Awa", sex="F",
            birth_date=date(2015, 5, 10),
        )
        create_and_enroll_student(
            academic_class=academic_class, last_name="BADO", first_names="Issa", sex="M",
            birth_date=date(2014, 8, 1),
        )
        create_and_enroll_student(
            academic_class=academic_class, last_name="KABORE", first_names="Fanta", sex="F",
            birth_date=date(2015, 3, 3), is_active=False,
        )
        admin = db.session.get(User, configured_school["admin_id"])
        admin.set_password("AdminPass2026!")
        admin.is_active = True
        db.session.commit()
        class_id = academic_class.id

    _login_admin(client)
    response = client.get(f"/eleves/liste-alphabetique?class_id={class_id}")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Liste alphabétique des élèves" in html
    assert "ENSEIGNANT TITULAIRE" in html
    assert "Liste alphabétique par classe" in html
    assert ".alphabetical-page .roster-paper{background:#fff!important;color:#173047!important}" in html
    assert ".alphabetical-page .roster-table tbody td{font-size:11px!important}" in html
    assert ".alphabetical-page .age-section .table-responsive{overflow:visible!important" in html
    assert "Effectif total" in html
    assert '<col style="width:40%"><col style="width:20%"><col style="width:20%"><col style="width:20%">' in html
    visible_text = re.sub(r"<[^>]+>", " ", html)
    assert visible_text.index("BADO") < visible_text.index("ZONGO")
    assert "KABORE Fanta" not in html
    assert "Répartition par genre" in html
    assert "Répartition par âge et par genre" in html
    assert '<td class="birth-date-cell">01/08/2014</td>' in html
    assert '<td class="birth-date-cell">10/05/2015</td>' in html
    assert ".roster-table-wrap{border:1px solid var(--line);border-radius:9px;overflow-x:auto;overflow-y:hidden}" in html
    assert ".birth-date-cell{min-width:145px;text-align:center;white-space:nowrap;color:#415b6f!important;font-variant-numeric:tabular-nums}" in html
    assert "<td class=\"text-end\">1</td>" in html
    assert "Filles" in html and "Garçons" in html


def test_alphabetical_list_hides_titular_for_post_primary_secondary(app, client, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        academic_class.cycle_name = "Post-primaire et Secondaire"
        admin = db.session.get(User, configured_school["admin_id"])
        admin.set_password("AdminPass2026!")
        admin.is_active = True
        db.session.commit()
        class_id = academic_class.id

    _login_admin(client)
    response = client.get(f"/eleves/liste-alphabetique?class_id={class_id}")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "ENSEIGNANT TITULAIRE" not in html
    assert "Mme SAWADOGO Rasmata" not in html
    assert 'class="class-meta class-meta-without-titular"' in html
    assert "DATE DE RÉFÉRENCE DES ÂGES" in html


def test_alphabetical_list_refuses_an_unassigned_teacher_class(app, client, configured_school):
    with app.app_context():
        teacher = db.session.get(User, configured_school["titulaire_id"])
        teacher.set_password("TeacherPass2026!")
        teacher.is_active = True
        db.session.commit()
    page = client.get("/connexion")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    data = {"username": "titulaire_cm2", "password": "TeacherPass2026!"}
    if token:
        data["csrf_token"] = token.group(1).decode()
    assert client.post("/connexion", data=data).status_code == 302

    response = client.get(f"/eleves/liste-alphabetique?class_id={configured_school['ce1_id']}")

    assert response.status_code == 403
