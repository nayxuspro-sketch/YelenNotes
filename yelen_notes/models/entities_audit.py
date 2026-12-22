"""Modèles ORM — domaine audit."""

from __future__ import annotations

from yelen_notes.models.entity_base import *  # noqa: F401,F403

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

__all__ = ['AuditLog']
