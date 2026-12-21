"""Modèles ORM — domaine core."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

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

__all__ = ['Establishment', 'Role', 'Permission', 'RolePermission', 'UserRole', 'UserPermissionOverride', 'UserEstablishmentScope', 'ParentStudentLink', 'FamilySmsPreference', 'FamilySmsOutbox', 'FamilySmsGatewayConfig', 'User', 'EstablishmentSettings']
