"""Tests de consentement explicite et de file SMS familiale hors ligne."""

from datetime import date

import pytest

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ClassEnrollment,
    FamilySmsGatewayConfig,
    FamilySmsOutbox,
    FamilySmsPreference,
    ParentStudentLink,
    ROLE_ADMIN,
    ROLE_PARENT,
    Student,
    User,
)
from yelen_notes.security import ensure_user_role_synced
from yelen_notes.services.smsgate_local_service import (
    SmsGateOutcomeUnknown,
    SmsGateSendResult,
    encrypt_smsgate_password,
)
from yelen_notes.services.family_sms_service import (
    FamilySmsError,
    SMS_ABSENCE,
    SMS_RESULTS,
    build_family_sms,
    enqueue_for_student,
    normalize_phone_number,
)


def _parent_and_child(configured_school):
    parent = User(
        username="sms_parent",
        full_name="Parent SMS",
        role=ROLE_PARENT,
        establishment_id=1,
        is_active=True,
    )
    parent.set_password("SmsParentPass2026!")
    student = Student(
        unique_code="SMS-001",
        last_name="TEST",
        first_names="Awa Mariam",
        sex="F",
        birth_date=date(2016, 3, 4),
    )
    db.session.add_all([parent, student])
    db.session.flush()
    enrollment = ClassEnrollment(
        student_id=student.id,
        class_id=configured_school["cm2_id"],
        roll_number=91,
    )
    db.session.add(enrollment)
    db.session.flush()
    link = ParentStudentLink(user_id=parent.id, student_id=student.id)
    db.session.add(link)
    db.session.flush()
    return parent, student, link


def _login(client, username, password):
    login_page = client.get("/connexion")
    csrf = extract_csrf_token(login_page.data)
    response = client.post(
        "/connexion",
        data={"csrf_token": csrf, "username": username, "password": password},
        follow_redirects=True,
    )
    assert response.status_code == 200
    return client


def test_family_sms_messages_are_short_and_avoid_sensitive_results():
    absence = build_family_sms(SMS_ABSENCE, "Awa Mariam", event_date=date(2026, 11, 25))
    result = build_family_sms(SMS_RESULTS, "Awa Mariam")

    assert absence == "Absence de Awa le 25/11."
    assert result == "Ecole : bulletin de Awa disponible au secretariat."
    assert len(absence) <= 160 and len(result) <= 160
    assert "note" not in result.lower()
    assert "moyenne" not in result.lower()
    with pytest.raises(FamilySmsError, match="date est obligatoire"):
        build_family_sms(SMS_ABSENCE, "Awa")


def test_phone_numbers_must_be_explicit_international_numbers():
    assert normalize_phone_number(" +226 70 12 34 56 ") == "+22670123456"
    with pytest.raises(FamilySmsError, match="format international"):
        normalize_phone_number("70123456")


def test_offline_outbox_requires_explicit_consent_and_deduplicates(app, configured_school):
    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        preference = FamilySmsPreference(
            parent_student_link_id=link.id,
            phone_number="+22670123456",
            allow_absences=True,
            allow_results=False,
            consent_source="SCHOOL_RECORDED",
        )
        db.session.add(preference)
        db.session.flush()

        created = enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:42",
            event_date=date(2026, 11, 25),
        )
        duplicate = enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:42",
            event_date=date(2026, 11, 25),
        )
        result_not_consented = enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_RESULTS,
            source_key="bulletin:2026:T1:1",
        )
        db.session.flush()

        rows = FamilySmsOutbox.query.all()
        assert (created, duplicate, result_not_consented) == (1, 0, 0)
        assert len(rows) == 1
        assert rows[0].status == "PENDING_REVIEW"
        assert rows[0].destination_phone == "+22670123456"
        assert rows[0].message_text == "Absence de Awa le 25/11."
        assert rows[0].parent_student_link_id == link.id


def test_no_consent_no_queue_and_opt_out_cancels_pending(app, configured_school):
    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        assert enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:50",
            event_date=date(2026, 11, 25),
        ) == 0

        preference = FamilySmsPreference(
            parent_student_link_id=link.id,
            phone_number="+22670123456",
            allow_absences=True,
        )
        db.session.add(preference)
        db.session.flush()
        assert enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:51",
            event_date=date(2026, 11, 25),
        ) == 1

        from yelen_notes.services.family_sms_service import cancel_pending_for_link

        assert cancel_pending_for_link(link.id, category=SMS_ABSENCE) == 1
        cancelled = FamilySmsOutbox.query.one()
        assert cancelled.status == "CANCELLED"
        assert cancelled.destination_phone == ""
        assert cancelled.message_text == ""


def test_parent_can_choose_and_revoke_sms_preferences(app, configured_school):
    with app.app_context():
        parent, student, link = _parent_and_child(configured_school)
        ensure_user_role_synced(parent)
        db.session.commit()
        student_id = student.id
        link_id = link.id

    client = _login(app.test_client(), "sms_parent", "SmsParentPass2026!")
    portal = client.get("/espace-parent")
    assert portal.status_code == 200
    csrf = extract_csrf_token(portal.data)
    saved = client.post(
        f"/espace-parent/communication/{student_id}",
        data={
            "csrf_token": csrf,
            "phone_number": "+22670123456",
            "allow_absences": "1",
        },
        follow_redirects=True,
    )
    assert saved.status_code == 200
    with app.app_context():
        preference = FamilySmsPreference.query.filter_by(parent_student_link_id=link_id).one()
        assert preference.phone_number == "+22670123456"
        assert preference.allow_absences is True
        assert preference.allow_results is False
        assert preference.consent_source == "PARENT_PORTAL"


def test_bulletin_generation_prepares_generic_result_notice(app, configured_school):
    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        db.session.add(
            FamilySmsPreference(
                parent_student_link_id=link.id,
                phone_number="+22670123456",
                allow_absences=False,
                allow_results=True,
            )
        )
        admin = User.query.filter_by(username="admin").one()
        ensure_user_role_synced(admin)
        db.session.commit()
        student_id = student.id

    client = _login(app.test_client(), "admin", "AdminPass2026!")
    page = client.get("/resultats/bulletins?class_id={}&period_id={}".format(
        configured_school["cm2_id"], configured_school["t1_id"]
    ))
    csrf = extract_csrf_token(page.data)
    response = client.post(
        "/resultats/bulletins/pdf",
        data={
            "csrf_token": csrf,
            "class_id": str(configured_school["cm2_id"]),
            "period_id": str(configured_school["t1_id"]),
            "scope": "PERIODE",
        },
    )
    assert response.status_code == 200
    with app.app_context():
        queued = FamilySmsOutbox.query.one()
        assert queued.student_id == student_id
        assert queued.category == SMS_RESULTS
        assert "bulletin de Awa disponible" in queued.message_text
        assert "note" not in queued.message_text.lower()
        assert queued.status == "PENDING_REVIEW"


def test_absence_record_prepares_sms_only_for_consented_families(app, configured_school):
    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        db.session.add(
            FamilySmsPreference(
                parent_student_link_id=link.id,
                phone_number="+22670123456",
                allow_absences=True,
                allow_results=False,
            )
        )
        db.session.commit()
        student_id = student.id
        enrollment_id = ClassEnrollment.query.filter_by(student_id=student_id).one().id

        admin = User.query.filter_by(username="admin").one()
        ensure_user_role_synced(admin)
        db.session.commit()

    client = _login(app.test_client(), "admin", "AdminPass2026!")
    page = client.get(f"/suivi-absences?class_id={configured_school['cm2_id']}")
    csrf = extract_csrf_token(page.data)
    response = client.post(
        "/suivi-absences",
        data={
            "csrf_token": csrf,
            "class_id": str(configured_school["cm2_id"]),
            "action": "create",
            "enrollment_id": str(enrollment_id),
            "event_date": "2026-11-25",
            "event_type": "ABSENCE",
            "justified": "0",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    center = client.get("/communication-familles")
    assert center.status_code == 200
    center_text = center.get_data(as_text=True)
    assert "SMSGate Local Server" in center_text
    assert "Absence de Awa le 25/11." in center_text
    with app.app_context():
        queued = FamilySmsOutbox.query.one()
        assert queued.student_id == student_id
        assert queued.category == SMS_ABSENCE
        assert queued.message_text == "Absence de Awa le 25/11."
        assert queued.status == "PENDING_REVIEW"
        assert "note" not in queued.message_text.lower()


def test_smsgate_config_and_confirmed_send_are_local_and_single_use(app, configured_school, monkeypatch):
    from yelen_notes.blueprints import operations as operations_module

    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        db.session.add(
            FamilySmsPreference(
                parent_student_link_id=link.id,
                phone_number="+22670123456",
                allow_absences=True,
                allow_results=False,
            )
        )
        db.session.flush()
        enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:99",
            event_date=date(2026, 11, 25),
        )
        admin = User.query.filter_by(username="admin").one()
        ensure_user_role_synced(admin)
        db.session.commit()
        outbox_id = FamilySmsOutbox.query.one().id

    client = _login(app.test_client(), "admin", "AdminPass2026!")
    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    saved = client.post(
        "/communication-familles",
        data={
            "csrf_token": csrf,
            "action": "save_gateway",
            "base_url": "http://192.168.42.129:8080",
            "gateway_username": "school-local",
            "gateway_password": "super-secret-gateway-password",
        },
        follow_redirects=True,
    )
    assert saved.status_code == 200
    with app.app_context():
        gateway = FamilySmsGatewayConfig.query.one()
        assert gateway.base_url == "http://192.168.42.129:8080"
        assert "super-secret-gateway-password" not in gateway.password_ciphertext

    tested = {"value": False}

    def health(endpoint):
        tested["value"] = endpoint.username == "school-local" and endpoint.password == "super-secret-gateway-password"

    monkeypatch.setattr(operations_module, "check_smsgate_health", health)
    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    test_response = client.post(
        "/communication-familles",
        data={"csrf_token": csrf, "action": "test_gateway"},
        follow_redirects=True,
    )
    assert test_response.status_code == 200
    assert tested["value"] is True

    sent = {"count": 0}

    def fake_send(endpoint, *, phone_number, message):
        sent["count"] += 1
        assert endpoint.base_url == "http://192.168.42.129:8080"
        assert phone_number == "+22670123456"
        assert message == "Absence de Awa le 25/11."
        return SmsGateSendResult(http_status=200, message_id="smsgate-001")

    monkeypatch.setattr(operations_module, "send_smsgate_sms", fake_send)
    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    send_response = client.post(
        "/communication-familles",
        data={"csrf_token": csrf, "action": "send_message", "outbox_id": str(outbox_id)},
        follow_redirects=True,
    )
    assert send_response.status_code == 200
    assert "accepté le SMS" in send_response.get_data(as_text=True)
    with app.app_context():
        queued = db.session.get(FamilySmsOutbox, outbox_id)
        assert queued.status == "SUBMITTED"
        assert queued.gateway_message_id == "smsgate-001"
        assert queued.destination_phone == ""
        assert queued.message_text == ""

    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    client.post(
        "/communication-familles",
        data={"csrf_token": csrf, "action": "send_message", "outbox_id": str(outbox_id)},
        follow_redirects=True,
    )
    assert sent["count"] == 1


def test_ambiguous_smsgate_result_cannot_be_retried_automatically(app, configured_school, monkeypatch):
    from yelen_notes.blueprints import operations as operations_module

    with app.app_context():
        _parent, student, link = _parent_and_child(configured_school)
        db.session.add(
            FamilySmsPreference(
                parent_student_link_id=link.id,
                phone_number="+22670123456",
                allow_absences=True,
            )
        )
        admin = User.query.filter_by(username="admin").one()
        ensure_user_role_synced(admin)
        db.session.flush()
        enqueue_for_student(
            student_id=student.id,
            establishment_id=1,
            category=SMS_ABSENCE,
            source_key="absence:100",
            event_date=date(2026, 11, 25),
        )
        db.session.add(
            FamilySmsGatewayConfig(
                establishment_id=1,
                base_url="http://192.168.42.129:8080",
                username="school-local",
                password_ciphertext=encrypt_smsgate_password("pw", app.config["SECRET_KEY"]),
            )
        )
        db.session.commit()
        outbox_id = FamilySmsOutbox.query.one().id

    client = _login(app.test_client(), "admin", "AdminPass2026!")
    calls = {"count": 0}

    def ambiguous(*_args, **_kwargs):
        calls["count"] += 1
        raise SmsGateOutcomeUnknown("Connexion interrompue : SMSGate a peut-être reçu le SMS.")

    monkeypatch.setattr(operations_module, "send_smsgate_sms", ambiguous)
    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    first = client.post(
        "/communication-familles",
        data={"csrf_token": csrf, "action": "send_message", "outbox_id": str(outbox_id)},
        follow_redirects=True,
    )
    assert first.status_code == 200
    with app.app_context():
        assert db.session.get(FamilySmsOutbox, outbox_id).status == "UNKNOWN"

    page = client.get("/communication-familles")
    csrf = extract_csrf_token(page.data)
    client.post(
        "/communication-familles",
        data={"csrf_token": csrf, "action": "send_message", "outbox_id": str(outbox_id)},
        follow_redirects=True,
    )
    assert calls["count"] == 1
