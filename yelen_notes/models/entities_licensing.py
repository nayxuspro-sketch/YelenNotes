"""Modèles ORM — domaine licensing."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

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

__all__ = ['LicenseFeatureAvailability', 'IssuedLicense']
