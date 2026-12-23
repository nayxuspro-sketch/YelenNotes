"""Resolve class-level signatories from enrolled teacher account assignments."""

from __future__ import annotations

from sqlalchemy import func

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, EducationalCycle, ROLE_ENSEIGNANT, TeacherClassAssignment, Titulaire, TitulaireCycle, User


def is_primary_class(academic_class: AcademicClass | None) -> bool:
    if academic_class is None:
        return False
    cycle_name = (academic_class.cycle_name or "").strip()
    if not cycle_name and academic_class.educational_cycle is not None:
        cycle_name = (academic_class.educational_cycle.name or "").strip()
    normalized_cycle = cycle_name.casefold()
    if "post" in normalized_cycle or "secondaire" in normalized_cycle or "secondary" in normalized_cycle:
        return False
    if "primaire" in normalized_cycle or "primary" in normalized_cycle:
        return True
    # Legacy classes can lack an explicit cycle; recognize the standard Burkina primary levels.
    level = (academic_class.level_label or academic_class.name or "").strip().casefold().replace(" ", "")
    return level.startswith(("cp", "ce", "cm"))


def class_titular_names(academic_class: AcademicClass | None) -> list[str]:
    """Return configured class titular names for primary classes only.

    Account-to-class assignments determine which class(es) a checked titular signs for.
    Historical text values remain a fallback for existing classes until they are linked
    to a teacher account through Gestion des Titulaires.
    """
    if not is_primary_class(academic_class):
        return []

    names = (
        db.session.query(Titulaire.full_name)
        .join(User, User.id == Titulaire.user_id)
        .join(TeacherClassAssignment, TeacherClassAssignment.user_id == User.id)
        .join(TitulaireCycle, TitulaireCycle.titulaire_id == Titulaire.id)
        .join(EducationalCycle, EducationalCycle.id == TitulaireCycle.cycle_id)
        .filter(
            func.lower(EducationalCycle.name) == "primaire",
            TeacherClassAssignment.class_id == academic_class.id,
            Titulaire.establishment_id == (academic_class.establishment_id or academic_class.school_year.establishment_id),
            Titulaire.is_active.is_(True),
            Titulaire.is_class_titular.is_(True),
            Titulaire.user_id.is_not(None),
            User.is_active.is_(True),
            User.role == ROLE_ENSEIGNANT,
            User.establishment_id == Titulaire.establishment_id,
        )
        .order_by(Titulaire.full_name, Titulaire.id)
        .all()
    )
    distinct_names: list[str] = []
    seen: set[str] = set()
    for (name,) in names:
        clean = (name or "").strip()
        key = clean.casefold()
        if clean and key not in seen:
            distinct_names.append(clean)
            seen.add(key)
    if distinct_names:
        return distinct_names

    legacy_name = (academic_class.titulaire_name or "").strip()
    return [legacy_name] if legacy_name else []


def class_titular_display(academic_class: AcademicClass | None, fallback: str = "") -> str:
    """Format zero, one, or several titular names for documents and selectors."""
    names = class_titular_names(academic_class)
    return " / ".join(names) if names else fallback
