"""Modèles relationnels SQLAlchemy de OviCloud Notes (15 tables conformes au dossier validé)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from flask_login import UserMixin
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    event,
    select,
)
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from yelen_notes.extensions import db


def utcnow_naive() -> datetime:
    """Horodatage UTC sans fuseau pour compatibilité homogène SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Constantes métier et codes de rôles RBAC (§3 Module RBAC)
ROLE_SUPER_ADMIN = "SUPER_ADMIN"
ROLE_ADMIN_ETAB = "ADMIN_ETABLISSEMENT"
ROLE_ADMIN = "ADMIN"  # Alias historique rattaché à SUPER_ADMIN pour compatibilité ascendante
ROLE_DIRECTEUR = "DIRECTEUR"
ROLE_SECRETAIRE = "SECRETAIRE"
ROLE_ENSEIGNANT = "ENSEIGNANT"
ROLE_ENSEIGNANT_SECONDAIRE_RESEAU = "ENS_SEC_RESEAU"
ROLE_ENSEIGNANT_PRIMAIRE_RESEAU = "ENS_PRI_RESEAU"
ROLE_COMPTABLE = "COMPTABLE"
ROLE_SURVEILLANT = "SURVEILLANT"
ROLE_PARENT = "PARENT"
ROLE_CONSULTATION = "CONSULTATION"

ALL_ROLES = (
    ROLE_SUPER_ADMIN,
    ROLE_ADMIN_ETAB,
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    ROLE_SECRETAIRE,
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    ROLE_COMPTABLE,
    ROLE_SURVEILLANT,
    ROLE_PARENT,
    ROLE_CONSULTATION,
)

ROLE_LABELS = {
    ROLE_SUPER_ADMIN: "Super administrateur",
    ROLE_ADMIN_ETAB: "Administrateur d'établissement",
    ROLE_ADMIN: "Super administrateur",
    ROLE_DIRECTEUR: "Directeur / Directrice",
    ROLE_SECRETAIRE: "Secrétaire",
    ROLE_ENSEIGNANT: "Enseignant",
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU: "Enseignant Secondaire Multipostes Réseau",
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU: "Enseignant Primaire Multipostes Réseau",
    ROLE_COMPTABLE: "Comptable",
    ROLE_SURVEILLANT: "Surveillant",
    ROLE_PARENT: "Parent / Tuteur",
    ROLE_CONSULTATION: "Consultation uniquement",
}

# Actions standard du système de permissions granulaires (§4 Module RBAC)
PERM_VIEW = "VIEW"
PERM_CREATE = "CREATE"
PERM_UPDATE = "UPDATE"
PERM_DELETE = "DELETE"
PERM_VALIDATE = "VALIDATE"
PERM_EXPORT = "EXPORT"
PERM_PRINT = "PRINT"
PERM_MANAGE = "MANAGE"

ALL_PERMISSION_ACTIONS = (
    PERM_VIEW,
    PERM_CREATE,
    PERM_UPDATE,
    PERM_DELETE,
    PERM_VALIDATE,
    PERM_EXPORT,
    PERM_PRINT,
    PERM_MANAGE,
)

PERMISSION_ACTION_LABELS = {
    PERM_VIEW: "Consulter",
    PERM_CREATE: "Créer",
    PERM_UPDATE: "Modifier",
    PERM_DELETE: "Supprimer",
    PERM_VALIDATE: "Valider",
    PERM_EXPORT: "Exporter",
    PERM_PRINT: "Imprimer",
    PERM_MANAGE: "Administrer",
}

STATUS_BROUILLON = "BROUILLON"
STATUS_OUVERTE = "OUVERTE"
STATUS_CLOTUREE = "CLOTUREE"
LIFECYCLE_STATUSES = (STATUS_BROUILLON, STATUS_OUVERTE, STATUS_CLOTUREE)

GRADE_NON_SAISIE = "NON_SAISIE"
GRADE_NUMERIQUE = "NUMERIQUE"
GRADE_ABSENT = "ABSENT"
GRADE_DISPENSE = "DISPENSE"
GRADE_STATUSES = (GRADE_NON_SAISIE, GRADE_NUMERIQUE, GRADE_ABSENT, GRADE_DISPENSE)

ABSENCE_ZERO = "ZERO"
ABSENCE_NEUTRALIZE = "NEUTRALIZE"
ABSENCE_UNRANKED = "UNRANKED"
ABSENCE_POLICIES = (ABSENCE_ZERO, ABSENCE_NEUTRALIZE, ABSENCE_UNRANKED)

ROUNDING_HALF_UP = "ROUND_HALF_UP"
ROUNDING_HALF_EVEN = "ROUND_HALF_EVEN"
ROUNDING_DOWN = "ROUND_DOWN"
ROUNDING_MODES = (ROUNDING_HALF_UP, ROUNDING_HALF_EVEN, ROUNDING_DOWN)

TIE_COMPETITION = "COMPETITION"  # 1er, 1er ex, 3e
TIE_DENSE = "DENSE"              # 1er, 1er ex, 2e
TIE_MODES = (TIE_COMPETITION, TIE_DENSE)

ANNUAL_SIMPLE = "SIMPLE"
ANNUAL_WEIGHTED = "WEIGHTED"
ANNUAL_MODES = (ANNUAL_SIMPLE, ANNUAL_WEIGHTED)



LICENSE_EXPIRY_WARNING_DAYS = 15
LICENSE_MONOPOSTE = "MONOPOSTE"
LICENSE_MULTIPOSTE = "MULTIPOSTE"
LICENSE_TYPES = (LICENSE_MONOPOSTE, LICENSE_MULTIPOSTE)
