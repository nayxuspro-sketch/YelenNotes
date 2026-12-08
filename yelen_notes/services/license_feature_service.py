"""Catalogue et disponibilité des fonctionnalités par type de licence."""

from __future__ import annotations

from flask import current_app, g

from yelen_notes.extensions import db
from yelen_notes.models import (
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    LICENSE_TYPES,
    LicenseFeatureAvailability,
)


LICENSE_FEATURES: tuple[dict[str, object], ...] = (
    {"code": "dashboard", "category": "Pilotage", "label": "Tableau de bord", "description": "Indicateurs et vue générale de l'établissement.", "mono": True, "multi": True},
    {"code": "school_calendar", "category": "Administration scolaire", "label": "Années & Périodes", "description": "Gestion des années scolaires et périodes d'évaluation.", "mono": True, "multi": True},
    {"code": "student_management", "category": "Scolarité & Élèves", "label": "Élèves & Inscriptions", "description": "Dossiers, inscriptions, listes et statuts des élèves.", "mono": True, "multi": True},
    {"code": "student_cards", "category": "Scolarité & Élèves", "label": "Cartes d’identité scolaires", "description": "Photos, cachets et génération des cartes scolaires.", "mono": False, "multi": True},
    {"code": "network_student_data", "category": "Scolarité & Élèves", "label": "Données personnelles étendues", "description": "Informations familiales et photos complémentaires dans les dossiers élèves.", "mono": False, "multi": True},
    {"code": "absences", "category": "Scolarité & Élèves", "label": "Suivi des absences et discipline", "description": "Registre de vie scolaire, absences, retards et discipline.", "mono": True, "multi": True},
    {"code": "parent_portal", "category": "Scolarité & Élèves", "label": "Espace Parent / Tuteur", "description": "Consultation des informations des enfants rattachés.", "mono": True, "multi": True},
    {"code": "pedagogical_management", "category": "Organisation pédagogique", "label": "Gestion pédagogique", "description": "Classes, matières, titulaires et planification multigrade.", "mono": True, "multi": True},
    {"code": "grades", "category": "Évaluations & Résultats", "label": "Évaluations et notes", "description": "Saisie, contrôle, historique et outils de suivi des notes.", "mono": True, "multi": True},
    {"code": "bulletins_results", "category": "Bulletins & Résultats", "label": "Bulletins, relevés et classements", "description": "Consultation, impression et export des résultats scolaires.", "mono": True, "multi": True},
    {"code": "synoptic", "category": "Bulletins & Résultats", "label": "Tableau synoptique", "description": "Consultation et édition du tableau synoptique.", "mono": True, "multi": True},
    {"code": "end_year_proposition", "category": "Bulletins & Résultats", "label": "Proposition de fin d’année", "description": "Décisions de passage et propositions de fin d’année.", "mono": True, "multi": True},
    {"code": "accounting", "category": "Finances", "label": "Comptabilité scolaire", "description": "Paiements, états, redevables, reçus et rubriques financières.", "mono": False, "multi": True},
    {"code": "family_communication", "category": "Administration & Sécurité", "label": "Communication familles", "description": "Préférences et communications SMS avec les familles.", "mono": True, "multi": True},
    {"code": "user_management", "category": "Administration & Sécurité", "label": "Comptes utilisateurs", "description": "Création, mise à jour et gestion des comptes.", "mono": True, "multi": True},
    {"code": "rbac_management", "category": "Administration & Sécurité", "label": "Rôles & Permissions", "description": "Gestion des rôles, permissions et périmètres d’accès.", "mono": True, "multi": True},
    {"code": "backups", "category": "Administration & Sécurité", "label": "Sauvegardes SQLite", "description": "Création, vérification, téléchargement et restauration des sauvegardes.", "mono": True, "multi": True},
    {"code": "audit_logs", "category": "Administration & Sécurité", "label": "Journaux & Diagnostic", "description": "Consultation et export des journaux de sécurité et d’activité.", "mono": True, "multi": True},
    {"code": "online_updates", "category": "Administration & Sécurité", "label": "Mises à jour en ligne", "description": "Consultation et installation des mises à jour de l’application.", "mono": True, "multi": True},
    {"code": "establishment_settings", "category": "Paramètres", "label": "Établissement & Logo", "description": "Paramètres généraux, identité et logo de l’établissement.", "mono": True, "multi": True},
)

_FEATURES_BY_CODE = {str(item["code"]): item for item in LICENSE_FEATURES}

# Routes protégées également côté serveur. Le contrôle RBAC existant reste appliqué ensuite.
_ENDPOINT_FEATURES: dict[str, str] = {
    "dashboard.": "dashboard",
    "settings.school_years": "school_calendar",
    "settings.update_school_year": "school_calendar",
    "settings.periods": "school_calendar",
    "settings.change_period_status": "school_calendar",
    "settings.update_period": "school_calendar",
    "settings.establishment": "establishment_settings",
    "settings.school_logo": "establishment_settings",
    "academics.": "pedagogical_management",
    "titulars.": "pedagogical_management",
    "multigrade.": "pedagogical_management",
    "grades.": "grades",
    "students.": "student_management",
    "operations.parent_portal": "parent_portal",
    "operations.parent_child_bulletin_pdf": "bulletins_results",
    "operations.parent_sms_preferences": "family_communication",
    "operations.family_sms_center": "family_communication",
    "operations.absences_manage": "absences",
    "operations.absences_register_pdf": "absences",
    "reports.synoptic_report": "synoptic",
    "reports.synoptic_report_pdf": "synoptic",
    "reports.synoptic_report_excel": "synoptic",
    "reports.end_of_year_proposition": "end_year_proposition",
    "reports.archive_proposition_trace": "end_year_proposition",
    "reports.validate_end_of_year_decisions": "end_year_proposition",
    "reports.end_of_year_proposition_pdf": "end_year_proposition",
    "reports.end_of_year_proposition_excel": "end_year_proposition",
    "admin.users_manage": "user_management",
    "admin.update_user": "user_management",
    "admin.reset_user_password": "user_management",
    "admin.updates_manage": "online_updates",
    "admin.apply_online_update_route": "online_updates",
    "admin.apply_offline_update_route": "online_updates",
    "admin.backups_manage": "backups",
    "admin.trigger_manual_backup": "backups",
    "admin.download_backup": "backups",
    "admin.verify_existing_backup": "backups",
    "admin.update_backup_settings": "backups",
    "admin.restore_backup": "backups",
    "admin.audit_logs_view": "audit_logs",
    "rbac_admin.": "rbac_management",
}


def feature_for_endpoint(endpoint: str | None) -> str | None:
    """Retourne le code de fonctionnalité correspondant à un endpoint Flask."""
    if not endpoint:
        return None
    for prefix, feature_code in _ENDPOINT_FEATURES.items():
        if endpoint == prefix or (prefix.endswith(".") and endpoint.startswith(prefix)):
            return feature_code
    if endpoint.startswith("reports.") and endpoint not in {
        "reports.synoptic_report", "reports.synoptic_report_pdf", "reports.synoptic_report_excel",
        "reports.end_of_year_proposition", "reports.archive_proposition_trace",
        "reports.validate_end_of_year_decisions", "reports.end_of_year_proposition_pdf",
        "reports.end_of_year_proposition_excel",
    }:
        return "bulletins_results"
    return None


def _validated_license_type(license_type: str | None = None) -> str:
    if license_type in LICENSE_TYPES:
        return license_type
    evaluation = getattr(g, "runtime_license_evaluation", None)
    active = getattr(evaluation, "license_type", None)
    if active in LICENSE_TYPES:
        return active
    try:
        return LICENSE_MULTIPOSTE if current_app.config.get("SERVER_MODE") == "multiposte" else LICENSE_MONOPOSTE
    except RuntimeError:
        return LICENSE_MONOPOSTE


def _feature_overrides(license_type: str) -> dict[str, bool]:
    cache_key = f"_license_feature_overrides_{license_type}"
    try:
        cached = getattr(g, cache_key, None)
    except RuntimeError:
        cached = None
    if cached is not None:
        return cached
    overrides = {
        row.feature_code: bool(row.is_enabled)
        for row in LicenseFeatureAvailability.query.filter_by(license_type=license_type).all()
    }
    try:
        setattr(g, cache_key, overrides)
    except RuntimeError:
        pass
    return overrides


def is_feature_enabled(feature_code: str, license_type: str | None = None) -> bool:
    """Indique si une fonctionnalité est disponible pour le type de licence actif."""
    feature = _FEATURES_BY_CODE.get(feature_code)
    if feature is None:
        return False
    resolved_type = _validated_license_type(license_type)
    override = _feature_overrides(resolved_type).get(feature_code)
    if override is not None:
        return override
    return bool(feature["multi"] if resolved_type == LICENSE_MULTIPOSTE else feature["mono"])


def get_feature_matrix(license_type: str) -> list[dict[str, object]]:
    """Retourne le catalogue regroupé par rubrique et l’état effectif pour une licence."""
    if license_type not in LICENSE_TYPES:
        raise ValueError("Type de licence invalide.")
    overrides = _feature_overrides(license_type)
    return [
        {
            **item,
            "enabled": overrides.get(
                str(item["code"]),
                bool(item["multi"] if license_type == LICENSE_MULTIPOSTE else item["mono"]),
            ),
        }
        for item in LICENSE_FEATURES
    ]


def grouped_feature_matrix(license_type: str) -> list[dict[str, object]]:
    groups: dict[str, list[dict[str, object]]] = {}
    for item in get_feature_matrix(license_type):
        groups.setdefault(str(item["category"]), []).append(item)
    return [{"category": category, "features": features} for category, features in groups.items()]
