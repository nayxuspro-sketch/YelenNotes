"""Catalogue et affectations multiples des statuts d'élèves par inscription."""

from __future__ import annotations

import re
from collections.abc import Iterable

from sqlalchemy.exc import IntegrityError

from yelen_notes.extensions import db
from yelen_notes.models import EnrollmentStudentStatus, StudentStatus

DEFAULT_STUDENT_STATUS_LABELS = ("PDI", "Exonéré", "Affecté", "Non affecté")


class StudentStatusError(ValueError):
    """Erreur de validation du catalogue ou des statuts sélectionnés."""


def normalize_student_status_label(value: str | None) -> str:
    label = re.sub(r"\s+", " ", (value or "").strip())
    if not label:
        raise StudentStatusError("Le nom du statut est obligatoire.")
    if len(label) > 60:
        raise StudentStatusError("Le nom du statut ne peut pas dépasser 60 caractères.")
    return label


def ensure_default_student_statuses(establishment_id: int) -> list[StudentStatus]:
    """Crée les choix de base au premier accès à un établissement; ne réactive rien ensuite."""
    existing = StudentStatus.query.filter_by(establishment_id=establishment_id).order_by(
        StudentStatus.display_order, StudentStatus.id
    ).all()
    if not existing:
        db.session.add_all(
            StudentStatus(
                establishment_id=establishment_id,
                label=label,
                display_order=order,
                is_active=True,
            )
            for order, label in enumerate(DEFAULT_STUDENT_STATUS_LABELS, start=1)
        )
        try:
            db.session.commit()
        except IntegrityError:
            # Une autre requête locale a pu initialiser le catalogue simultanément.
            db.session.rollback()
        existing = StudentStatus.query.filter_by(establishment_id=establishment_id).order_by(
            StudentStatus.display_order, StudentStatus.id
        ).all()
    return existing


def validate_student_status_ids(
    raw_ids: Iterable[str],
    establishment_id: int,
    *,
    previously_assigned_ids: set[int] | None = None,
    require_at_least_one: bool = False,
) -> list[StudentStatus]:
    """Vérifie que les identifiants appartiennent au catalogue de l'école et sont actifs."""
    previous = previously_assigned_ids or set()
    ids: list[int] = []
    for raw_id in raw_ids:
        raw = str(raw_id).strip()
        if not raw.isdigit():
            raise StudentStatusError("La sélection de statuts contient une valeur invalide.")
        status_id = int(raw)
        if status_id not in ids:
            ids.append(status_id)
    if not ids:
        if require_at_least_one:
            raise StudentStatusError("Choisissez au moins un statut pour cette inscription.")
        return []

    statuses = StudentStatus.query.filter(
        StudentStatus.establishment_id == establishment_id,
        StudentStatus.id.in_(ids),
    ).all()
    by_id = {status.id: status for status in statuses}
    if set(ids) != set(by_id):
        raise StudentStatusError("Un statut sélectionné n'existe pas dans cet établissement.")
    inactive = [status for status in statuses if not status.is_active and status.id not in previous]
    if inactive:
        raise StudentStatusError("Un statut inactif ne peut pas être attribué à une nouvelle inscription.")
    return sorted(statuses, key=lambda status: (status.display_order, status.id))


def replace_enrollment_student_statuses(
    enrollment_id: int,
    statuses: list[StudentStatus],
) -> None:
    """Remplace la sélection sans toucher aux autres informations de l'inscription."""
    if not statuses:
        raise StudentStatusError("Une inscription doit conserver au moins un statut.")
    current_links = EnrollmentStudentStatus.query.filter_by(enrollment_id=enrollment_id).all()
    current_by_status = {link.status_id: link for link in current_links}
    target_ids = {status.id for status in statuses}
    for status_id, link in current_by_status.items():
        if status_id not in target_ids:
            db.session.delete(link)
    for status in statuses:
        if status.id not in current_by_status:
            db.session.add(EnrollmentStudentStatus(enrollment_id=enrollment_id, status_id=status.id))
