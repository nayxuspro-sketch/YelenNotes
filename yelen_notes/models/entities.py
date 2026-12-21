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


class Establishment(db.Model):
    """Établissement scolaire autonome pour la gestion multi-établissements et l'isolation (§8 RBAC)."""

    __tablename__ = "establishments"

    id = db.Column(Integer, primary_key=True)
    code = db.Column(String(50), unique=True, nullable=False, index=True)
    name = db.Column(String(200), nullable=False)
    ceb = db.Column(String(150), nullable=True)
    locality = db.Column(String(120), nullable=True)
    address = db.Column(String(255), nullable=True)
    phone = db.Column(String(60), nullable=True)
    email = db.Column(String(120), nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True)
    suspended_until = db.Column(DateTime, nullable=True)
    suspension_reason = db.Column(String(255), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    def is_temporarily_suspended(self, now: datetime | None = None) -> bool:
        until = self.suspended_until
        return bool(until is not None and until > (now or utcnow_naive()))


class Role(db.Model):
    """Rôle RBAC centralisé regroupant un ensemble de permissions granulaires (§3 RBAC)."""

    __tablename__ = "rbac_roles"

    id = db.Column(Integer, primary_key=True)
    code = db.Column(String(50), unique=True, nullable=False, index=True)
    name = db.Column(String(120), unique=True, nullable=False)
    description = db.Column(Text, nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True)
    is_system = db.Column(Boolean, nullable=False, default=False)
    is_global_scope = db.Column(Boolean, nullable=False, default=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    role_permissions = db.relationship(
        "RolePermission",
        back_populates="role",
        cascade="all, delete-orphan",
    )
    user_roles = db.relationship(
        "UserRole",
        back_populates="role",
    )


class Permission(db.Model):
    """Permission granulaire associée à un module, une ressource et une action (§4 RBAC)."""

    __tablename__ = "rbac_permissions"
    __table_args__ = (
        CheckConstraint(
            "action IN ('VIEW', 'CREATE', 'UPDATE', 'DELETE', 'VALIDATE', 'EXPORT', 'PRINT', 'MANAGE')",
            name="ck_rbac_permission_action",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    code = db.Column(String(100), unique=True, nullable=False, index=True)
    module = db.Column(String(60), nullable=False, index=True)
    module_label = db.Column(String(100), nullable=False)
    resource = db.Column(String(80), nullable=False)
    action = db.Column(String(30), nullable=False)
    description = db.Column(String(255), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)


class RolePermission(db.Model):
    """Association entre un rôle et une permission (§5 RBAC)."""

    __tablename__ = "rbac_role_permissions"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_rbac_role_permission"),
    )

    id = db.Column(Integer, primary_key=True)
    role_id = db.Column(
        Integer,
        ForeignKey("rbac_roles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    permission_id = db.Column(
        Integer,
        ForeignKey("rbac_permissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    role = db.relationship("Role", back_populates="role_permissions")
    permission = db.relationship("Permission")


class UserRole(db.Model):
    """Attribution d'un ou plusieurs rôles à un utilisateur (§3, §6 RBAC)."""

    __tablename__ = "rbac_user_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_rbac_user_role"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role_id = db.Column(
        Integer,
        ForeignKey("rbac_roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_by_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    user = db.relationship("User", foreign_keys=[user_id], back_populates="user_roles")
    role = db.relationship("Role", back_populates="user_roles")


class UserPermissionOverride(db.Model):
    """Permission individuelle exceptionnelle accordée (`ALLOW`) ou retirée (`DENY`) (§6 RBAC)."""

    __tablename__ = "rbac_user_permissions"
    __table_args__ = (
        UniqueConstraint("user_id", "permission_id", name="uq_rbac_user_permission"),
        CheckConstraint("effect IN ('ALLOW', 'DENY')", name="ck_rbac_override_effect"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    permission_id = db.Column(
        Integer,
        ForeignKey("rbac_permissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    effect = db.Column(String(10), nullable=False, default="ALLOW")
    reason = db.Column(String(255), nullable=False)
    granted_by_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    expires_at = db.Column(DateTime, nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    user = db.relationship("User", foreign_keys=[user_id], back_populates="permission_overrides")
    permission = db.relationship("Permission")


class UserEstablishmentScope(db.Model):
    """Périmètre explicite autorisant un utilisateur sur un établissement supplémentaire (§8 RBAC)."""

    __tablename__ = "user_establishment_scopes"
    __table_args__ = (
        UniqueConstraint("user_id", "establishment_id", name="uq_user_establishment_scope"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    user = db.relationship("User", back_populates="extra_establishments")
    establishment = db.relationship("Establishment")


class ParentStudentLink(db.Model):
    """Rattachement d'un compte Parent / Tuteur à ses enfants (§3.8, §7.C RBAC)."""

    __tablename__ = "parent_student_links"
    __table_args__ = (
        UniqueConstraint("user_id", "student_id", name="uq_parent_student_link"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id = db.Column(
        Integer,
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relationship_label = db.Column(String(60), nullable=False, default="Parent / Tuteur")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    user = db.relationship("User", back_populates="parent_links")
    student = db.relationship("Student")
    sms_preference = db.relationship(
        "FamilySmsPreference",
        back_populates="parent_link",
        uselist=False,
        cascade="all, delete-orphan",
    )


class FamilySmsPreference(db.Model):
    """Coordonnées et choix explicite de SMS pour un parent et un enfant."""

    __tablename__ = "family_sms_preferences"
    __table_args__ = (
        UniqueConstraint("parent_student_link_id", name="uq_family_sms_parent_student"),
    )

    id = db.Column(Integer, primary_key=True)
    parent_student_link_id = db.Column(
        Integer,
        ForeignKey("parent_student_links.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    phone_number = db.Column(String(24), nullable=True)
    allow_results = db.Column(Boolean, nullable=False, default=False, server_default="0")
    allow_absences = db.Column(Boolean, nullable=False, default=False, server_default="0")
    consent_source = db.Column(String(24), nullable=False, default="PARENT_PORTAL", server_default="PARENT_PORTAL")
    consent_updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    parent_link = db.relationship("ParentStudentLink", back_populates="sms_preference")


class FamilySmsOutbox(db.Model):
    """SMS minimal préparé hors ligne; aucun transport n'est actif tant qu'un téléphone n'est pas configuré."""

    __tablename__ = "family_sms_outbox"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_family_sms_outbox_dedupe"),
        CheckConstraint(
            "status IN ('PENDING_REVIEW', 'CANCELLED', 'SENDING', 'SUBMITTED', 'FAILED', 'UNKNOWN')",
            name="ck_family_sms_outbox_status",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_student_link_id = db.Column(
        Integer,
        ForeignKey("parent_student_links.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id = db.Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(String(20), nullable=False, index=True)
    source_key = db.Column(String(120), nullable=False)
    dedupe_key = db.Column(String(64), nullable=False)
    destination_phone = db.Column(String(24), nullable=False)
    message_text = db.Column(String(160), nullable=False)
    status = db.Column(String(24), nullable=False, default="PENDING_REVIEW", server_default="PENDING_REVIEW", index=True)
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive, index=True)
    cancelled_at = db.Column(DateTime, nullable=True)
    submitted_at = db.Column(DateTime, nullable=True)
    gateway_message_id = db.Column(String(120), nullable=True)
    last_error = db.Column(String(400), nullable=True)

    parent_link = db.relationship("ParentStudentLink")
    student = db.relationship("Student")
    establishment = db.relationship("Establishment")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class FamilySmsGatewayConfig(db.Model):
    """Configuration locale du serveur SMSGate pour un établissement; le secret est chiffré."""

    __tablename__ = "family_sms_gateway_configs"
    __table_args__ = (UniqueConstraint("establishment_id", name="uq_family_sms_gateway_establishment"),)

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    base_url = db.Column(String(255), nullable=False)
    username = db.Column(String(128), nullable=False)
    password_ciphertext = db.Column(Text, nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment")


class User(UserMixin, db.Model):
    """Compte utilisateur, rôles RBAC, périmètre d'établissement et sécurité (§2, §6, §8, §17)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'DIRECTEUR', 'ENSEIGNANT', 'CONSULTATION')",
            name="ck_users_role",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    username = db.Column(String(64), unique=True, nullable=False, index=True)
    full_name = db.Column(String(150), nullable=False)
    password_hash = db.Column(String(255), nullable=False)
    role = db.Column(String(20), nullable=False, default=ROLE_ENSEIGNANT)
    primary_role_code = db.Column(String(50), nullable=True, index=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="SET NULL"),
        nullable=True,
        default=1,
        index=True,
    )
    is_active = db.Column(Boolean, nullable=False, default=True)
    suspended_until = db.Column(DateTime, nullable=True)
    suspension_reason = db.Column(String(255), nullable=True)
    must_change_password = db.Column(Boolean, nullable=False, default=False)
    auth_version = db.Column(Integer, nullable=False, default=1, server_default="1")
    failed_login_count = db.Column(Integer, nullable=False, default=0)
    locked_until = db.Column(DateTime, nullable=True)
    last_login_at = db.Column(DateTime, nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment", foreign_keys=[establishment_id])
    class_assignments = db.relationship(
        "TeacherClassAssignment",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    user_roles = db.relationship(
        "UserRole",
        foreign_keys="UserRole.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    permission_overrides = db.relationship(
        "UserPermissionOverride",
        foreign_keys="UserPermissionOverride.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    extra_establishments = db.relationship(
        "UserEstablishmentScope",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    parent_links = db.relationship(
        "ParentStudentLink",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    @validates("role")
    def _validate_and_sync_legacy_role(self, _key: str, value: str) -> str:
        code = (value or ROLE_ENSEIGNANT).strip().upper()
        self.primary_role_code = code
        if code in (ROLE_ADMIN, ROLE_SUPER_ADMIN, ROLE_ADMIN_ETAB):
            return ROLE_ADMIN
        if code == ROLE_DIRECTEUR:
            return ROLE_DIRECTEUR
        if code == ROLE_ENSEIGNANT:
            return ROLE_ENSEIGNANT
        return ROLE_CONSULTATION

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="scrypt")
        self.auth_version = (self.auth_version or 0) + 1

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def is_locked(self, now: datetime | None = None) -> bool:
        ref = now or utcnow_naive()
        return bool(self.locked_until and self.locked_until > ref)

    def is_suspended(self, now: datetime | None = None) -> bool:
        ref = now or utcnow_naive()
        return bool(self.suspended_until and self.suspended_until > ref)

    @property
    def assigned_cycles(self) -> list[str]:
        """Cycles déduits des classes affectées; une personne peut couvrir plusieurs cycles."""
        cycles = set()
        for assignment in self.class_assignments:
            if not assignment.academic_class:
                continue
            cycle_name = (assignment.academic_class.cycle_name or "").strip()
            if cycle_name:
                cycles.add(cycle_name)
        return sorted(cycles, key=str.casefold)

    @property
    def active_roles(self) -> list["Role"]:
        return [ur.role for ur in self.user_roles if ur.role and ur.role.is_active]

    @property
    def active_role_codes(self) -> set[str]:
        return set(self.effective_role_codes)

    @property
    def establishment_scopes(self) -> list["UserEstablishmentScope"]:
        return list(self.extra_establishments)

    @property
    def effective_role_codes(self) -> list[str]:
        if self.user_roles:
            codes = [ur.role.code for ur in self.user_roles if ur.role and ur.role.is_active]
            return codes
        fallback = (self.primary_role_code or self.role or "").strip().upper()
        if fallback == ROLE_ADMIN:
            return [ROLE_SUPER_ADMIN]
        return [fallback] if fallback else []

    def has_role(self, *roles: str) -> bool:
        wanted = {r.strip().upper() for r in roles}
        if ROLE_ADMIN in wanted:
            wanted.update({ROLE_SUPER_ADMIN, ROLE_ADMIN_ETAB})
        current = set(self.effective_role_codes)
        if self.role:
            current.add(self.role.upper())
        if self.primary_role_code:
            current.add(self.primary_role_code.upper())
        return bool(current & wanted)

    @property
    def role_label(self) -> str:
        if self.user_roles:
            active_names = [ur.role.name for ur in self.user_roles if ur.role and ur.role.is_active]
            if active_names:
                return ", ".join(active_names)
            inactive_names = [f"{ur.role.name} (inactif)" for ur in self.user_roles if ur.role]
            if inactive_names:
                return ", ".join(inactive_names)
        code = (self.primary_role_code or self.role or "").upper()
        return ROLE_LABELS.get(code, code)


class EstablishmentSettings(db.Model):
    """Paramètres généraux de l'établissement (singleton id=1, §3.1 et §14 CdC)."""

    __tablename__ = "establishment_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_establishment_singleton"),
        CheckConstraint("session_timeout_minutes >= 5", name="ck_establishment_timeout_min"),
        CheckConstraint("backup_retention_count >= 1", name="ck_establishment_backup_retention"),
    )

    id = db.Column(Integer, primary_key=True, default=1)
    country = db.Column(String(100), nullable=False, default="Burkina Faso")
    motto = db.Column(
        String(200),
        nullable=False,
        default="La Patrie ou la Mort, nous Vaincrons",
    )
    establishment_motto = db.Column(String(200), nullable=False, default="")
    educational_cycles_json = db.Column(Text, nullable=False, default="[]")
    custom_cycles_json = db.Column(Text, nullable=False, default="[]")
    selected_custom_cycles_json = db.Column(Text, nullable=False, default="[]")
    cycle_directors_json = db.Column(Text, nullable=False, default="{}")
    ceb = db.Column(String(150), nullable=False, default="")
    school_name = db.Column(String(200), nullable=False, default="")
    school_code = db.Column(String(50), nullable=True)
    logo_filename = db.Column(String(255), nullable=True)
    address = db.Column(String(255), nullable=True)
    locality = db.Column(String(120), nullable=True)
    phone = db.Column(String(60), nullable=True)
    email = db.Column(String(120), nullable=True)
    active_school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="SET NULL"),
        nullable=True,
    )
    session_timeout_minutes = db.Column(Integer, nullable=False, default=30)
    auto_backup_enabled = db.Column(Boolean, nullable=False, default=True)
    auto_backup_interval_hours = db.Column(Integer, nullable=False, default=24)
    backup_directory = db.Column(String(500), nullable=True)
    backup_retention_count = db.Column(Integer, nullable=False, default=15)
    last_auto_backup_at = db.Column(DateTime, nullable=True)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    active_school_year = db.relationship("SchoolYear", foreign_keys=[active_school_year_id])

    @classmethod
    def get_singleton(cls) -> "EstablishmentSettings":
        instance = db.session.get(cls, 1)
        if instance is None:
            instance = cls(id=1)
            db.session.add(instance)
            db.session.commit()
        return instance


class EducationalCycle(db.Model):
    """Cycle d'enseignement normalisé et propre à un établissement."""

    __tablename__ = "educational_cycles"
    __table_args__ = (UniqueConstraint("establishment_id", "name", name="uq_educational_cycle_establishment_name"),)

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(80), nullable=False)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment")
    levels = db.relationship("EducationalLevel", back_populates="cycle", cascade="all, delete-orphan", order_by="EducationalLevel.name")
    classes = db.relationship("AcademicClass", back_populates="educational_cycle")
    subjects = db.relationship("Subject", back_populates="educational_cycle")
    titular_links = db.relationship("TitulaireCycle", back_populates="cycle", cascade="all, delete-orphan")
    director = db.relationship("CycleDirector", back_populates="cycle", uselist=False, cascade="all, delete-orphan")


class EducationalLevel(db.Model):
    """Niveau pédagogique rattaché à un cycle d'enseignement."""

    __tablename__ = "educational_levels"
    __table_args__ = (UniqueConstraint("cycle_id", "name", name="uq_educational_level_cycle_name"),)

    id = db.Column(Integer, primary_key=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(80), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    cycle = db.relationship("EducationalCycle", back_populates="levels")
    subjects = db.relationship("Subject", back_populates="educational_level")


class CycleDirector(db.Model):
    """Responsable d'établissement désigné pour un cycle."""

    __tablename__ = "cycle_directors"

    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), primary_key=True)
    title = db.Column(String(100), nullable=False)
    full_name = db.Column(String(150), nullable=False)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    cycle = db.relationship("EducationalCycle", back_populates="director")


class Titulaire(db.Model):
    """Titulaire identifié, avec son sexe et les cycles d'enseignement auxquels il est lié."""

    __tablename__ = "titulars"
    __table_args__ = (
        CheckConstraint("sex IN ('H', 'F')", name="ck_titulars_sex"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name = db.Column(String(150), nullable=False)
    sex = db.Column(String(1), nullable=False)
    cycle_names_json = db.Column(Text, nullable=False, default="[]")
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    establishment = db.relationship("Establishment")
    cycle_links = db.relationship("TitulaireCycle", back_populates="titulaire", cascade="all, delete-orphan")

    @property
    def cycles(self) -> list[EducationalCycle]:
        return [link.cycle for link in self.cycle_links if link.cycle is not None]


class TitulaireCycle(db.Model):
    """Association relationnelle N–N entre titulaires et cycles."""

    __tablename__ = "titulaire_cycles"
    __table_args__ = (UniqueConstraint("titulaire_id", "cycle_id", name="uq_titulaire_cycle"),)

    id = db.Column(Integer, primary_key=True)
    titulaire_id = db.Column(Integer, ForeignKey("titulars.id", ondelete="CASCADE"), nullable=False, index=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="CASCADE"), nullable=False, index=True)

    titulaire = db.relationship("Titulaire", back_populates="cycle_links")
    cycle = db.relationship("EducationalCycle", back_populates="titular_links")


class SchoolYear(db.Model):
    """Année scolaire (§4.1 CdC)."""

    __tablename__ = "school_years"
    __table_args__ = (
        CheckConstraint(
            "status IN ('BROUILLON', 'OUVERTE', 'CLOTUREE')",
            name="ck_school_years_status",
        ),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR start_date <= end_date",
            name="ck_school_years_dates",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    label = db.Column(String(32), unique=True, nullable=False)
    start_date = db.Column(Date, nullable=True)
    end_date = db.Column(Date, nullable=True)
    age_reference_date = db.Column(Date, nullable=False)
    status = db.Column(String(20), nullable=False, default=STATUS_OUVERTE)
    default_director_name = db.Column(String(150), nullable=True)
    default_director_title = db.Column(String(100), nullable=False, default="Le Directeur")
    closed_at = db.Column(DateTime, nullable=True)
    closed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    classes = db.relationship(
        "AcademicClass",
        back_populates="school_year",
        order_by="AcademicClass.display_order, AcademicClass.name",
    )
    periods = db.relationship(
        "EvaluationPeriod",
        back_populates="school_year",
        order_by="EvaluationPeriod.display_order",
    )
    policies = db.relationship(
        "CalculationPolicy",
        back_populates="school_year",
        cascade="all, delete-orphan",
    )

    @property
    def is_closed(self) -> bool:
        return self.status == STATUS_CLOTUREE


class AcademicClass(db.Model):
    """Classe rattachée à une année scolaire avec historisation direction/titulaire (§3.2, §4.2 CdC)."""

    __tablename__ = "academic_classes"
    __table_args__ = (
        UniqueConstraint("school_year_id", "name", name="uq_academic_class_year_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(60), nullable=False)
    cycle_name = db.Column(String(80), nullable=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="RESTRICT"), nullable=True, index=True)
    level_label = db.Column(String(30), nullable=True)
    director_name = db.Column(String(150), nullable=False)
    director_title = db.Column(String(100), nullable=False, default="Le Directeur")
    titulaire_name = db.Column(String(150), nullable=False)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="classes")
    educational_cycle = db.relationship("EducationalCycle", back_populates="classes")
    subjects = db.relationship(
        "Subject",
        back_populates="academic_class",
        order_by="Subject.display_order, Subject.name",
    )
    enrollments = db.relationship(
        "ClassEnrollment",
        back_populates="academic_class",
        order_by="ClassEnrollment.roll_number",
    )
    teacher_assignments = db.relationship(
        "TeacherClassAssignment",
        back_populates="academic_class",
        cascade="all, delete-orphan",
    )
    timetable_entries = db.relationship("TimetableEntry", back_populates="academic_class")
    policy_override = db.relationship(
        "CalculationPolicy",
        back_populates="academic_class",
        uselist=False,
    )


class TeacherClassAssignment(db.Model):
    """Affectation d'un compte enseignant à une classe donnée (§2 CdC)."""

    __tablename__ = "teacher_class_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "class_id", name="uq_teacher_class_assignment"),
    )

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    can_edit_grades = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    user = db.relationship("User", back_populates="class_assignments")
    academic_class = db.relationship("AcademicClass", back_populates="teacher_assignments")


class TimetableEntry(db.Model):
    """Cours et activités hebdomadaires planifiés pour une classe."""

    __tablename__ = "timetable_entries"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 5", name="ck_timetable_weekday"),
        CheckConstraint("start_time < end_time", name="ck_timetable_time_order"),
        Index("ix_timetable_year_class_day", "school_year_id", "class_id", "weekday", "start_time"),
        Index("ix_timetable_year_teacher_day", "school_year_id", "teacher_id", "weekday", "start_time"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="RESTRICT"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True)
    teacher_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    weekday = db.Column(Integer, nullable=False)
    start_time = db.Column(Time, nullable=False)
    end_time = db.Column(Time, nullable=False)
    activity = db.Column(String(120), nullable=False)
    room = db.Column(String(80), nullable=False, default="")
    notes = db.Column(String(240), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear")
    academic_class = db.relationship("AcademicClass", back_populates="timetable_entries")
    subject = db.relationship("Subject")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class MultigradePlan(db.Model):
    """Planning journalier de rotations pour plusieurs classes/niveaux réunis."""

    __tablename__ = "multigrade_plans"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="RESTRICT"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    title = db.Column(String(140), nullable=False)
    plan_date = db.Column(Date, nullable=False, index=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear")
    creator = db.relationship("User")
    class_links = db.relationship("MultigradePlanClass", back_populates="plan", cascade="all, delete-orphan", order_by="MultigradePlanClass.display_order")
    sessions = db.relationship("MultigradePlanSession", back_populates="plan", cascade="all, delete-orphan", order_by="MultigradePlanSession.display_order")


class MultigradePlanClass(db.Model):
    """Niveau/classe participant au plan multigrade."""

    __tablename__ = "multigrade_plan_classes"
    __table_args__ = (UniqueConstraint("plan_id", "class_id", name="uq_multigrade_plan_class"),)

    id = db.Column(Integer, primary_key=True)
    plan_id = db.Column(Integer, ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    display_order = db.Column(Integer, nullable=False, default=1)

    plan = db.relationship("MultigradePlan", back_populates="class_links")
    academic_class = db.relationship("AcademicClass")


class MultigradePlanSession(db.Model):
    """Bloc horaire commun, avec temps guidé par l'enseignant et activités différenciées."""

    __tablename__ = "multigrade_plan_sessions"
    __table_args__ = (
        UniqueConstraint("plan_id", "display_order", name="uq_multigrade_session_order"),
        CheckConstraint("start_time < end_time", name="ck_multigrade_session_time_order"),
    )

    id = db.Column(Integer, primary_key=True)
    plan_id = db.Column(Integer, ForeignKey("multigrade_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    display_order = db.Column(Integer, nullable=False)
    start_time = db.Column(String(5), nullable=False)
    end_time = db.Column(String(5), nullable=False)
    subject = db.Column(String(100), nullable=False)
    shared_activity = db.Column(Text, nullable=True)
    teacher_focus_class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="SET NULL"), nullable=True)
    teacher_activity = db.Column(Text, nullable=True)

    plan = db.relationship("MultigradePlan", back_populates="sessions")
    teacher_focus_class = db.relationship("AcademicClass")
    group_activities = db.relationship("MultigradeGroupActivity", back_populates="session", cascade="all, delete-orphan", order_by="MultigradeGroupActivity.id")


class MultigradeGroupActivity(db.Model):
    """Tâche adaptée à une classe pendant un bloc multigrade."""

    __tablename__ = "multigrade_group_activities"
    __table_args__ = (UniqueConstraint("session_id", "class_id", name="uq_multigrade_activity_group"),)

    id = db.Column(Integer, primary_key=True)
    session_id = db.Column(Integer, ForeignKey("multigrade_plan_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    activity = db.Column(Text, nullable=False)

    session = db.relationship("MultigradePlanSession", back_populates="group_activities")
    academic_class = db.relationship("AcademicClass")


class EvaluationPeriod(db.Model):
    """Période d'évaluation configurable (§4.3 CdC)."""

    __tablename__ = "evaluation_periods"
    __table_args__ = (
        UniqueConstraint("school_year_id", "name", name="uq_period_year_name"),
        UniqueConstraint("school_year_id", "display_order", name="uq_period_year_order"),
        CheckConstraint(
            "status IN ('BROUILLON', 'OUVERTE', 'CLOTUREE')",
            name="ck_periods_status",
        ),
        CheckConstraint("annual_weight > 0", name="ck_periods_weight_positive"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR start_date <= end_date",
            name="ck_periods_dates",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(100), nullable=False)
    short_code = db.Column(String(20), nullable=False)
    display_order = db.Column(Integer, nullable=False)
    annual_weight = db.Column(Numeric(8, 3), nullable=False, default=Decimal("1.000"))
    start_date = db.Column(Date, nullable=True)
    end_date = db.Column(Date, nullable=True)
    status = db.Column(String(20), nullable=False, default=STATUS_BROUILLON)
    closed_at = db.Column(DateTime, nullable=True)
    closed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="periods")

    @property
    def is_open_for_entry(self) -> bool:
        return self.status == STATUS_OUVERTE and not self.school_year.is_closed


class CalculationPolicy(db.Model):
    """Politique de calcul et d'arrondi rattachée à une année, un cycle ou une classe (§9.3 CdC)."""

    __tablename__ = "calculation_policies"
    __table_args__ = (
        UniqueConstraint("school_year_id", "class_id", name="uq_policy_year_class"),
        UniqueConstraint("school_year_id", "cycle_id", name="uq_policy_year_cycle"),
        CheckConstraint("general_average_scale > 0", name="ck_policy_scale_positive"),
        CheckConstraint("decimal_places >= 0 AND decimal_places <= 4", name="ck_policy_decimals"),
        CheckConstraint(
            "rounding_mode IN ('ROUND_HALF_UP', 'ROUND_HALF_EVEN', 'ROUND_DOWN')",
            name="ck_policy_rounding",
        ),
        CheckConstraint(
            "absence_policy IN ('ZERO', 'NEUTRALIZE', 'UNRANKED')",
            name="ck_policy_absence",
        ),
        CheckConstraint(
            "tie_breaking_mode IN ('COMPETITION', 'DENSE')",
            name="ck_policy_tie_breaking",
        ),
        CheckConstraint(
            "annual_average_mode IN ('SIMPLE', 'WEIGHTED')",
            name="ck_policy_annual_mode",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    cycle_id = db.Column(
        Integer,
        ForeignKey("educational_cycles.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    general_average_scale = db.Column(Numeric(8, 2), nullable=False)
    decimal_places = db.Column(Integer, nullable=False, default=2)
    rounding_mode = db.Column(String(25), nullable=False, default=ROUNDING_HALF_UP)
    absence_policy = db.Column(String(25), nullable=False, default=ABSENCE_ZERO)
    tie_breaking_mode = db.Column(String(25), nullable=False, default=TIE_COMPETITION)
    annual_average_mode = db.Column(String(25), nullable=False, default=ANNUAL_SIMPLE)
    annual_require_all_periods = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    school_year = db.relationship("SchoolYear", back_populates="policies")
    academic_class = db.relationship("AcademicClass", back_populates="policy_override")
    educational_cycle = db.relationship("EducationalCycle")
    scale_items = db.relationship(
        "GradingScaleItem",
        back_populates="policy",
        cascade="all, delete-orphan",
        order_by="GradingScaleItem.display_order, GradingScaleItem.min_score",
    )


class GradingScaleItem(db.Model):
    """Intervalle de la grille des appréciations (§6 CdC)."""

    __tablename__ = "grading_scale_items"
    __table_args__ = (
        CheckConstraint("min_score >= 0 AND max_score > min_score", name="ck_scale_bounds"),
    )

    id = db.Column(Integer, primary_key=True)
    policy_id = db.Column(
        Integer,
        ForeignKey("calculation_policies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    min_score = db.Column(Numeric(8, 3), nullable=False)
    max_score = db.Column(Numeric(8, 3), nullable=False)
    appreciation = db.Column(String(100), nullable=False)
    is_last_interval = db.Column(Boolean, nullable=False, default=False)
    display_order = db.Column(Integer, nullable=False, default=1)

    policy = db.relationship("CalculationPolicy", back_populates="scale_items")


class Subject(db.Model):
    """Matière ou élément d'évaluation configuré pour une classe (§5 CdC)."""

    __tablename__ = "subjects"
    __table_args__ = (
        UniqueConstraint("class_id", "name", name="uq_subject_class_name"),
        CheckConstraint("coefficient > 0", name="ck_subject_coef_positive"),
        CheckConstraint("min_score >= 0", name="ck_subject_min_non_negative"),
        CheckConstraint("max_score > min_score", name="ck_subject_max_gt_min"),
        CheckConstraint("reference_scale > 0", name="ck_subject_scale_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = db.Column(String(120), nullable=False)
    short_label = db.Column(String(30), nullable=True)
    cycle_name = db.Column(String(80), nullable=True)
    cycle_id = db.Column(Integer, ForeignKey("educational_cycles.id", ondelete="RESTRICT"), nullable=True, index=True)
    level_label = db.Column(String(80), nullable=True)
    level_id = db.Column(Integer, ForeignKey("educational_levels.id", ondelete="RESTRICT"), nullable=True, index=True)
    teacher_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    titulaire_id = db.Column(Integer, ForeignKey("titulars.id", ondelete="SET NULL"), nullable=True, index=True)
    coefficient = db.Column(Numeric(8, 3), nullable=False, default=Decimal("1.000"))
    min_score = db.Column(Numeric(8, 3), nullable=False, default=Decimal("0.000"))
    max_score = db.Column(Numeric(8, 3), nullable=False)
    reference_scale = db.Column(Numeric(8, 3), nullable=False)
    include_in_average = db.Column(Boolean, nullable=False, default=True)
    allow_exemption = db.Column(Boolean, nullable=False, default=True)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass", back_populates="subjects")
    educational_cycle = db.relationship("EducationalCycle", back_populates="subjects")
    educational_level = db.relationship("EducationalLevel", back_populates="subjects")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    titulaire = db.relationship("Titulaire", foreign_keys=[titulaire_id])


class CurriculumCoverageEntry(db.Model):
    """Suivi local des notions abordées pour une matière et une classe."""

    __tablename__ = "curriculum_coverage_entries"
    __table_args__ = (
        UniqueConstraint("class_id", "subject_id", "topic", name="uq_curriculum_coverage_topic"),
        CheckConstraint(
            "status IN ('NOT_TAUGHT', 'COVERED', 'TO_REVIEW')",
            name="ck_curriculum_coverage_status",
        ),
        Index("ix_curriculum_coverage_class_subject", "class_id", "subject_id"),
    )

    id = db.Column(Integer, primary_key=True)
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject_id = db.Column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    topic = db.Column(String(160), nullable=False)
    status = db.Column(String(20), nullable=False, default="NOT_TAUGHT")
    last_taught_on = db.Column(Date, nullable=True)
    note = db.Column(String(240), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    updated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass")
    subject = db.relationship("Subject")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])


class PedagogicalVisit(db.Model):
    """Carnet partagé de visites d'accompagnement, sans données nominatives d'élèves."""

    __tablename__ = "pedagogical_visits"
    __table_args__ = (
        CheckConstraint(
            "follow_up_status IN ('TO_FOLLOW', 'IN_PROGRESS', 'COMPLETED')",
            name="ck_pedagogical_visit_follow_up_status",
        ),
        Index("ix_pedagogical_visit_class_date", "class_id", "visit_date"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer, ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    class_id = db.Column(
        Integer, ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    visit_date = db.Column(Date, nullable=False, index=True)
    purpose = db.Column(String(160), nullable=False)
    discussion = db.Column(Text, nullable=False)
    agreed_actions = db.Column(Text, nullable=False)
    follow_up_date = db.Column(Date, nullable=True)
    follow_up_status = db.Column(String(20), nullable=False, default="TO_FOLLOW")
    follow_up_note = db.Column(String(1500), nullable=False, default="")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    updated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    academic_class = db.relationship("AcademicClass")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])


class PedagogicalResource(db.Model):
    """Fichier pédagogique hors ligne, partagé au sein d'un établissement."""

    __tablename__ = "pedagogical_resources"
    __table_args__ = (
        Index("ix_pedagogical_resource_establishment_level", "establishment_id", "educational_level"),
        Index("ix_pedagogical_resource_establishment_subject", "establishment_id", "subject"),
        UniqueConstraint("storage_key", name="uq_pedagogical_resources_storage_key"),
        UniqueConstraint(
            "establishment_id", "sha256", "title",
            name="uq_pedagogical_resource_content_title",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(String(160), nullable=False)
    description = db.Column(String(500), nullable=False, default="")
    educational_level = db.Column(String(80), nullable=False)
    subject = db.Column(String(100), nullable=False)
    notion = db.Column(String(160), nullable=False, default="")
    storage_key = db.Column(String(64), nullable=False)
    original_filename = db.Column(String(255), nullable=False)
    file_extension = db.Column(String(10), nullable=False)
    media_type = db.Column(String(120), nullable=False)
    file_size = db.Column(Integer, nullable=False)
    sha256 = db.Column(String(64), nullable=False, index=True)
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    establishment = db.relationship("Establishment")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class Student(db.Model):
    """Identité permanente d'un élève conservée sur plusieurs années scolaires (§7 CdC)."""

    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("sex IN ('M', 'F')", name="ck_student_sex"),
        Index("idx_students_identity", "last_name", "first_names", "birth_date"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="RESTRICT"),
        nullable=True,
        default=1,
        index=True,
    )
    unique_code = db.Column(String(40), unique=True, nullable=False, index=True)
    last_name = db.Column(String(100), nullable=False)
    first_names = db.Column(String(150), nullable=False)
    sex = db.Column(String(1), nullable=False)
    birth_date = db.Column(Date, nullable=False)
    birth_place = db.Column(String(120), nullable=True)
    father_name = db.Column(String(150), nullable=True)
    mother_name = db.Column(String(150), nullable=True)
    emergency_contact_name = db.Column(String(150), nullable=True)
    emergency_contact_phone = db.Column(String(40), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollments = db.relationship(
        "ClassEnrollment",
        back_populates="student",
        order_by="ClassEnrollment.created_at.desc()",
    )

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_names}".strip()

    def age_at(self, ref_date: date) -> int:
        """Calcule l'âge exact en années révolues à `ref_date` (§7.1 CdC)."""
        before_birthday = (ref_date.month, ref_date.day) < (
            self.birth_date.month,
            self.birth_date.day,
        )
        return ref_date.year - self.birth_date.year - (1 if before_birthday else 0)


class ClassEnrollment(db.Model):
    """Inscription d'un élève dans une classe pour une année donnée (§7, §7.1 CdC)."""

    __tablename__ = "class_enrollments"
    __table_args__ = (
        UniqueConstraint("class_id", "student_id", name="uq_enrollment_class_student"),
        UniqueConstraint("student_id", "school_year_id", name="uq_enrollment_student_school_year"),
        CheckConstraint("roll_number > 0", name="ck_enrollment_roll_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    student_id = db.Column(
        Integer,
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    class_id = db.Column(
        Integer,
        ForeignKey("academic_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    school_year_id = db.Column(
        Integer,
        ForeignKey("school_years.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    roll_number = db.Column(Integer, nullable=False)
    schooling_status = db.Column(String(120), nullable=True)
    repeated_class_detail = db.Column(String(150), nullable=True)
    observations = db.Column(Text, nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True)
    deactivated_at = db.Column(DateTime, nullable=True)
    deactivation_reason = db.Column(String(200), nullable=True)
    annual_decision = db.Column(String(40), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    student = db.relationship("Student", back_populates="enrollments")
    academic_class = db.relationship("AcademicClass", back_populates="enrollments")
    school_year = db.relationship("SchoolYear")
    grades = db.relationship("Grade", back_populates="enrollment")
    period_observations = db.relationship(
        "StudentPeriodObservation",
        back_populates="enrollment",
        cascade="all, delete-orphan",
    )
    student_status_links = db.relationship(
        "EnrollmentStudentStatus",
        back_populates="enrollment",
        cascade="all, delete-orphan",
        order_by="EnrollmentStudentStatus.id",
    )

    @property
    def student_statuses(self):
        return [link.status for link in self.student_status_links]


@event.listens_for(ClassEnrollment, "before_insert")
def _populate_enrollment_school_year(_mapper, connection, enrollment):
    """Keep the year key denormalized for a database-enforced one-enrollment-per-year rule."""
    if enrollment.school_year_id is None and enrollment.class_id is not None:
        enrollment.school_year_id = connection.execute(
            select(AcademicClass.school_year_id).where(AcademicClass.id == enrollment.class_id)
        ).scalar_one_or_none()


class StudentStatus(db.Model):
    """Statut personnalisable d'élève, configurable par établissement."""

    __tablename__ = "student_statuses"
    __table_args__ = (
        UniqueConstraint("establishment_id", "label", name="uq_student_status_est_label"),
        CheckConstraint("display_order > 0", name="ck_student_status_order_positive"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(String(60), nullable=False)
    display_order = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    is_schooling_mandatory = db.Column(Boolean, nullable=False, default=False, server_default="0")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment_links = db.relationship("EnrollmentStudentStatus", back_populates="status")


class EnrollmentStudentStatus(db.Model):
    """Association multi-statut entre une inscription scolaire et un statut."""

    __tablename__ = "enrollment_student_statuses"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "status_id", name="uq_enrollment_student_status"),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="CASCADE"), nullable=False, index=True)
    status_id = db.Column(Integer, ForeignKey("student_statuses.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="student_status_links")
    status = db.relationship("StudentStatus", back_populates="enrollment_links")


class Grade(db.Model):
    """Note d'un élève pour une période et une matière (§8, §8.3 CdC)."""

    __tablename__ = "grades"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "period_id", "subject_id", name="uq_grade_cell"),
        CheckConstraint(
            "status IN ('NON_SAISIE', 'NUMERIQUE', 'ABSENT', 'DISPENSE')",
            name="ck_grade_status",
        ),
        CheckConstraint(
            "(status = 'NUMERIQUE' AND numeric_value IS NOT NULL) OR "
            "(status IN ('NON_SAISIE', 'ABSENT', 'DISPENSE') AND numeric_value IS NULL)",
            name="ck_grade_value_consistency",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    period_id = db.Column(
        Integer,
        ForeignKey("evaluation_periods.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject_id = db.Column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status = db.Column(String(15), nullable=False, default=GRADE_NON_SAISIE)
    numeric_value = db.Column(Numeric(8, 3), nullable=True)
    comment = db.Column(String(255), nullable=True)
    version = db.Column(Integer, nullable=False, default=1)
    entered_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="grades")
    period = db.relationship("EvaluationPeriod")
    subject = db.relationship("Subject")
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])
    histories = db.relationship(
        "GradeHistory",
        back_populates="grade",
        cascade="all, delete-orphan",
        order_by="GradeHistory.changed_at.desc()",
    )


class GradeHistory(db.Model):
    """Historique horodaté des saisies et corrections de notes (§8.2 CdC)."""

    __tablename__ = "grade_histories"

    id = db.Column(Integer, primary_key=True)
    grade_id = db.Column(Integer, ForeignKey("grades.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, nullable=False, index=True)
    period_id = db.Column(Integer, nullable=False, index=True)
    subject_id = db.Column(Integer, nullable=False, index=True)
    old_status = db.Column(String(15), nullable=True)
    old_value = db.Column(Numeric(8, 3), nullable=True)
    new_status = db.Column(String(15), nullable=False)
    new_value = db.Column(Numeric(8, 3), nullable=True)
    changed_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    changed_by_username = db.Column(String(64), nullable=False)
    changed_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    grade = db.relationship("Grade", back_populates="histories")


class PaperAssessment(db.Model):
    """Évaluation papier à choix multiples préparée pour saisie assistée par photo."""

    __tablename__ = "paper_assessments"
    __table_args__ = (
        CheckConstraint("question_count BETWEEN 5 AND 30", name="ck_paper_assessment_question_count"),
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_paper_assessment_status"),
        Index("ix_paper_assessment_establishment_created", "establishment_id", "created_at"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = db.Column(Integer, ForeignKey("academic_classes.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id = db.Column(Integer, ForeignKey("evaluation_periods.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True)
    title = db.Column(String(120), nullable=False)
    question_count = db.Column(Integer, nullable=False)
    answer_key_json = db.Column(Text, nullable=False)
    status = db.Column(String(12), nullable=False, default="OPEN")
    created_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    establishment = db.relationship("Establishment")
    academic_class = db.relationship("AcademicClass")
    period = db.relationship("EvaluationPeriod")
    subject = db.relationship("Subject")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    sheets = db.relationship("PaperAssessmentSheet", back_populates="assessment", cascade="all, delete-orphan")


class PaperAssessmentSheet(db.Model):
    """Copie nominative à QR opaque et résultat photo soumis à validation humaine."""

    __tablename__ = "paper_assessment_sheets"
    __table_args__ = (
        UniqueConstraint("assessment_id", "enrollment_id", name="uq_paper_sheet_assessment_enrollment"),
        UniqueConstraint("token", name="uq_paper_sheet_token"),
        CheckConstraint("status IN ('READY', 'TO_REVIEW', 'CONFIRMED')", name="ck_paper_sheet_status"),
        Index("ix_paper_sheet_enrollment", "enrollment_id"),
    )

    id = db.Column(Integer, primary_key=True)
    assessment_id = db.Column(Integer, ForeignKey("paper_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="CASCADE"), nullable=False)
    token = db.Column(String(32), nullable=False)
    detected_answers_json = db.Column(Text, nullable=True)
    reviewed_answers_json = db.Column(Text, nullable=True)
    confidence_json = db.Column(Text, nullable=True)
    status = db.Column(String(16), nullable=False, default="READY")
    scanned_at = db.Column(DateTime, nullable=True)
    confirmed_at = db.Column(DateTime, nullable=True)
    confirmed_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    assessment = db.relationship("PaperAssessment", back_populates="sheets")
    enrollment = db.relationship("ClassEnrollment")
    confirmed_by = db.relationship("User", foreign_keys=[confirmed_by_id])


class StudentPeriodObservation(db.Model):
    """Observations du titulaire et du directeur sur bulletin périodique ou annuel (§12 CdC)."""

    __tablename__ = "student_period_observations"
    __table_args__ = (
        CheckConstraint("scope IN ('PERIODE', 'ANNUEL')", name="ck_obs_scope"),
        UniqueConstraint("enrollment_id", "period_id", "scope", name="uq_student_obs"),
    )

    id = db.Column(Integer, primary_key=True)
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_id = db.Column(
        Integer,
        ForeignKey("evaluation_periods.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    scope = db.Column(String(15), nullable=False, default="PERIODE")
    teacher_observation = db.Column(Text, nullable=True)
    director_observation = db.Column(Text, nullable=True)
    honors_mention = db.Column(String(100), nullable=True)
    updated_by_id = db.Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment", back_populates="period_observations")
    period = db.relationship("EvaluationPeriod")


class AuditLog(db.Model):
    """Journal de sécurité et des opérations sensibles (§9 RBAC & §17 CdC)."""

    __tablename__ = "audit_logs"

    id = db.Column(Integer, primary_key=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive, index=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="SET NULL"),
        nullable=True,
        default=1,
        index=True,
    )
    user_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    username_snapshot = db.Column(String(64), nullable=False, default="système")
    role_snapshot = db.Column(String(120), nullable=True)
    ip_address = db.Column(String(64), nullable=True)
    module = db.Column(String(60), nullable=True, default="system", index=True)
    action = db.Column(String(60), nullable=False, index=True)
    status = db.Column(String(20), nullable=True, default="SUCCESS", index=True)
    target_type = db.Column(String(60), nullable=True)
    target_id = db.Column(String(60), nullable=True)
    summary = db.Column(String(300), nullable=False)
    details_json = db.Column(Text, nullable=True)


class StudentAbsenceRecord(db.Model):
    """Suivi des absences, retards et discipline d'un élève (§3.7, §4 RBAC)."""

    __tablename__ = "student_absence_records"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        default=1,
        index=True,
    )
    enrollment_id = db.Column(
        Integer,
        ForeignKey("class_enrollments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_date = db.Column(Date, nullable=False, index=True)
    event_type = db.Column(String(30), nullable=False, default="ABSENCE")
    subject_id = db.Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True)
    start_time = db.Column(Time, nullable=True)
    end_time = db.Column(Time, nullable=True)
    justified = db.Column(Boolean, nullable=False, default=False)
    notes = db.Column(String(255), nullable=True)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    subject = db.relationship("Subject")


class AccountingEntry(db.Model):
    """Écriture comptable d'établissement : frais scolaires, paiements, dépenses (§3.6, §4 RBAC)."""

    __tablename__ = "accounting_entries"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(
        Integer,
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
        default=1,
        index=True,
    )
    entry_date = db.Column(Date, nullable=False, index=True)
    entry_type = db.Column(String(30), nullable=False, default="PAIEMENT")
    reference = db.Column(String(60), nullable=False)
    label = db.Column(String(200), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    is_validated = db.Column(Boolean, nullable=False, default=False)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)


class FinanceCategory(db.Model):
    """Catégorie configurable de frais et paiements d'un établissement."""

    __tablename__ = "finance_categories"
    __table_args__ = (
        UniqueConstraint("establishment_id", "name", name="uq_finance_category_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(String(100), nullable=False)
    is_schooling = db.Column(Boolean, nullable=False, default=False, server_default="0")
    is_active = db.Column(Boolean, nullable=False, default=True, server_default="1")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    schedules = db.relationship("FeeSchedule", back_populates="category")
    level_totals = db.relationship("FeeCategoryTotal", back_populates="category")


class FeeCategoryTotal(db.Model):
    """Montant total d'une catégorie pour un niveau et une année scolaire."""

    __tablename__ = "fee_category_totals"
    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_fee_category_total_positive"),
        UniqueConstraint(
            "establishment_id", "school_year_id", "category_id", "academic_level",
            name="uq_fee_category_total_scope",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = db.Column(Integer, ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    # « * » désigne une configuration applicable à tous les niveaux.
    academic_level = db.Column(String(80), nullable=False, default="*", server_default="*")
    total_amount = db.Column(Numeric(12, 2), nullable=False)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    category = db.relationship("FinanceCategory", back_populates="level_totals")
    school_year = db.relationship("SchoolYear")


class FeeSchedule(db.Model):
    """Rubrique de frais applicable à un niveau ou à tous les niveaux pour une année."""

    __tablename__ = "fee_schedules"
    __table_args__ = (
        CheckConstraint("amount_due > 0", name="ck_fee_schedule_amount_positive"),
        UniqueConstraint("establishment_id", "school_year_id", "category_id", "name", "academic_level", name="uq_fee_schedule_scope_name"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    school_year_id = db.Column(Integer, ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = db.Column(Integer, ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    name = db.Column(String(120), nullable=False)
    academic_level = db.Column(String(80), nullable=True, index=True)
    amount_due = db.Column(Numeric(12, 2), nullable=False)
    due_date = db.Column(Date, nullable=True)
    is_active = db.Column(Boolean, nullable=False, default=True, server_default="1")
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    category = db.relationship("FinanceCategory", back_populates="schedules")
    school_year = db.relationship("SchoolYear")
    payments = db.relationship("StudentPayment", back_populates="fee_schedule")


class StudentPaymentReceipt(db.Model):
    """En-tête d'un reçu pouvant regrouper plusieurs lignes de paiement."""

    __tablename__ = "student_payment_receipts"

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    receipt_number = db.Column(String(40), nullable=True, unique=True)
    payment_date = db.Column(Date, nullable=False, index=True)
    payment_method = db.Column(String(30), nullable=False, default="Espèces", server_default="Espèces")
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    recorded_by = db.relationship("User")
    payments = db.relationship("StudentPayment", back_populates="receipt", order_by="StudentPayment.id")


class StudentPayment(db.Model):
    """Ligne de paiement associée à un élève, une rubrique et un reçu commun."""

    __tablename__ = "student_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_student_payment_amount_positive"),
        UniqueConstraint("receipt_number", name="uq_student_payment_receipt"),
    )

    id = db.Column(Integer, primary_key=True)
    establishment_id = db.Column(Integer, ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False, index=True)
    enrollment_id = db.Column(Integer, ForeignKey("class_enrollments.id", ondelete="RESTRICT"), nullable=False, index=True)
    fee_schedule_id = db.Column(Integer, ForeignKey("fee_schedules.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = db.Column(Numeric(12, 2), nullable=False)
    payment_method = db.Column(String(30), nullable=False, default="Espèces", server_default="Espèces")
    payment_date = db.Column(Date, nullable=False, index=True)
    receipt_number = db.Column(String(40), nullable=False)
    receipt_id = db.Column(
        Integer,
        ForeignKey("student_payment_receipts.id", ondelete="RESTRICT", name="fk_student_payments_receipt_id"),
        nullable=True,
        index=True,
    )
    fee_category_name_snapshot = db.Column(String(100), nullable=False)
    fee_name_snapshot = db.Column(String(120), nullable=False)
    amount_due_snapshot = db.Column(Numeric(12, 2), nullable=False)
    due_date = db.Column(Date, nullable=True)
    notes = db.Column(String(255), nullable=True)
    recorded_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive)

    enrollment = db.relationship("ClassEnrollment")
    fee_schedule = db.relationship("FeeSchedule", back_populates="payments")
    recorded_by = db.relationship("User")
    receipt = db.relationship("StudentPaymentReceipt", back_populates="payments")


class BackupRecord(db.Model):
    """Registre des sauvegardes créées et vérifiées (§14 CdC)."""

    __tablename__ = "backup_records"

    id = db.Column(Integer, primary_key=True)
    created_at = db.Column(DateTime, nullable=False, default=utcnow_naive, index=True)
    filename = db.Column(String(255), nullable=False)
    file_path = db.Column(String(500), nullable=False)
    size_bytes = db.Column(Integer, nullable=False)
    sha256_hash = db.Column(String(64), nullable=False)
    trigger_type = db.Column(String(30), nullable=False, default="MANUAL")
    integrity_verified = db.Column(Boolean, nullable=False, default=True)
    app_version = db.Column(String(32), nullable=False)
    schema_version = db.Column(String(32), nullable=False)
    created_by_username = db.Column(String(64), nullable=False, default="système")
    notes = db.Column(String(255), nullable=True)


LICENSE_EXPIRY_WARNING_DAYS = 15
LICENSE_MONOPOSTE = "MONOPOSTE"
LICENSE_MULTIPOSTE = "MULTIPOSTE"
LICENSE_TYPES = (LICENSE_MONOPOSTE, LICENSE_MULTIPOSTE)


class LicenseFeatureAvailability(db.Model):
    """État d'activation d'une fonctionnalité pour un type de licence."""

    __tablename__ = "license_feature_availability"
    __table_args__ = (
        UniqueConstraint("license_type", "feature_code", name="uq_license_feature_type_code"),
        CheckConstraint(
            "license_type IN ('MONOPOSTE', 'MULTIPOSTE')",
            name="ck_license_feature_license_type",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    license_type = db.Column(String(20), nullable=False, index=True)
    feature_code = db.Column(String(80), nullable=False)
    is_enabled = db.Column(Boolean, nullable=False, default=False)
    updated_at = db.Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)
    updated_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    updated_by = db.relationship("User", foreign_keys=[updated_by_id])


class IssuedLicense(db.Model):
    """Registre central des licences d'utilisation signées par le Super Admin."""

    __tablename__ = "issued_licenses"
    __table_args__ = (
        CheckConstraint(
            "license_type IN ('MONOPOSTE', 'MULTIPOSTE')",
            name="ck_issued_licenses_type",
        ),
    )

    id = db.Column(Integer, primary_key=True)
    license_serial = db.Column(String(48), nullable=False, unique=True, index=True)
    license_type = db.Column(String(20), nullable=False, index=True)
    beneficiary_name = db.Column(String(200), nullable=False)
    machine_fingerprint = db.Column(String(80), nullable=False, index=True)
    issued_at = db.Column(DateTime, nullable=False, default=utcnow_naive, index=True)
    expires_at = db.Column(Date, nullable=True)
    notes = db.Column(String(255), nullable=True)
    license_token = db.Column(Text, nullable=False)
    is_revoked = db.Column(Boolean, nullable=False, default=False)
    revoked_at = db.Column(DateTime, nullable=True)
    issued_by_id = db.Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    issued_by = db.relationship("User", foreign_keys=[issued_by_id])

    @property
    def days_remaining(self) -> int | None:
        """Nombre de jours calendaires restants, None si la licence est perpétuelle."""
        return (self.expires_at - date.today()).days if self.expires_at else None

    @property
    def is_expired(self) -> bool:
        """Une licence reste valable jusqu'à la fin de sa date d'expiration incluse."""
        remaining = self.days_remaining
        return remaining is not None and remaining < 0

    @property
    def expiry_warning_due(self) -> bool:
        remaining = self.days_remaining
        return remaining is not None and 0 <= remaining <= LICENSE_EXPIRY_WARNING_DAYS
