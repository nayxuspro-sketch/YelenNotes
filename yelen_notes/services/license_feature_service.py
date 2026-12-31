"""Catalogue et disponibilité des fonctionnalités et sous-fonctionnalités par licence."""

from __future__ import annotations

from flask import current_app, g

from yelen_notes.models import (
    LICENSE_MONOPOSTE,
    LICENSE_MULTIPOSTE,
    LICENSE_TYPES,
    LicenseFeatureAvailability,
)


def _sub(code: str, label: str, description: str) -> dict[str, str]:
    return {"code": code, "label": label, "description": description}


def _feature(
    code: str,
    category: str,
    label: str,
    description: str,
    mono: bool,
    multi: bool,
    *subfeatures: dict[str, str],
) -> dict[str, object]:
    return {
        "code": code,
        "category": category,
        "label": label,
        "description": description,
        "mono": mono,
        "multi": multi,
        "subfeatures": list(subfeatures),
    }


# Les sous-fonctionnalités sont des autorisations fines sous leur fonctionnalité
# principale. Les valeurs par défaut reprennent la disponibilité de leur parent.
LICENSE_FEATURES: tuple[dict[str, object], ...] = (
    _feature("dashboard", "Pilotage", "Tableau de bord", "Indicateurs et vue générale de l'établissement.", True, True,
        _sub("dashboard.overview", "Vue générale", "Indicateurs scolaires et alertes du tableau de bord."),
        _sub("dashboard.financial_summary", "Synthèse financière", "Totaux de recettes, paiements et dépenses.")),
    _feature("school_calendar", "Administration scolaire", "Années & Périodes", "Gestion des années scolaires et périodes d'évaluation.", True, True,
        _sub("school_calendar.school_years", "Années scolaires", "Création, modification et sélection des années scolaires."),
        _sub("school_calendar.periods", "Périodes d'évaluation", "Création et suivi des trimestres ou périodes.")),
    _feature("student_management", "Scolarité & Élèves", "Élèves & Inscriptions", "Dossiers, inscriptions, listes et statuts des élèves.", True, True,
        _sub("student_management.registry", "Dossiers élèves", "Enregistrement et consultation des dossiers individuels."),
        _sub("student_management.enrollments", "Inscriptions", "Inscription, réinscription et édition des inscriptions."),
        _sub("student_management.class_lists", "Listes par classe", "Listes alphabétiques, exports et listes d'élèves."),
        _sub("student_management.statuses", "Statuts des élèves", "Gestion des statuts, numérotation et état annuel des effectifs par statut."),
        _sub("student_management.year_transition", "Passage d'année", "Validation du passage et de la réinscription annuelle."),
        _sub("student_management.transfer", "Passeport scolaire", "Export et import hors ligne, chiffrés, des parcours scolaires validés entre établissements.")),
    _feature("student_cards", "Scolarité & Élèves", "Cartes d’identité scolaires", "Photos, cachets et génération des cartes scolaires.", False, True,
        _sub("student_cards.generation", "Génération des cartes", "Préparation et téléchargement des cartes scolaires."),
        _sub("student_cards.photos", "Photos des élèves", "Consultation et gestion des photos pour les cartes."),
        _sub("student_cards.stamps", "Cachets des classes", "Consultation et gestion des cachets à imprimer.")),
    _feature("network_student_data", "Scolarité & Élèves", "Données personnelles étendues", "Informations familiales et photos complémentaires dans les dossiers élèves.", False, True,
        _sub("network_student_data.family_details", "Informations familiales", "Lieu de naissance et noms des parents."),
        _sub("network_student_data.emergency_contacts", "Contacts d'urgence", "Enregistrement et consultation des coordonnées d'urgence."),
        _sub("network_student_data.photos", "Photos complémentaires", "Ajout des photos depuis les dossiers élèves.")),
    _feature("absences", "Scolarité & Élèves", "Suivi des absences et discipline", "Registre de vie scolaire, absences, retards et discipline.", True, True,
        _sub("absences.register", "Registre des absences", "Saisie et consultation des absences, retards et incidents."),
        _sub("absences.print", "Impression du registre", "Génération du registre de vie scolaire en PDF.")),
    _feature("parent_portal", "Scolarité & Élèves", "Espace Parent / Tuteur", "Consultation des informations des enfants rattachés.", True, True,
        _sub("parent_portal.overview", "Consultation de l'espace", "Accès des parents aux informations de leurs enfants."),
        _sub("parent_portal.bulletins", "Bulletins des enfants", "Affichage des synthèses et impression des bulletins."),
        _sub("parent_portal.absences", "Absences des enfants", "Consultation des absences et retards signalés.")),
    _feature("pedagogical_management", "Organisation pédagogique", "Gestion pédagogique", "Classes, matières, titulaires et planification multigrade.", True, True,
        _sub("pedagogical_management.classes", "Classes", "Création, modification et organisation des classes."),
        _sub("pedagogical_management.subjects", "Matières et enseignants", "Affectation des matières et des enseignants."),
        _sub("pedagogical_management.scales", "Barèmes et appréciations", "Règles de calcul, barèmes et appréciations."),
        _sub("pedagogical_management.titulars", "Titulaires", "Affectation et gestion des titulaires de classe."),
        _sub("pedagogical_management.multigrade", "Planification multigrade", "Outils de planification des classes multigrades.")),
    _feature("curriculum_coverage", "Organisation pédagogique", "Couverture du programme", "Suivi des notions abordées, à reprendre ou non abordées.", False, True),
    _feature("pedagogical_library", "Organisation pédagogique", "Bibliothèque pédagogique", "Ressources pédagogiques locales et paquets partageables hors ligne.", True, True),
    _feature("pedagogical_visits", "Organisation pédagogique", "Carnet de visites pédagogiques", "Comptes rendus transparents de visites et suivi d’actions convenues.", True, True),
    _feature("timetables", "Organisation pédagogique", "Emplois du temps", "Planification hebdomadaire des cours et activités du primaire, du post-primaire et du secondaire.", False, True),
    _feature("grades", "Évaluations & Résultats", "Évaluations et notes", "Saisie, contrôle, historique et outils de suivi des notes.", True, True,
        _sub("grades.entry", "Saisie des notes", "Saisie, modification et enregistrement des notes."),
        _sub("grades.class_balance", "Bilan trimestriel", "Consultation des bilans de notes par classe."),
        _sub("grades.print_sheets", "Relevés de notes", "Impression des relevés de notes et grilles vierges."),
        _sub("grades.remediation", "Progression et remédiation", "Suivi des progrès et actions de remédiation."),
        _sub("grades.remediation_assistant", "Assistant de remédiation hors ligne", "Pistes déterministes à partir des notes et ressources locales; réservé à la licence Multiposte Réseau."),
        _sub("grades.observations", "Observations", "Saisie des observations de période."),
        _sub("grades.history", "Historique des notes", "Consultation de l'historique des résultats."),
        _sub("grades.photo_scanning", "Saisie papier par photo", "Préremplissage hors ligne de grilles QCM, avec vérification avant enregistrement.")),
    _feature("bulletins_results", "Bulletins & Résultats", "Bulletins, relevés et classements", "Consultation, impression et export des résultats scolaires.", True, True,
        _sub("bulletins_results.releves", "Relevés périodiques", "Consultation et export des relevés de période."),
        _sub("bulletins_results.rankings", "Classements et mérites", "Classements des élèves et palmarès."),
        _sub("bulletins_results.bulletins", "Bulletins scolaires", "Consultation et génération des bulletins."),
        _sub("bulletins_results.audio", "Bulletins audio", "Génération des résumés audio des bulletins."),
        _sub("bulletins_results.verification", "Vérification des bulletins", "Vérification hors ligne des signatures des bulletins.")),
    _feature("synoptic", "Bulletins & Résultats", "Tableau synoptique", "Consultation et édition du tableau synoptique.", True, True,
        _sub("synoptic.view", "Consultation", "Affichage du tableau synoptique des résultats."),
        _sub("synoptic.exports", "Exports", "Téléchargement PDF et Excel du tableau synoptique.")),
    _feature("end_year_proposition", "Bulletins & Résultats", "Proposition de fin d’année", "Décisions de passage et propositions de fin d’année.", True, True,
        _sub("end_year_proposition.review", "Consultation des propositions", "Affichage des propositions de passage en classe supérieure."),
        _sub("end_year_proposition.validation", "Validation des décisions", "Validation des décisions de fin d'année."),
        _sub("end_year_proposition.exports", "Exports", "Téléchargement PDF et Excel des propositions.")),
    _feature("accounting", "Finances", "Comptabilité scolaire", "Paiements, états, redevables, reçus et rubriques financières.", False, True,
        _sub("accounting.payments", "Saisie des paiements", "Enregistrement des paiements et émission des reçus."),
        _sub("accounting.reports", "États de paiements", "Consultation des états et rapports de paiements."),
        _sub("accounting.debtors", "Registre des redevables", "Consultation et suivi des frais impayés."),
        _sub("accounting.reminders", "Relances", "Préparation des relances de paiement."),
        _sub("accounting.certificates", "Attestations et certificats", "Émission des attestations de non-redevance et certificats."),
        _sub("accounting.fee_categories", "Rubriques financières", "Gestion des rubriques et catégories de frais."),
        _sub("accounting.exports", "Exports comptables", "Téléchargement des exports financiers.")),
    _feature("family_communication", "Administration & Sécurité", "Communication familles", "Préférences et communications SMS avec les familles.", True, True,
        _sub("family_communication.center", "Centre de communication", "Gestion des communications SMS aux familles."),
        _sub("family_communication.preferences", "Préférences SMS", "Gestion des préférences de réception SMS des familles.")),
    _feature("user_management", "Administration & Sécurité", "Comptes utilisateurs", "Création, mise à jour et gestion des comptes.", True, True,
        _sub("user_management.accounts", "Comptes utilisateurs", "Création et modification des comptes."),
        _sub("user_management.password_reset", "Réinitialisation des mots de passe", "Réinitialisation des mots de passe utilisateurs.")),
    _feature("rbac_management", "Administration & Sécurité", "Rôles & Permissions", "Gestion des rôles, permissions et périmètres d’accès.", True, True,
        _sub("rbac_management.roles", "Rôles et permissions", "Gestion des rôles, permissions et matrices d'accès."),
        _sub("rbac_management.user_scopes", "Périmètres utilisateurs", "Affectation des rôles et périmètres des utilisateurs."),
        _sub("rbac_management.establishments", "Établissements", "Création et sélection des établissements.")),
    _feature("backups", "Administration & Sécurité", "Sauvegardes SQLite", "Création, vérification, téléchargement et restauration des sauvegardes.", True, True,
        _sub("backups.create", "Créer une sauvegarde", "Création manuelle d'une sauvegarde."),
        _sub("backups.download", "Télécharger une sauvegarde", "Téléchargement des sauvegardes disponibles."),
        _sub("backups.verify", "Vérifier une sauvegarde", "Vérification de l'intégrité d'une sauvegarde."),
        _sub("backups.restore", "Restaurer une sauvegarde", "Restauration d'une sauvegarde existante."),
        _sub("backups.settings", "Paramètres de sauvegarde", "Configuration des sauvegardes automatiques.")),
    _feature("audit_logs", "Administration & Sécurité", "Journaux & Diagnostic", "Consultation et export des journaux de sécurité et d’activité.", True, True,
        _sub("audit_logs.view", "Consultation des journaux", "Consultation des journaux d'activité et de sécurité."),
        _sub("audit_logs.export", "Exports et intégrité", "Export des journaux et vérification de leur intégrité.")),
    _feature("online_updates", "Administration & Sécurité", "Mises à jour en ligne", "Consultation et installation des mises à jour de l’application.", True, True,
        _sub("online_updates.check", "Consulter les mises à jour", "Consultation des mises à jour disponibles."),
        _sub("online_updates.install", "Installer les mises à jour", "Installation des mises à jour en ligne ou importées.")),
    _feature("establishment_settings", "Paramètres", "Établissement & Logo", "Paramètres généraux, identité et logo de l’établissement.", True, True,
        _sub("establishment_settings.configuration", "Informations et logo", "Modification des paramètres généraux et du logo de l'établissement.")),
)

_FEATURES_BY_CODE: dict[str, dict[str, object]] = {}
_SUBFEATURE_PARENT: dict[str, str] = {}
_MULTIPOSTE_ONLY_FEATURES = {"grades.remediation_assistant", "timetables"}
for _item in LICENSE_FEATURES:
    _FEATURES_BY_CODE[str(_item["code"])] = _item
    for _child in _item["subfeatures"]:
        _child_item = {**_child, "parent_code": _item["code"]}
        _FEATURES_BY_CODE[str(_child["code"])] = _child_item
        _SUBFEATURE_PARENT[str(_child["code"])] = str(_item["code"])


# Les endpoints sensibles sont associés à un sous-module précis. Les préfixes
# génériques en fin de table couvrent les nouvelles routes d'un module par défaut.
_ENDPOINT_FEATURES: dict[str, str] = {
    "dashboard.index": "dashboard.overview",
    "dashboard.switch_view_year": "dashboard.overview",
    "settings.school_years": "school_calendar.school_years",
    "settings.update_school_year": "school_calendar.school_years",
    "settings.periods": "school_calendar.periods",
    "settings.change_period_status": "school_calendar.periods",
    "settings.update_period": "school_calendar.periods",
    "settings.establishment": "establishment_settings.configuration",
    "academics.classes_list": "pedagogical_management.classes",
    "academics.update_class": "pedagogical_management.classes",
    "academics.subjects_entry_shortcut": "pedagogical_management.subjects",
    "academics.subject_teachers": "pedagogical_management.subjects",
    "academics.class_subjects": "pedagogical_management.subjects",
    "academics.update_subject": "pedagogical_management.subjects",
    "academics.delete_subject": "pedagogical_management.subjects",
    "academics.policies_and_scales": "pedagogical_management.scales",
    "curriculum_coverage.": "curriculum_coverage",
    "pedagogical_library.": "pedagogical_library",
    "pedagogical_visits.": "pedagogical_visits",
    "paper_assessments.": "grades.photo_scanning",
    "grades.grade_entry": "grades.entry",
    "grades.api_save_cell": "grades.entry",
    "grades.save_grid_form": "grades.entry",
    "grades.class_period_balance": "grades.class_balance",
    "grades.print_subject_grade_sheet": "grades.print_sheets",
    "grades.print_blank_subject_grade_sheet": "grades.print_sheets",
    "grades.progress_remediation": "grades.remediation",
    "grades.remediation_assistant": "grades.remediation_assistant",
    "grades.remediation_assistant_resource": "grades.remediation_assistant",
    "grades.period_observations": "grades.observations",
    "grades.grade_history_view": "grades.history",
    "students.student_registry": "student_management.registry",
    "students.student_record_detail": "student_management.registry",
    "students.students_list": "student_management.enrollments",
    "students.student_detail": "student_management.enrollments",
    "students.students_bulk_edit": "student_management.enrollments",
    "students.alphabetical_class_list": "student_management.class_lists",
    "students.student_statuses_manage": "student_management.statuses",
    "students.student_status_report": "student_management.statuses",
    "students.student_status_report_excel": "student_management.statuses",
    "students.toggle_student_status": "student_management.statuses",
    "students.renumber_class": "student_management.statuses",
    "students.download_excel_template": "student_management.class_lists",
    "students.import_excel": "student_management.class_lists",
    "students.export_excel": "student_management.class_lists",
    "students.year_transition": "student_management.year_transition",
    "students.transfer_export": "student_management.transfer",
    "students.transfer_import": "student_management.transfer",
    "students.student_transfer_record_detail": "student_management.transfer",
    "student_cards.index": "student_cards",
    "student_cards.generate": "student_cards.generation",
    "student_cards.photo_view": "student_cards.photos",
    "student_cards.upload_photo": "student_cards.photos",
    "student_cards.delete_photo": "student_cards.photos",
    "student_cards.stamp_view": "student_cards.stamps",
    "student_cards.upload_stamp": "student_cards.stamps",
    "operations.parent_portal": "parent_portal.overview",
    "operations.parent_child_bulletin_pdf": "parent_portal.bulletins",
    "operations.parent_child_followup": "parent_portal.bulletins",
    "operations.parent_sms_preferences": "family_communication.preferences",
    "operations.family_sms_center": "family_communication.center",
    "operations.absences_manage": "absences.register",
    "operations.absences_register_pdf": "absences.print",
    "operations.accounting_manage": "accounting.payments",
    "operations.student_payment_report": "accounting.reports",
    "operations.debtor_register": "accounting.debtors",
    "operations.payment_reminders": "accounting.reminders",
    "operations.non_debtor_certificates": "accounting.certificates",
    "operations.non_debtor_certificate_pdf": "accounting.certificates",
    "operations.school_enrollment_certificates": "accounting.certificates",
    "operations.school_enrollment_certificate_pdf": "accounting.certificates",
    "operations.accounting_export_csv": "accounting.exports",
    "operations.finance_schedules_manage": "accounting.fee_categories",
    "operations.student_payment_record": "accounting.payments",
    "operations.student_payment_receipt": "accounting.payments",
    "conduct.index": "absences.register",
    "reports.period_releve": "bulletins_results.releves",
    "reports.period_releve_pdf": "bulletins_results.releves",
    "reports.period_releve_excel": "bulletins_results.releves",
    "reports.merit_ranking": "bulletins_results.rankings",
    "reports.merit_ranking_pdf": "bulletins_results.rankings",
    "reports.merit_ranking_excel": "bulletins_results.rankings",
    "timetables.": "timetables",
    "reports.bulletins_center": "bulletins_results.bulletins",
    "reports.bulletin_audio": "bulletins_results.audio",
    "reports.bulletins_pdf": "bulletins_results.bulletins",
    "reports.bulletin_signature_public_key_download": "bulletins_results.verification",
    "reports.bulletin_verify_offline": "bulletins_results.verification",
    "reports.synoptic_report": "synoptic.view",
    "reports.synoptic_report_pdf": "synoptic.exports",
    "reports.synoptic_report_excel": "synoptic.exports",
    "reports.end_of_year_proposition": "end_year_proposition.review",
    "reports.archive_proposition_trace": "end_year_proposition.review",
    "reports.validate_end_of_year_decisions": "end_year_proposition.validation",
    "reports.end_of_year_proposition_pdf": "end_year_proposition.exports",
    "reports.end_of_year_proposition_excel": "end_year_proposition.exports",
    "admin.users_manage": "user_management",
    "admin.update_user": "user_management.accounts",
    "admin.reset_user_password": "user_management.password_reset",
    "admin.updates_manage": "online_updates",
    "admin.apply_online_update_route": "online_updates.install",
    "admin.apply_offline_update_route": "online_updates.install",
    "admin.backups_manage": "backups",
    "admin.trigger_manual_backup": "backups.create",
    "admin.download_backup": "backups.download",
    "admin.verify_existing_backup": "backups.verify",
    "admin.update_backup_settings": "backups.settings",
    "admin.restore_backup": "backups.restore",
    "admin.audit_logs_view": "audit_logs.view",
    "rbac_admin.index": "rbac_management.roles",
    "rbac_admin.create_role_route": "rbac_management.roles",
    "rbac_admin.update_role_route": "rbac_management.roles",
    "rbac_admin.delete_role_route": "rbac_management.roles",
    "rbac_admin.save_role_matrix": "rbac_management.roles",
    "rbac_admin.create_permission_route": "rbac_management.roles",
    "rbac_admin.inspect_user_permissions": "rbac_management.user_scopes",
    "rbac_admin.update_user_roles_and_scope": "rbac_management.user_scopes",
    "rbac_admin.add_user_override": "rbac_management.user_scopes",
    "rbac_admin.delete_user_override": "rbac_management.user_scopes",
    "rbac_admin.create_establishment": "rbac_management.establishments",
    "rbac_admin.switch_establishment": "rbac_management.establishments",
    "rbac_admin.export_audit_logs_csv": "audit_logs.export",
    "rbac_admin.export_audit_logs_integrity": "audit_logs.export",
    # Préfixes de repli pour garantir le contrôle des nouvelles vues de chaque module.
    "dashboard.": "dashboard.overview",
    "academics.": "pedagogical_management",
    "titulars.": "pedagogical_management.titulars",
    "multigrade.": "pedagogical_management.multigrade",
    "grades.": "grades.entry",
    "students.": "student_management.registry",
    "operations.parent_portal": "parent_portal.overview",
    "operations.parent_child_bulletin_pdf": "parent_portal.bulletins",
    "operations.parent_child_followup": "parent_portal.bulletins",
    "operations.parent_sms_preferences": "family_communication.preferences",
    "operations.family_sms_center": "family_communication.center",
    "operations.absences_manage": "absences.register",
    "operations.absences_register_pdf": "absences.print",
    "reports.": "bulletins_results.bulletins",
    "admin.": "user_management.accounts",
    "rbac_admin.": "rbac_management.roles",
}


def feature_for_endpoint(endpoint: str | None) -> str | None:
    """Retourne le code de fonctionnalité associé à un endpoint Flask."""
    if not endpoint:
        return None
    exact = _ENDPOINT_FEATURES.get(endpoint)
    if exact:
        return exact
    for prefix, feature_code in _ENDPOINT_FEATURES.items():
        if prefix.endswith(".") and endpoint.startswith(prefix):
            return feature_code
    if endpoint.startswith("reports."):
        if "synoptic" in endpoint:
            return "synoptic.view"
        if "end_of_year" in endpoint or "proposition" in endpoint:
            return "end_year_proposition.review"
        return "bulletins_results.bulletins"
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


def _base_enabled(feature_code: str, license_type: str) -> bool:
    feature = _FEATURES_BY_CODE.get(feature_code)
    if feature is None:
        return False
    if feature_code in _MULTIPOSTE_ONLY_FEATURES:
        return license_type == LICENSE_MULTIPOSTE
    parent_code = _SUBFEATURE_PARENT.get(feature_code)
    if parent_code:
        feature = _FEATURES_BY_CODE[parent_code]
    return bool(feature["multi"] if license_type == LICENSE_MULTIPOSTE else feature["mono"])


def is_feature_enabled(feature_code: str, license_type: str | None = None) -> bool:
    """Retourne la disponibilité effective d'une fonctionnalité ou sous-fonction."""
    if feature_code not in _FEATURES_BY_CODE:
        return False
    resolved_type = _validated_license_type(license_type)
    # Modules contractuels : aucun override de matrice ne peut les activer en monoposte.
    if feature_code in _MULTIPOSTE_ONLY_FEATURES and resolved_type != LICENSE_MULTIPOSTE:
        return False
    overrides = _feature_overrides(resolved_type)
    parent_code = _SUBFEATURE_PARENT.get(feature_code)
    if parent_code:
        if not is_feature_enabled(parent_code, resolved_type):
            return False
        return overrides.get(feature_code, _base_enabled(feature_code, resolved_type))
    return overrides.get(feature_code, _base_enabled(feature_code, resolved_type))


def all_feature_codes() -> set[str]:
    """Renvoie les codes principaux et secondaires autorisés dans le catalogue."""
    return set(_FEATURES_BY_CODE)


def get_feature_matrix(license_type: str) -> list[dict[str, object]]:
    """Retourne le catalogue et les états cochés/effectifs pour une licence."""
    if license_type not in LICENSE_TYPES:
        raise ValueError("Type de licence invalide.")
    overrides = _feature_overrides(license_type)
    matrix: list[dict[str, object]] = []
    for item in LICENSE_FEATURES:
        code = str(item["code"])
        parent_checked = overrides.get(code, _base_enabled(code, license_type))
        if code == "timetables" and license_type != LICENSE_MULTIPOSTE:
            parent_checked = False
        subfeatures = []
        for child in item["subfeatures"]:
            child_code = str(child["code"])
            checked = overrides.get(child_code, _base_enabled(child_code, license_type))
            if child_code in _MULTIPOSTE_ONLY_FEATURES and license_type != LICENSE_MULTIPOSTE:
                checked = False
            subfeatures.append({
                **child,
                "enabled": checked,
                "effective_enabled": bool(parent_checked and checked),
            })
        matrix.append({
            **item,
            "enabled": parent_checked,
            "effective_enabled": bool(parent_checked),
            "subfeatures": subfeatures,
        })
    return matrix


def grouped_feature_matrix(license_type: str) -> list[dict[str, object]]:
    groups: dict[str, list[dict[str, object]]] = {}
    for item in get_feature_matrix(license_type):
        groups.setdefault(str(item["category"]), []).append(item)
    return [{"category": category, "features": features} for category, features in groups.items()]
