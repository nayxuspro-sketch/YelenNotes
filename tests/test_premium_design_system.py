"""Tests automatisés du Design System Premium Enterprise SaaS (§1–§16).

Vérifie :
- Police locale Inter (.woff2) servie 100 % hors ligne & zéro URL externe dans CSS/JS/HTML
- Absence stricte d'emojis dans l'ensemble des gabarits HTML (§3)
- Tokens CSS centralisés (Mode Clair & Mode Sombre `[data-theme="dark"]`) + persistance JS
- Architecture à 3 zones (Sidebar réductible, Topbar + Breadcrumbs, Espace de travail)
- Adaptation stricte du Tableau de bord et de la navigation aux permissions RBAC
- Identité administrative distincte sur papier blanc des documents scolaires A4 (§9)
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN_ETAB,
    ROLE_COMPTABLE,
    ROLE_SUPER_ADMIN,
    AcademicClass,
    Role,
    User,
    UserRole,
)
from yelen_notes.security import ensure_rbac_initialized, ensure_user_role_synced, invalidate_rbac_cache
from yelen_notes.services.student_service import create_and_enroll_student

REPO_ROOT = Path(__file__).resolve().parent.parent

EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002702-\U000027B0"
    "]+",
    flags=re.UNICODE,
)


def _login(client, username: str, password: str):
    login_page = client.get("/connexion")
    tok = extract_csrf_token(login_page.data)
    return client.post(
        "/connexion",
        data={"csrf_token": tok, "username": username, "password": password},
        follow_redirects=True,
    )


def test_design_system_offline_inter_fonts_zero_emojis_and_theme_tokens(client):
    """§3, §12, §13, §14 : Police Inter locale, zéro emoji, zéro CDN, tokens Light & Dark."""
    fonts_dir = REPO_ROOT / "resources" / "static" / "fonts"
    for weight in ("400", "500", "600", "700"):
        for subset in ("latin", "latin-ext"):
            fname = f"inter-{subset}-{weight}-normal.woff2"
            assert (fonts_dir / fname).is_file(), f"Police locale manquante : {fname}"
            resp = client.get(f"/static/fonts/{fname}")
            assert resp.status_code == 200
            assert len(resp.data) > 5000

    # Aucun lien distant dans CSS et JS
    css_text = (REPO_ROOT / "resources" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    js_text = (REPO_ROOT / "resources" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    for forbidden in ("https://", "http://", "googleapis", "gstatic", "jsdelivr", "unpkg"):
        assert forbidden not in css_text
        assert forbidden not in js_text

    # Tokens centralisés Mode Clair & Mode Sombre + impression A4
    assert '[data-theme="light"]' in css_text
    assert '[data-theme="dark"]' in css_text
    assert "--yn-sidebar-bg" in css_text
    assert "--yn-primary" in css_text
    assert "@media print" in css_text
    assert "yn_theme_preference" in js_text
    assert "yn_sidebar_collapsed" in js_text
    assert ".yn-brand-badge img" in css_text
    assert 'images/ovicloud-mark.png' in (REPO_ROOT / "resources" / "templates" / "base.html").read_text(encoding="utf-8")
    assert "aria-expanded" in js_text
    assert "closeMobileSidebar" in js_text

    # Zéro emoji dans l'ensemble des templates HTML (§3)
    templates_dir = REPO_ROOT / "resources" / "templates"
    html_files = list(templates_dir.rglob("*.html"))
    assert len(html_files) >= 30
    for tpl in html_files:
        content = tpl.read_text(encoding="utf-8")
        match = EMOJI_PATTERN.search(content)
        assert match is None, f"Emoji interdit trouvé dans {tpl}: {match.group(0)!r}"


def test_three_zone_shell_dashboard_rbac_and_school_documents_identity(app, configured_school, network_license):
    """§4, §5, §6, §9, §14 : App Shell 3 zones, KPI/menus filtrés par RBAC et feuilles A4 blanches."""
    with app.app_context():
        ensure_rbac_initialized()
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        create_and_enroll_student(
            academic_class=cm2,
            last_name="OUÉDRAOGO",
            first_names="Salif",
            sex="M",
            birth_date=date(2015, 4, 12),
        )
        create_and_enroll_student(
            academic_class=cm2,
            last_name="SAWADOGO",
            first_names="Nafissatou",
            sex="F",
            birth_date=date(2015, 9, 3),
        )
        role_comp = Role.query.filter_by(code=ROLE_COMPTABLE).first()
        role_admin_etab = Role.query.filter_by(code=ROLE_ADMIN_ETAB).first()
        comptable = User(
            username="comptable_design",
            full_name="Comptable Design",
            role=ROLE_COMPTABLE,
            establishment_id=1,
            is_active=True,
        )
        comptable.set_password("Comptable2026!")
        db.session.add(comptable)
        admin_etab = User(
            username="admin_etab_dashboard",
            full_name="Administrateur établissement",
            role=ROLE_ADMIN_ETAB,
            establishment_id=1,
            is_active=True,
        )
        admin_etab.set_password("AdminEtabDashboard2026!")
        db.session.add(admin_etab)
        super_admin = User(
            username="superadmin_dashboard",
            full_name="Super Admin Dashboard",
            role=ROLE_SUPER_ADMIN,
            is_active=True,
        )
        super_admin.set_password("SuperAdminDashboard2026!")
        db.session.add(super_admin)
        db.session.flush()
        db.session.add(UserRole(user_id=comptable.id, role_id=role_comp.id))
        db.session.add(UserRole(user_id=admin_etab.id, role_id=role_admin_etab.id))
        ensure_user_role_synced(admin_etab)
        ensure_user_role_synced(super_admin)
        db.session.commit()
        invalidate_rbac_cache()
        cm2_id = configured_school["cm2_id"]
        t1_id = configured_school["t1_id"]

    # 1. Administrateur : App Shell 3 zones + KPI complets (y compris Situation financière) + Graphiques SVG
    admin_client = app.test_client()
    r_adm = _login(admin_client, "admin", "AdminPass2026!")
    assert r_adm.status_code == 200
    adm_html = r_adm.data.decode("utf-8")
    assert "yn-app-shell" in adm_html
    assert "yn-sidebar" in adm_html
    assert "yn-topbar" in adm_html
    assert "yn-breadcrumbs" in adm_html
    assert "data-yn-theme-toggle" in adm_html
    assert "yn-sidebar-collapse-btn" in adm_html
    assert "yn-nav-group is-open" not in adm_html
    assert "Effectif actif" in adm_html
    assert "Équipe enseignante" in adm_html
    assert "Taux de réussite" in adm_html
    assert "Situation financière" in adm_html
    assert "Santé du serveur local" in adm_html
    assert "Assistant de reprise" in adm_html
    assert "Démarrage automatique Windows" in adm_html
    assert "Sauvegarde automatique" in adm_html
    assert "Répartition par sexe" in adm_html
    # Le rôle historique ADMIN est une compatibilité explicite avec Super Admin.
    assert 'id="dashboard-backup-button"' in adm_html

    # 2. Enseignant : voit ses KPI pédagogiques, mais JAMAIS la situation financière ni l'admin RBAC
    teacher_client = app.test_client()
    r_tch = _login(teacher_client, "titulaire_cm2", "Titulaire2026!")
    assert r_tch.status_code == 200
    tch_html = r_tch.data.decode("utf-8")
    assert "Effectif actif" in tch_html
    assert "Taux de réussite" in tch_html
    assert "Santé du serveur local" not in tch_html
    assert "Assistant de reprise" not in tch_html
    assert "Situation financière" not in tch_html
    assert "Comptabilité scolaire" not in tch_html
    assert "Rôles & Permissions" not in tch_html
    assert 'id="dashboard-backup-button"' not in tch_html

    # 3. Comptable : voit la Situation financière & Comptabilité, mais JAMAIS la saisie des notes ni les bulletins
    comp_client = app.test_client()
    r_cmp = _login(comp_client, "comptable_design", "Comptable2026!")
    assert r_cmp.status_code == 200
    cmp_html = r_cmp.data.decode("utf-8")
    assert "Situation financière" in cmp_html
    assert "Comptabilité scolaire" in cmp_html
    assert "Saisie des notes" not in cmp_html
    assert "Bulletins scolaires PDF" not in cmp_html
    assert 'id="dashboard-backup-button"' not in cmp_html

    establishment_admin_client = app.test_client()
    establishment_admin_response = _login(
        establishment_admin_client,
        "admin_etab_dashboard",
        "AdminEtabDashboard2026!",
    )
    assert establishment_admin_response.status_code == 200
    assert 'id="dashboard-backup-button"' not in establishment_admin_response.data.decode("utf-8")

    # 4. Le bouton de sauvegarde du tableau de bord est réservé au Super Admin
    super_client = app.test_client()
    super_response = _login(super_client, "superadmin_dashboard", "SuperAdminDashboard2026!")
    assert super_response.status_code == 200
    assert 'id="dashboard-backup-button"' in super_response.data.decode("utf-8")

    # 5. Identité administrative distincte sur papier blanc (§9) pour tous les états scolaires
    for doc_url in (
        f"/resultats/bulletins?class_id={cm2_id}&period_id={t1_id}",
        f"/resultats/releve?class_id={cm2_id}&period_id={t1_id}",
        f"/resultats/classement?class_id={cm2_id}&period_id={t1_id}",
        f"/resultats/tableau-synoptique?class_id={cm2_id}&period_id={t1_id}",
        f"/resultats/proposition-fin-annee?class_id={cm2_id}",
    ):
        resp_doc = admin_client.get(doc_url)
        assert resp_doc.status_code == 200
        doc_html = resp_doc.data.decode("utf-8")
        assert ("yn-paper-preview" in doc_html) or ("yn-synoptic-sheet" in doc_html)
