"""Gestion des classes, matières/coefficients, règles de calcul et grille des appréciations (§4.2, §5, §6, §9.3 CdC)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_, or_

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    ABSENCE_POLICIES,
    ABSENCE_ZERO,
    ANNUAL_MODES,
    ANNUAL_SIMPLE,
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    ROUNDING_HALF_UP,
    ROUNDING_MODES,
    TIE_COMPETITION,
    TIE_MODES,
    AcademicClass,
    CalculationPolicy,
    EstablishmentSettings,
    EducationalCycle,
    EducationalLevel,
    Grade,
    GradingScaleItem,
    SchoolYear,
    Subject,
    TeacherClassAssignment,
    Titulaire,
    TitulaireCycle,
    User,
)
from yelen_notes.security import (
    any_permission_required,
    get_accessible_classes_query,
    get_accessible_years_query,
    has_permission,
    is_strictly_scoped_teacher,
    is_subject_limited_teacher_for_class,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_manage_class_subjects,
    user_can_view_class,
)
from yelen_notes.services.educational_cycles import available_cycles, cycle_director_for, read_cycle_directors
from yelen_notes.services.cycle_registry import ensure_educational_cycle, ensure_educational_level
from yelen_notes.services.calculation_service import (
    resolve_policy_for_class,
    validate_grading_scale_intervals,
)

academics_bp = Blueprint("academics", __name__)


def _available_establishment_cycles(user) -> list[str]:
    """Cycles configurés, complétés par les cycles déjà utilisés dans les classes accessibles."""
    cycles = available_cycles(EstablishmentSettings.get_singleton())
    known = {cycle.casefold() for cycle in cycles}
    for academic_class in get_accessible_classes_query(user).all():
        cycle_name = (academic_class.cycle_name or "").strip()
        if cycle_name and cycle_name.casefold() not in known:
            cycles.append(cycle_name)
            known.add(cycle_name.casefold())
    return cycles


def _subject_level_options(user, academic_class: AcademicClass, cycle_name: str) -> list[str]:
    """Niveaux normalisés et rattachés au cycle choisi."""
    cycle_key = (cycle_name or "").strip().casefold()
    if not cycle_key:
        return [academic_class.level_label or academic_class.name]
    establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
    cycle = ensure_educational_cycle(
        establishment_id,
        cycle_name,
        is_active=cycle_name in available_cycles(EstablishmentSettings.get_singleton()),
    )
    accessible_classes = get_accessible_classes_query(user).all()
    for class_item in accessible_classes:
        class_cycle = (class_item.cycle_name or "").strip().casefold()
        level_name = (class_item.level_label or "").strip()
        if level_name and (class_cycle == cycle_key or (not class_cycle and class_item.id == academic_class.id)):
            ensure_educational_level(cycle, level_name)
    if not EducationalLevel.query.filter_by(cycle_id=cycle.id).first():
        fallback_level = academic_class.level_label or academic_class.name
        ensure_educational_level(cycle, fallback_level)
    return [
        level.name
        for level in EducationalLevel.query.filter_by(cycle_id=cycle.id).order_by(EducationalLevel.name).all()
    ]


def _teachers_for_cycle(academic_class: AcademicClass, cycle_name: str) -> list[User]:
    """Personnels actifs affectés à au moins une classe du cycle, dans le même établissement."""
    establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
    cycle = EducationalCycle.query.filter(
        EducationalCycle.establishment_id == establishment_id,
        db.func.lower(EducationalCycle.name) == cycle_name.strip().casefold(),
    ).first()
    cycle_match = (
        or_(
            AcademicClass.cycle_id == cycle.id,
            and_(AcademicClass.cycle_id.is_(None), db.func.lower(AcademicClass.cycle_name) == cycle_name.strip().casefold()),
        )
        if cycle
        else db.func.lower(AcademicClass.cycle_name) == cycle_name.strip().casefold()
    )
    teachers = (
        db.session.query(User)
        .join(TeacherClassAssignment, TeacherClassAssignment.user_id == User.id)
        .join(AcademicClass, AcademicClass.id == TeacherClassAssignment.class_id)
        .join(SchoolYear, SchoolYear.id == AcademicClass.school_year_id)
        .filter(
            User.is_active.is_(True),
            cycle_match,
            db.func.coalesce(AcademicClass.establishment_id, SchoolYear.establishment_id) == establishment_id,
        )
        .distinct()
        .order_by(User.full_name, User.username)
        .all()
    )
    return [teacher for teacher in teachers if not teacher.is_suspended()]


def _titulars_for_cycle(academic_class: AcademicClass, cycle_name: str) -> list[Titulaire]:
    """Titulars enabled for this cycle in the class's establishment."""
    establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
    cycle = EducationalCycle.query.filter(
        EducationalCycle.establishment_id == establishment_id,
        db.func.lower(EducationalCycle.name) == (cycle_name or "").strip().casefold(),
    ).first()
    if cycle is None:
        return []
    return (
        Titulaire.query.join(TitulaireCycle, TitulaireCycle.titulaire_id == Titulaire.id)
        .filter(
            Titulaire.establishment_id == establishment_id,
            Titulaire.is_active.is_(True),
            TitulaireCycle.cycle_id == cycle.id,
        )
        .order_by(Titulaire.full_name, Titulaire.id)
        .all()
    )


def _copyable_titulaire_id(subject: Subject, destination: AcademicClass, cycle_name: str) -> int | None:
    titulaire = subject.titulaire
    if titulaire is None or not titulaire.is_active:
        return None
    destination_establishment_id = destination.establishment_id or destination.school_year.establishment_id or 1
    if titulaire.establishment_id != destination_establishment_id:
        return None
    cycle_key = (cycle_name or "").strip().casefold()
    if not cycle_key or not any(cycle.name.strip().casefold() == cycle_key for cycle in titulaire.cycles):
        return None
    return titulaire.id


def _user_can_delete_class_subjects(user, academic_class: AcademicClass) -> bool:
    if (
        not user.is_authenticated
        or not user.is_active
        or user.is_suspended()
        or academic_class.school_year.is_closed
        or not user_can_access_establishment(
            user, academic_class.establishment_id or academic_class.school_year.establishment_id
        )
    ):
        return False
    if is_strictly_scoped_teacher(user):
        if is_subject_limited_teacher_for_class(user, academic_class) or not academic_class.is_active:
            return False
        assignment = TeacherClassAssignment.query.filter_by(
            user_id=user.id,
            class_id=academic_class.id,
        ).first()
        return bool(assignment and assignment.can_edit_grades)
    return True


def _parse_dec(raw: str | None, field_label: str) -> Decimal:
    txt = (raw or "").strip().replace(",", ".")
    if not txt:
        raise ValueError(f"Le champ « {field_label} » est obligatoire.")
    try:
        val = Decimal(txt)
    except InvalidOperation as exc:
        raise ValueError(f"Valeur numérique invalide pour « {field_label} ».") from exc
    if not val.is_finite():
        raise ValueError(f"Valeur numérique non valide pour « {field_label} ».")
    return val
