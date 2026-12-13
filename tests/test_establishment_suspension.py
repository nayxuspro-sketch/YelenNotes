"""Tests de suspension temporaire des établissements et de son audit."""

from datetime import date, timedelta

from flask import session

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import AuditLog, Establishment, User, UserEstablishmentScope, utcnow_naive
from yelen_notes.security import (
    get_current_establishment_id,
    get_user_accessible_establishment_ids,
    is_establishment_suspended,
    user_can_access_establishment,
)


def _login(client, username: str, password: str):
    page = client.get("/connexion")
    return client.post(
        "/connexion",
        data={
            "csrf_token": extract_csrf_token(page.data),
            "username": username,
            "password": password,
        },
        follow_redirects=False,
    )


def test_super_admin_can_suspend_and_lift_establishment_access(app, configured_school):
    app.config["TESTING"] = True
    with app.app_context():
        root = User(
            username="root_suspension",
            full_name="Super Administrateur",
            role="SUPER_ADMIN",
            establishment_id=1,
            is_active=True,
        )
        root.set_password("RootPass2026!")
        tenant = User(
            username="tenant_suspension",
            full_name="Utilisateur établissement",
            role="ENSEIGNANT",
            establishment_id=1,
            is_active=True,
        )
        tenant.set_password("TenantPass2026!")
        db.session.add_all([root, tenant])
        db.session.commit()

    super_client = app.test_client()
    assert _login(super_client, "root_suspension", "RootPass2026!").status_code == 302
    admin_page = super_client.get("/administration/roles-et-permissions?tab=establishments")
    assert admin_page.status_code == 200
    csrf = extract_csrf_token(admin_page.data)
    until = (date.today() + timedelta(days=2)).isoformat()
    tenant_active_client = app.test_client()
    assert _login(tenant_active_client, "tenant_suspension", "TenantPass2026!").status_code == 302

    suspended = super_client.post(
        "/administration/etablissements/1/suspendre",
        data={"csrf_token": csrf, "until_date": until, "reason": "Incident de sécurité"},
        follow_redirects=False,
    )
    assert suspended.status_code == 302

    with app.app_context():
        establishment = db.session.get(Establishment, 1)
        assert establishment.is_temporarily_suspended()
        assert is_establishment_suspended(1)
        tenant = User.query.filter_by(username="tenant_suspension").one()
        assert not user_can_access_establishment(tenant, 1)
        assert AuditLog.query.filter_by(action="ESTABLISHMENT_SUSPEND").count() == 1

    # La prise en compte se fait dès la requête suivante pour les sessions déjà ouvertes.
    existing_session_response = tenant_active_client.get("/", follow_redirects=False)
    assert existing_session_response.status_code == 302
    assert "/connexion" in existing_session_response.headers["Location"]
    tenant_client = app.test_client()
    assert _login(tenant_client, "tenant_suspension", "TenantPass2026!").status_code == 403
    assert super_client.get("/").status_code != 403

    page = super_client.get("/administration/roles-et-permissions?tab=establishments")
    csrf = extract_csrf_token(page.data)
    lifted = super_client.post(
        "/administration/etablissements/1/lever-suspension",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert lifted.status_code == 302
    with app.app_context():
        establishment = db.session.get(Establishment, 1)
        assert establishment.suspended_until is None
        assert establishment.suspension_reason is None
        assert not is_establishment_suspended(1)
        assert AuditLog.query.filter_by(action="ESTABLISHMENT_SUSPENSION_LIFT").count() == 1


def test_user_with_multiple_scopes_keeps_access_only_to_unsuspended_establishments(app, configured_school):
    with app.app_context():
        secondary = Establishment(code="OTHER", name="Autre établissement", is_active=True)
        db.session.add(secondary)
        db.session.flush()
        user = User(
            username="multi_scope_suspension",
            full_name="Gestionnaire multi-établissements",
            role="ADMIN_ETAB",
            establishment_id=1,
            is_active=True,
        )
        user.set_password("MultiPass2026!")
        db.session.add(user)
        db.session.flush()
        db.session.add(UserEstablishmentScope(user_id=user.id, establishment_id=secondary.id))
        primary = db.session.get(Establishment, 1)
        primary.suspended_until = utcnow_naive() + timedelta(days=1)
        primary.suspension_reason = "Suspension de test"
        db.session.commit()

        assert get_user_accessible_establishment_ids(user) == {secondary.id}
        assert not user_can_access_establishment(user, primary.id)
        assert user_can_access_establishment(user, secondary.id)
        with app.test_request_context("/"):
            session["selected_establishment_id"] = primary.id
            assert get_current_establishment_id(user) == secondary.id


def test_expired_establishment_suspension_is_automatically_inactive(app, configured_school):
    with app.app_context():
        establishment = db.session.get(Establishment, 1)
        establishment.suspended_until = utcnow_naive() - timedelta(seconds=1)
        establishment.suspension_reason = "Suspension échue"
        db.session.commit()

        assert not establishment.is_temporarily_suspended()
        assert not is_establishment_suspended(1)
