"""Tests de durcissement transport, sessions, politique de mot de passe et essais de connexion."""

from __future__ import annotations

from dataclasses import replace

from flask import session

from tests.conftest import extract_csrf_token
from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.models import ROLE_CONSULTATION, Role, User
from yelen_notes.paths import build_runtime_paths
from yelen_notes.security import get_client_ip
from yelen_notes.security.password_policy import password_policy_error
from yelen_notes.security.rbac_service import assign_roles_to_user


def _login(client, username: str, password: str) -> None:
    token = extract_csrf_token(client.get("/connexion").data)
    response = client.post(
        "/connexion",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code == 302


def test_security_headers_and_cookie_transport(app, client):
    response = client.get("/initialisation")
    headers = response.headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy-Report-Only"]
    assert "object-src 'none'" in headers["Content-Security-Policy-Report-Only"]
    assert "Strict-Transport-Security" not in headers
    http_cookies = headers.getlist("Set-Cookie")
    session_cookie = next(cookie for cookie in http_cookies if "yelen_notes_session=" in cookie)
    assert "HttpOnly" in session_cookie
    assert "SameSite=Lax" in session_cookie
    assert "Secure" not in session_cookie

    https_response = app.test_client().get(
        "/initialisation", environ_overrides={"wsgi.url_scheme": "https"}
    )
    assert https_response.headers["Strict-Transport-Security"].startswith("max-age=")
    https_cookie = next(
        cookie for cookie in https_response.headers.getlist("Set-Cookie") if "yelen_notes_session=" in cookie
    )
    assert "Secure" in https_cookie
    assert "SameSite=Lax" in https_cookie
    assert "SameSite=None" not in https_cookie


def test_untrusted_forwarded_for_is_ignored(app):
    with app.test_request_context(
        "/connexion",
        headers={"X-Forwarded-For": "203.0.113.99"},
        environ_base={"REMOTE_ADDR": "10.0.0.7"},
    ):
        assert get_client_ip() == "10.0.0.7"


def test_failed_attempt_limit_is_scoped_to_ip_and_account(app, client, configured_school):
    token = extract_csrf_token(client.get("/connexion").data)
    for _ in range(5):
        response = client.post(
            "/connexion",
            data={"username": "admin", "password": "incorrect", "csrf_token": token},
        )
        assert response.status_code == 401

    same_source = client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token},
    )
    assert same_source.status_code == 429

    other_source = app.test_client()
    other_token = extract_csrf_token(
        other_source.get("/connexion", environ_overrides={"REMOTE_ADDR": "127.0.0.2"}).data
    )
    valid_login = other_source.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": other_token},
        environ_overrides={"REMOTE_ADDR": "127.0.0.2"},
    )
    assert valid_login.status_code == 302


def test_configured_trusted_proxy_supplies_ip_and_https_scheme(tmp_path, test_signing_keypair):
    paths = build_runtime_paths(data_dir_override=tmp_path / "proxy-data")
    paths = replace(paths, config_dir=test_signing_keypair)
    proxy_app = create_app(
        runtime_paths=paths,
        server_mode="multiposte",
        config_overrides={"TRUSTED_PROXY_HOPS": 1},
        auto_init_db=True,
    )
    with proxy_app.app_context():
        user = User(username="proxy_admin", full_name="Proxy Test", role="ADMIN", is_active=True)
        user.set_password("ProxyTestPassword2026!")
        db.session.add(user)
        db.session.commit()

    @proxy_app.get("/_test-proxy-security")
    def _test_proxy_security():
        session["probe"] = "ok"
        return get_client_ip()

    response = proxy_app.test_client().get(
        "/_test-proxy-security",
        headers={
            "X-Forwarded-For": "203.0.113.7",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "school.example.test",
        },
        environ_overrides={"REMOTE_ADDR": "10.0.0.2"},
    )
    assert response.data.decode("utf-8") == "203.0.113.7"
    assert "Strict-Transport-Security" in response.headers
    session_cookie = next(
        cookie for cookie in response.headers.getlist("Set-Cookie") if "yelen_notes_session=" in cookie
    )
    assert "Secure" in session_cookie
    assert "SameSite=Lax" in session_cookie


def test_password_policy_requires_long_bounded_passphrases():
    assert password_policy_error("short")
    assert password_policy_error("x" * 129)
    assert password_policy_error("é" * 200)
    assert password_policy_error("123456789012")
    assert password_policy_error("abcabcabcabc")
    assert password_policy_error("Une phrase secrète 2026!") is None


def test_ip_rate_limit_applies_across_unknown_usernames(app, client, configured_school):
    app.config["LOGIN_IP_MAX_FAILURES"] = 3
    token = extract_csrf_token(client.get("/connexion").data)
    for index in range(3):
        response = client.post(
            "/connexion",
            data={
                "username": f"inconnu_{index}",
                "password": "MotDePasseErrone2026!",
                "csrf_token": token,
            },
        )
        assert response.status_code == 401

    limited = client.post(
        "/connexion",
        data={
            "username": "autre_inconnu",
            "password": "MotDePasseErrone2026!",
            "csrf_token": token,
        },
    )
    assert limited.status_code == 429
    assert "Trop de tentatives" in limited.data.decode("utf-8")


def test_password_reset_invalidates_other_authenticated_sessions(app, client, configured_school):
    other_session = app.test_client()
    _login(client, "admin", "AdminPass2026!")
    _login(other_session, "admin", "AdminPass2026!")

    token = extract_csrf_token(client.get("/mon-mot-de-passe").data)
    changed = client.post(
        "/mon-mot-de-passe",
        data={
            "csrf_token": token,
            "current_password": "AdminPass2026!",
            "new_password": "NouveauMotDePasse2026!",
            "confirm_password": "NouveauMotDePasse2026!",
        },
        follow_redirects=False,
    )
    assert changed.status_code == 302

    response = other_session.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert "/connexion" in response.headers["Location"]

    # La session qui a procédé au changement est resynchronisée, les autres sont révoquées.
    own_response = client.get("/", follow_redirects=False)
    assert own_response.status_code == 200


def test_role_change_invalidates_authenticated_session(app, configured_school):
    user_session = app.test_client()
    _login(user_session, "titulaire_cm2", "Titulaire2026!")

    with app.app_context():
        target = User.query.filter_by(username="titulaire_cm2").one()
        actor = User.query.filter_by(username="admin").one()
        consultation_role = Role.query.filter_by(code=ROLE_CONSULTATION).one()
        original_version = target.auth_version
        assign_roles_to_user(
            target_user=target,
            role_ids=[consultation_role.id],
            actor=actor,
        )
        db.session.commit()
        assert target.auth_version == original_version + 1

    stale_response = user_session.get("/", follow_redirects=False)
    assert stale_response.status_code == 302
    assert "/connexion" in stale_response.headers["Location"]
    _login(user_session, "titulaire_cm2", "Titulaire2026!")


def test_class_scope_change_invalidates_authenticated_session(app, configured_school):
    user_session = app.test_client()
    admin_session = app.test_client()
    _login(user_session, "titulaire_cm2", "Titulaire2026!")
    _login(admin_session, "admin", "AdminPass2026!")

    with app.app_context():
        target = User.query.filter_by(username="titulaire_cm2").one()
        teacher_role = Role.query.filter_by(code="ENSEIGNANT").one()
        target_id = target.id
        original_version = target.auth_version

    inspect_response = admin_session.get(
        f"/administration/roles-et-permissions/utilisateur/{target_id}"
    )
    assert inspect_response.status_code == 200
    changed = admin_session.post(
        f"/administration/roles-et-permissions/utilisateur/{target_id}/roles",
        data={
            "csrf_token": extract_csrf_token(inspect_response.data),
            "role_ids[]": [str(teacher_role.id)],
            "update_scopes": "1",
            "class_ids[]": [str(configured_school["ce1_id"])],
        },
        follow_redirects=False,
    )
    assert changed.status_code == 302

    with app.app_context():
        target = db.session.get(User, target_id)
        assert target.auth_version == original_version + 1

    stale_response = user_session.get("/", follow_redirects=False)
    assert stale_response.status_code == 302
    assert "/connexion" in stale_response.headers["Location"]
    _login(user_session, "titulaire_cm2", "Titulaire2026!")

    with app.app_context():
        target = db.session.get(User, target_id)
        version_after_rbac_scope = target.auth_version
    users_page = admin_session.get("/administration/utilisateurs")
    assert users_page.status_code == 200
    updated = admin_session.post(
        f"/administration/utilisateurs/{target_id}/modifier",
        data={
            "csrf_token": extract_csrf_token(users_page.data),
            "full_name": "Titulaire CM2",
            "is_active": "1",
            "role_ids[]": [str(teacher_role.id)],
            "class_ids[]": [str(configured_school["cm2_id"])],
        },
        follow_redirects=False,
    )
    assert updated.status_code == 302
    with app.app_context():
        target = db.session.get(User, target_id)
        assert target.auth_version == version_after_rbac_scope + 1

    stale_response = user_session.get("/", follow_redirects=False)
    assert stale_response.status_code == 302
    assert "/connexion" in stale_response.headers["Location"]
    _login(user_session, "titulaire_cm2", "Titulaire2026!")
    with app.app_context():
        target = db.session.get(User, target_id)
        version_before_toggle = target.auth_version

    for active_value in ("0", "1"):
        users_page = admin_session.get("/administration/utilisateurs")
        status_change = admin_session.post(
            f"/administration/utilisateurs/{target_id}/modifier",
            data={
                "csrf_token": extract_csrf_token(users_page.data),
                "full_name": "Titulaire CM2",
                "is_active": active_value,
                "role_ids[]": [str(teacher_role.id)],
                "class_ids[]": [str(configured_school["cm2_id"])],
            },
            follow_redirects=False,
        )
        assert status_change.status_code == 302
    with app.app_context():
        target = db.session.get(User, target_id)
        assert target.auth_version == version_before_toggle + 2
    stale_after_toggle = user_session.get("/", follow_redirects=False)
    assert stale_after_toggle.status_code == 302
    assert "/connexion" in stale_after_toggle.headers["Location"]
