"""Contrôle du rendu et de l'accessibilité de la nouvelle page de connexion."""


def test_login_page_keeps_authentication_contract_and_ovicloud_branding(client, configured_school):
    response = client.get("/connexion")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "yn-login-frame" in html
    assert "Cultiver le vivant" in html
    assert "images/ovicloud-logo.png" in html
    assert 'name="csrf_token"' in html
    assert 'name="next"' in html
    assert 'name="username"' in html
    assert 'name="password"' in html
    assert "data-password-toggle" in html
    assert "aria-pressed=\"false\"" in html


def test_login_page_styles_and_password_visibility_script_are_served(client):
    css = client.get("/static/css/app.css")
    script = client.get("/static/js/app.js")
    assert css.status_code == 200
    assert ".yn-login-frame" in css.get_data(as_text=True)
    assert "@media (max-width: 700px)" in css.get_data(as_text=True)
    assert script.status_code == 200
    assert "setupPasswordVisibility" in script.get_data(as_text=True)
