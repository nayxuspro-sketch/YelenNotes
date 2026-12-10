"""Préparation hors ligne et suivi des SMS familiaux courts."""

from __future__ import annotations

from datetime import date
import hashlib
import re
import unicodedata

from yelen_notes.extensions import db
from yelen_notes.models import FamilySmsOutbox, FamilySmsPreference, ParentStudentLink, utcnow_naive

SMS_RESULTS = "RESULTS"
SMS_ABSENCE = "ABSENCE"
SMS_SOURCE_PARENT = "PARENT_PORTAL"
SMS_SOURCE_SCHOOL = "SCHOOL_RECORDED"
SMS_PENDING_REVIEW = "PENDING_REVIEW"
SMS_SENDING = "SENDING"
SMS_SUBMITTED = "SUBMITTED"
SMS_FAILED = "FAILED"
SMS_UNKNOWN = "UNKNOWN"
SMS_CANCELLED = "CANCELLED"


class FamilySmsError(ValueError):
    """Erreur de validation d'une préférence ou d'un message SMS familial."""


def normalize_phone_number(value: str | None) -> str:
    """Valide un numéro international E.164 sans présumer du pays de l'école."""
    raw = (value or "").strip()
    compact = re.sub(r"[\s().-]", "", raw)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", compact):
        raise FamilySmsError("Saisissez un numéro mobile au format international, par exemple +22670123456.")
    return compact


def build_family_sms(category: str, first_names: str, *, event_date: date | None = None) -> str:
    """Construit un SMS de notification sans note, moyenne, appréciation ni motif d'absence."""
    first_name = re.sub(r"\s+", " ", (first_names or "").strip()).split(" ", 1)[0][:24]
    first_name = "".join(ch for ch in first_name if ch.isalnum() or ch in "'-") or "votre enfant"
    if category == SMS_ABSENCE:
        if event_date is None:
            raise FamilySmsError("La date est obligatoire pour un avis d'absence.")
        message = f"Absence de {first_name} le {event_date:%d/%m}."
    elif category == SMS_RESULTS:
        message = f"Ecole : bulletin de {first_name} disponible au secretariat."
    else:
        raise FamilySmsError("Catégorie de message familial non reconnue.")
    message = unicodedata.normalize("NFC", message)
    if len(message) > 160:
        raise FamilySmsError("Le SMS dépasse la limite de 160 caractères.")
    return message


def _is_enabled(preference: FamilySmsPreference, category: str) -> bool:
    if category == SMS_ABSENCE:
        return bool(preference.allow_absences)
    if category == SMS_RESULTS:
        return bool(preference.allow_results)
    return False


def enqueue_for_student(
    *,
    student_id: int,
    establishment_id: int,
    category: str,
    source_key: str,
    event_date: date | None = None,
    created_by_id: int | None = None,
) -> int:
    """Ajoute un avis à la file pour les seuls parents actifs ayant consenti à cette catégorie."""
    if category not in {SMS_RESULTS, SMS_ABSENCE}:
        raise FamilySmsError("Catégorie de message familial non reconnue.")
    if not source_key or len(source_key) > 120:
        raise FamilySmsError("Référence de l'événement familial invalide.")

    links = (
        ParentStudentLink.query.join(ParentStudentLink.user)
        .filter(
            ParentStudentLink.student_id == student_id,
            ParentStudentLink.user.has(is_active=True, establishment_id=establishment_id),
        )
        .all()
    )
    student = links[0].student if links else None
    if student is None:
        return 0
    message = build_family_sms(category, student.first_names, event_date=event_date)
    prepared = 0

    for link in links:
        preference = FamilySmsPreference.query.filter_by(parent_student_link_id=link.id).first()
        if not preference or not _is_enabled(preference, category) or not preference.phone_number:
            continue
        try:
            destination = normalize_phone_number(preference.phone_number)
        except FamilySmsError:
            # Une préférence ancienne/invalide n'est jamais transformée en destinataire implicite.
            continue
        dedupe_material = f"{establishment_id}:{link.id}:{category}:{source_key}".encode("utf-8")
        dedupe_key = hashlib.sha256(dedupe_material).hexdigest()
        exists = FamilySmsOutbox.query.filter_by(dedupe_key=dedupe_key).first()
        if exists:
            continue
        db.session.add(
            FamilySmsOutbox(
                establishment_id=establishment_id,
                parent_student_link_id=link.id,
                student_id=student_id,
                category=category,
                source_key=source_key,
                dedupe_key=dedupe_key,
                destination_phone=destination,
                message_text=message,
                status=SMS_PENDING_REVIEW,
                created_by_id=created_by_id,
            )
        )
        prepared += 1
    return prepared


def cancel_pending_for_link(parent_student_link_id: int, *, category: str | None = None) -> int:
    """Annule les messages en attente si la famille retire son accord ou change de numéro."""
    query = FamilySmsOutbox.query.filter_by(
        parent_student_link_id=parent_student_link_id,
        status=SMS_PENDING_REVIEW,
    )
    if category:
        query = query.filter_by(category=category)
    now = utcnow_naive()
    rows = query.all()
    for row in rows:
        row.status = SMS_CANCELLED
        row.cancelled_at = now
        row.destination_phone = ""
        row.message_text = ""
    return len(rows)
