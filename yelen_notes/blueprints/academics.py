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


@academics_bp.route("/classes", methods=["GET", "POST"])
@permission_required("classes.view", module="classes")
def classes_list():
    all_years = get_accessible_years_query(current_user).all()
    year_id = request.args.get("year_id", type=int) or request.form.get("year_id", type=int)
    selected_year = db.session.get(SchoolYear, year_id) if year_id else get_selected_school_year()
    if selected_year and not user_can_access_establishment(current_user, selected_year.establishment_id):
        abort(403)
    can_edit = has_permission(current_user, "classes.create")
    can_update_classes = has_permission(current_user, "classes.update")
    establishment_settings = EstablishmentSettings.get_singleton()
    cycle_options = _available_establishment_cycles(current_user)
    cycle_directors = read_cycle_directors(establishment_settings.cycle_directors_json)

    if request.method == "POST":
        if not can_edit or selected_year is None:
            abort(403)
        if selected_year.is_closed:
            flash("Impossible de créer une classe dans une année scolaire clôturée.", "danger")
            return redirect(url_for("academics.classes_list", year_id=selected_year.id))

        submitted_cycles = request.form.getlist("cycle_name")
        if len(submitted_cycles) != 1 or submitted_cycles[0] not in cycle_options:
            flash("Cochez exactement un cycle activé dans les paramètres de l'établissement.", "danger")
            return redirect(url_for("academics.classes_list", year_id=selected_year.id))
        cycle_name = submitted_cycles[0]
        name = (request.form.get("name") or "").strip()
        level_label = (request.form.get("level_label") or "").strip() or None
        director_name = (request.form.get("director_name") or "").strip()
        director_title = (request.form.get("director_title") or "Le Directeur").strip()
        cycle_director = cycle_director_for(
            establishment_settings,
            cycle_name,
            selected_year.establishment_id or 1,
        )
        if cycle_director:
            director_name = cycle_director["name"]
            director_title = cycle_director["title"]
        display_order = request.form.get("display_order", type=int) or 1
        copy_subjects_from_id = request.form.get("copy_subjects_from_id", type=int)

        if not name or not director_name:
            flash("L'intitulé de la classe et le nom du directeur/directrice sont obligatoires.", "danger")
            return redirect(url_for("academics.classes_list", year_id=selected_year.id))

        if AcademicClass.query.filter_by(school_year_id=selected_year.id, name=name).first():
            flash(f"La classe « {name} » existe déjà pour l'année {selected_year.label}.", "danger")
            return redirect(url_for("academics.classes_list", year_id=selected_year.id))

        cycle_record = ensure_educational_cycle(
            selected_year.establishment_id or 1,
            cycle_name,
            is_active=cycle_name in available_cycles(establishment_settings),
        )
        ac = AcademicClass(
            establishment_id=selected_year.establishment_id or 1,
            school_year_id=selected_year.id,
            name=name,
            cycle_name=cycle_name,
            cycle_id=cycle_record.id,
            level_label=level_label,
            director_name=director_name,
            director_title=director_title,
            titulaire_name="",
            display_order=max(1, display_order),
            is_active=True,
        )
        db.session.add(ac)
        db.session.flush()
        if is_strictly_scoped_teacher(current_user):
            # Le créateur enseignant devient titulaire de sa nouvelle classe, dans son établissement.
            db.session.add(
                TeacherClassAssignment(
                    user_id=current_user.id,
                    class_id=ac.id,
                    can_edit_grades=True,
                )
            )

        copied_count = 0
        if copy_subjects_from_id:
            source_cls = db.session.get(AcademicClass, copy_subjects_from_id)
            if source_cls is not None and user_can_view_class(current_user, source_cls.id):
                for subj in source_cls.subjects:
                    copied_cycle_name = ac.cycle_name or subj.cycle_name
                    copied_cycle = (
                        ensure_educational_cycle(
                            ac.establishment_id or selected_year.establishment_id or 1,
                            copied_cycle_name,
                            is_active=copied_cycle_name in available_cycles(establishment_settings),
                        )
                        if copied_cycle_name
                        else None
                    )
                    copied_level_name = subj.level_label or ac.level_label
                    copied_level = ensure_educational_level(copied_cycle, copied_level_name) if copied_cycle and copied_level_name else None
                    db.session.add(
                        Subject(
                            class_id=ac.id,
                            name=subj.name,
                            short_label=subj.short_label,
                            cycle_name=copied_cycle_name,
                            cycle_id=copied_cycle.id if copied_cycle else None,
                            level_label=copied_level_name,
                            level_id=copied_level.id if copied_level else None,
                            teacher_id=subj.teacher_id if (subj.cycle_name or "").casefold() == (copied_cycle_name or "").casefold() else None,
                            titulaire_id=_copyable_titulaire_id(subj, ac, copied_cycle_name),
                            coefficient=subj.coefficient,
                            min_score=subj.min_score,
                            max_score=subj.max_score,
                            reference_scale=subj.reference_scale,
                            include_in_average=subj.include_in_average,
                            allow_exemption=subj.allow_exemption,
                            display_order=subj.display_order,
                            is_active=subj.is_active,
                        )
                    )
                    copied_count += 1

        record_audit_log(
            "CLASS_CREATE",
            f"Création de la classe '{ac.name}' ({selected_year.label})",
            target_type="AcademicClass",
            target_id=ac.id,
            details={"copied_subjects": copied_count},
            commit=True,
        )
        msg = f"Classe « {ac.name} » créée avec succès."
        if copied_count:
            msg += f" ({copied_count} matières copiées.)"
        flash(msg, "success")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    all_existing_classes = (
        get_accessible_classes_query(current_user).all()
        if can_edit
        else []
    )
    return render_template(
        "academics/classes.html",
        all_years=all_years,
        selected_year=selected_year,
        classes=classes,
        all_existing_classes=all_existing_classes,
        can_edit=can_edit,
        can_update_classes=can_update_classes,
        cycle_options=cycle_options,
        cycle_directors=cycle_directors,
    )


@academics_bp.route("/classes/<int:class_id>/modifier", methods=["POST"])
@permission_required("classes.update", module="classes")
def update_class(class_id: int):
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_access_establishment(current_user, ac.establishment_id or ac.school_year.establishment_id):
        abort(403)
    if ac.school_year.is_closed:
        flash("L'année scolaire est clôturée : les informations historisées de la classe sont figées.", "danger")
        return redirect(url_for("academics.classes_list", year_id=ac.school_year_id))

    establishment_settings = EstablishmentSettings.get_singleton()
    cycle_options = _available_establishment_cycles(current_user)
    if ac.cycle_name and ac.cycle_name not in cycle_options:
        cycle_options.append(ac.cycle_name)
    submitted_cycles = request.form.getlist("cycle_name")
    if len(submitted_cycles) != 1 or submitted_cycles[0] not in cycle_options:
        flash("Cochez exactement un cycle activé pour cette classe.", "danger")
        return redirect(url_for("academics.classes_list", year_id=ac.school_year_id))
    cycle_name = submitted_cycles[0]

    name = (request.form.get("name") or "").strip()
    director_name = (request.form.get("director_name") or "").strip()
    director_title = (request.form.get("director_title") or "Le Directeur").strip()
    cycle_director = cycle_director_for(
        establishment_settings,
        cycle_name,
        ac.establishment_id or ac.school_year.establishment_id or 1,
    )
    if cycle_director and cycle_name != ac.cycle_name:
        director_name = cycle_director["name"]
        director_title = cycle_director["title"]
    level_label = (request.form.get("level_label") or "").strip() or None
    display_order = request.form.get("display_order", type=int) or ac.display_order
    is_active = request.form.get("is_active") == "1"

    if not name or not director_name:
        flash("L'intitulé de la classe et le nom du directeur/directrice sont obligatoires.", "danger")
        return redirect(url_for("academics.classes_list", year_id=ac.school_year_id))

    dup = AcademicClass.query.filter(
        AcademicClass.school_year_id == ac.school_year_id,
        AcademicClass.name == name,
        AcademicClass.id != ac.id,
    ).first()
    if dup:
        flash(f"Une autre classe porte déjà le nom « {name} » cette année.", "danger")
        return redirect(url_for("academics.classes_list", year_id=ac.school_year_id))

    cycle_record = ensure_educational_cycle(
        ac.establishment_id or ac.school_year.establishment_id or 1,
        cycle_name,
        is_active=cycle_name in available_cycles(establishment_settings),
    )
    ac.name = name
    ac.cycle_name = cycle_name
    ac.cycle_id = cycle_record.id
    ac.level_label = level_label
    ac.director_name = director_name
    ac.director_title = director_title
    ac.display_order = max(1, display_order)
    ac.is_active = is_active

    record_audit_log(
        "CLASS_UPDATE",
        f"Modification de la classe '{ac.name}' ({ac.school_year.label})",
        target_type="AcademicClass",
        target_id=ac.id,
        commit=True,
    )
    flash(f"Classe « {ac.name} » mise à jour.", "success")
    return redirect(url_for("academics.classes_list", year_id=ac.school_year_id))


@academics_bp.route("/matieres-et-baremes")
@permission_required("subjects.view", module="subjects")
def subjects_entry_shortcut():
    """Accès direct aux matières et barèmes de la classe accessible de l'utilisateur."""
    selected_year = get_selected_school_year()
    accessible_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    if accessible_classes:
        return redirect(url_for("academics.class_subjects", class_id=accessible_classes[0].id))
    return redirect(url_for("academics.classes_list"))


@academics_bp.route("/classes/<int:class_id>/matieres/enseignants")
@permission_required("subjects.view", module="subjects")
def subject_teachers(class_id: int):
    academic_class = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, academic_class.id):
        abort(403)
    cycle_name = (request.args.get("cycle") or "").strip()
    if cycle_name not in _available_establishment_cycles(current_user):
        return jsonify({"teachers": []}), 400
    titulars = _titulars_for_cycle(academic_class, cycle_name)
    levels = _subject_level_options(current_user, academic_class, cycle_name)
    return jsonify(
        {
            "teachers": [{"id": titulaire.id, "name": titulaire.full_name} for titulaire in titulars],
            "levels": levels,
        }
    )


@academics_bp.route("/classes/<int:class_id>/matieres", methods=["GET", "POST"])
@permission_required("subjects.view", module="subjects")
def class_subjects(class_id: int):
    ac = db.get_or_404(AcademicClass, class_id)
    if not user_can_view_class(current_user, ac.id):
        record_audit_log(
            "ACCESS_DENIED",
            f"Accès refusé aux matières de {ac.name} pour {current_user.username} ({current_user.role})",
            commit=True,
        )
        abort(403)

    can_edit = user_can_manage_class_subjects(current_user, ac)
    can_delete = has_permission(current_user, "subjects.delete") and _user_can_delete_class_subjects(current_user, ac)
    policy = resolve_policy_for_class(ac)
    default_ref_scale = policy.general_average_scale if policy else Decimal("10.00")
    cycle_options = _available_establishment_cycles(current_user)
    default_cycle = ac.cycle_name if ac.cycle_name in cycle_options else (cycle_options[0] if cycle_options else "")
    level_options = _subject_level_options(current_user, ac, default_cycle)
    initial_teachers = _titulars_for_cycle(ac, default_cycle) if default_cycle else []

    if request.method == "POST":
        if not can_edit or not has_permission(current_user, "subjects.create"):
            record_audit_log(
                "ACCESS_DENIED",
                f"Ajout/copie de matière refusé sur {ac.name} pour {current_user.username} ({current_user.role_label})",
                module="subjects",
                status="DENIED",
                commit=True,
            )
            abort(403)

        if request.form.get("action") == "copy_subjects":
            if not has_permission(current_user, "subjects.create"):
                abort(403)
            source_id = request.form.get("source_class_id", type=int)
            source_cls = db.session.get(AcademicClass, source_id) if source_id else None
            if (
                source_cls is None
                or source_cls.id == ac.id
                or not user_can_access_establishment(current_user, source_cls.establishment_id)
            ):
                flash("Veuillez sélectionner une classe source valide.", "danger")
                return redirect(url_for("academics.class_subjects", class_id=ac.id))

            existing_names = {
                s.name.strip().lower() for s in Subject.query.filter_by(class_id=ac.id).all()
            }
            max_ord = (
                db.session.query(db.func.max(Subject.display_order))
                .filter_by(class_id=ac.id)
                .scalar()
                or 0
            )
            copied = 0
            for src_s in source_cls.subjects:
                if src_s.name.strip().lower() in existing_names:
                    continue
                max_ord += 1
                copied_cycle_name = ac.cycle_name or src_s.cycle_name
                copied_cycle = (
                    ensure_educational_cycle(
                        ac.establishment_id or ac.school_year.establishment_id or 1,
                        copied_cycle_name,
                        is_active=copied_cycle_name in available_cycles(EstablishmentSettings.get_singleton()),
                    )
                    if copied_cycle_name
                    else None
                )
                copied_level_name = src_s.level_label or ac.level_label
                copied_level = ensure_educational_level(copied_cycle, copied_level_name) if copied_cycle and copied_level_name else None
                db.session.add(
                    Subject(
                        class_id=ac.id,
                        name=src_s.name,
                        short_label=src_s.short_label,
                        cycle_name=copied_cycle_name,
                        cycle_id=copied_cycle.id if copied_cycle else None,
                        level_label=copied_level_name,
                        level_id=copied_level.id if copied_level else None,
                        teacher_id=src_s.teacher_id if (src_s.cycle_name or "").casefold() == (copied_cycle_name or "").casefold() else None,
                        titulaire_id=_copyable_titulaire_id(src_s, ac, copied_cycle_name),
                        coefficient=src_s.coefficient,
                        min_score=src_s.min_score,
                        max_score=src_s.max_score,
                        reference_scale=src_s.reference_scale,
                        include_in_average=src_s.include_in_average,
                        allow_exemption=src_s.allow_exemption,
                        display_order=max_ord,
                        is_active=src_s.is_active,
                    )
                )
                existing_names.add(src_s.name.strip().lower())
                copied += 1

            record_audit_log(
                "SUBJECT_COPY",
                f"Copie de {copied} matière(s) depuis {source_cls.name} ({source_cls.school_year.label}) vers {ac.name}",
                target_type="AcademicClass",
                target_id=ac.id,
                commit=True,
            )
            if copied:
                flash(f"{copied} matière(s) et leurs barèmes ont été copiés dans {ac.name}.", "success")
            else:
                flash("Toutes les matières de la classe source figurent déjà dans cette classe.", "info")
            return redirect(url_for("academics.class_subjects", class_id=ac.id))

        name = (request.form.get("name") or "").strip()
        short_label = (request.form.get("short_label") or "").strip() or None
        display_order = request.form.get("display_order", type=int)
        include_in_average = request.form.get("include_in_average") == "1"
        allow_exemption = request.form.get("allow_exemption") == "1"
        submitted_cycles = request.form.getlist("cycle_name")
        cycle_name = submitted_cycles[0] if len(submitted_cycles) == 1 else ""
        level_label = (request.form.get("level_label") or "").strip()
        titulaire_id = request.form.get("titulaire_id", type=int)
        legacy_teacher_id = request.form.get("teacher_id", type=int)

        try:
            coef = _parse_dec(request.form.get("coefficient"), "Coefficient")
            min_s = _parse_dec(request.form.get("min_score") or "0", "Note minimale")
            max_s = _parse_dec(request.form.get("max_score"), "Note maximale")
            ref_s = _parse_dec(request.form.get("reference_scale"), "Moyenne sur")
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("academics.class_subjects", class_id=ac.id))

        errors: list[str] = []
        if len(submitted_cycles) != 1 or cycle_name not in cycle_options:
            errors.append("Cochez exactement un cycle existant dans l'établissement.")
        submitted_level_options = _subject_level_options(current_user, ac, cycle_name) if cycle_name in cycle_options else []
        if not level_label or level_label not in submitted_level_options:
            errors.append("Le niveau de la matière est obligatoire et doit appartenir au cycle sélectionné.")
        eligible_titulars = _titulars_for_cycle(ac, cycle_name) if cycle_name in cycle_options else []
        eligible_titular_ids = {titulaire.id for titulaire in eligible_titulars}
        if titulaire_id is not None:
            if titulaire_id not in eligible_titular_ids:
                errors.append("Sélectionnez un titulaire actif associé au cycle de cette matière.")
            legacy_teacher_id = None
        elif legacy_teacher_id is not None:
            # Compatibilité avec les formulaires/API de l'ancienne version; la nouvelle
            # interface n'affiche que les titulaires configurés par cycle.
            eligible_legacy_ids = {teacher.id for teacher in _teachers_for_cycle(ac, cycle_name)}
            if legacy_teacher_id not in eligible_legacy_ids:
                errors.append("Sélectionnez un membre du personnel affecté à ce cycle.")
        else:
            errors.append("Sélectionnez un titulaire actif associé au cycle de cette matière.")
        if not name:
            errors.append("Le nom de la matière est obligatoire.")
        if short_label and len(short_label) > 30:
            errors.append("Le nom abrégé ne peut pas dépasser 30 caractères.")
        if coef <= 0:
            errors.append("Le coefficient doit être strictement supérieur à zéro.")
        if min_s < 0:
            errors.append("La note minimale ne peut pas être négative.")
        if min_s >= max_s:
            errors.append("La note minimale doit être strictement inférieure à la note maximale.")
        if ref_s <= 0:
            errors.append("Le barème de référence (« Moyenne sur ») doit être strictement supérieur à zéro.")
        if Subject.query.filter_by(class_id=ac.id, name=name).first():
            errors.append(f"La matière « {name} » existe déjà dans cette classe.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return redirect(url_for("academics.class_subjects", class_id=ac.id))

        if not display_order or display_order <= 0:
            max_ord = (
                db.session.query(db.func.max(Subject.display_order))
                .filter_by(class_id=ac.id)
                .scalar()
            )
            display_order = (int(max_ord) + 1) if max_ord else 1

        subject_cycle = ensure_educational_cycle(
            ac.establishment_id or ac.school_year.establishment_id or 1,
            cycle_name,
            is_active=cycle_name in available_cycles(EstablishmentSettings.get_singleton()),
        )
        subject_level = ensure_educational_level(subject_cycle, level_label)
        subj = Subject(
            class_id=ac.id,
            name=name,
            short_label=short_label,
            cycle_name=cycle_name,
            cycle_id=subject_cycle.id,
            level_label=level_label,
            level_id=subject_level.id,
            titulaire_id=titulaire_id,
            teacher_id=legacy_teacher_id,
            coefficient=coef,
            min_score=min_s,
            max_score=max_s,
            reference_scale=ref_s,
            include_in_average=include_in_average,
            allow_exemption=allow_exemption,
            display_order=display_order,
            is_active=True,
        )
        db.session.add(subj)
        db.session.flush()
        record_audit_log(
            "SUBJECT_CREATE",
            f"Ajout de la matière '{subj.name}' dans {ac.name} ({ac.school_year.label})",
            target_type="Subject",
            target_id=subj.id,
            commit=True,
        )
        flash(f"Matière « {subj.name} » ajoutée à {ac.name}.", "success")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    subjects = Subject.query.filter_by(class_id=ac.id).order_by(Subject.display_order, Subject.name).all()
    accessible_classes = get_accessible_classes_query(current_user, ac.school_year_id).all()
    copyable_classes = (
        [
            c
            for c in AcademicClass.query.join(SchoolYear)
            .filter(AcademicClass.id != ac.id)
            .order_by(SchoolYear.label.desc(), AcademicClass.display_order, AcademicClass.name)
            .all()
            if user_can_access_establishment(current_user, c.establishment_id) and len(c.subjects) > 0
        ]
        if can_edit
        else []
    )
    return render_template(
        "academics/subjects.html",
        academic_class=ac,
        accessible_classes=accessible_classes,
        copyable_classes=copyable_classes,
        subjects=subjects,
        policy=policy,
        default_ref_scale=default_ref_scale,
        cycle_options=cycle_options,
        level_options=level_options,
        default_cycle=default_cycle,
        initial_teachers=initial_teachers,
        can_edit=can_edit,
        can_delete=can_delete,
    )


@academics_bp.route("/matieres/<int:subject_id>/modifier", methods=["POST"])
@permission_required("subjects.update", module="subjects")
def update_subject(subject_id: int):
    subj = db.get_or_404(Subject, subject_id)
    ac = subj.academic_class
    if not user_can_manage_class_subjects(current_user, ac):
        record_audit_log(
            "ACCESS_DENIED",
            f"Modification de matière refusée sur {subj.name} ({ac.name}) pour {current_user.username} ({current_user.role})",
            commit=True,
        )
        abort(403)

    name = (request.form.get("name") or "").strip()
    short_label = (request.form.get("short_label") or "").strip() or None
    display_order = request.form.get("display_order", type=int) or subj.display_order
    include_in_average = request.form.get("include_in_average") == "1"
    allow_exemption = request.form.get("allow_exemption") == "1"
    is_active = request.form.get("is_active") == "1"

    try:
        coef = _parse_dec(request.form.get("coefficient"), "Coefficient")
        min_s = _parse_dec(request.form.get("min_score") or "0", "Note minimale")
        max_s = _parse_dec(request.form.get("max_score"), "Note maximale")
        ref_s = _parse_dec(request.form.get("reference_scale"), "Moyenne sur")
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    if short_label and len(short_label) > 30:
        flash("Le nom abrégé ne peut pas dépasser 30 caractères.", "danger")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))
    if not name or coef <= 0 or min_s < 0 or min_s >= max_s or ref_s <= 0:
        flash("Paramètres incohérents : vérifiez que Note min < Note max, Coefficient > 0 et Barème > 0.", "danger")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    dup = Subject.query.filter(
        Subject.class_id == ac.id,
        Subject.name == name,
        Subject.id != subj.id,
    ).first()
    if dup:
        flash(f"Une autre matière porte déjà le nom « {name} ».", "danger")
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    subj.name = name
    subj.short_label = short_label
    subj.coefficient = coef
    subj.min_score = min_s
    subj.max_score = max_s
    subj.reference_scale = ref_s
    subj.display_order = max(1, display_order)
    subj.include_in_average = include_in_average
    subj.allow_exemption = allow_exemption
    subj.is_active = is_active

    record_audit_log(
        "SUBJECT_UPDATE",
        f"Mise à jour de la matière '{subj.name}' dans {ac.name}",
        target_type="Subject",
        target_id=subj.id,
        commit=True,
    )
    flash(f"Matière « {subj.name} » enregistrée.", "success")
    return redirect(url_for("academics.class_subjects", class_id=ac.id))


@academics_bp.route("/matieres/<int:subject_id>/supprimer", methods=["POST"])
@permission_required("subjects.delete", module="subjects")
def delete_subject(subject_id: int):
    subj = db.get_or_404(Subject, subject_id)
    ac = subj.academic_class
    if not _user_can_delete_class_subjects(current_user, ac):
        record_audit_log(
            "ACCESS_DENIED",
            f"Suppression de matière refusée sur {subj.name} ({ac.name}) pour {current_user.username} ({current_user.role})",
            commit=True,
        )
        abort(403)

    if Grade.query.filter_by(subject_id=subj.id).first() is not None:
        flash(
            f"Impossible de supprimer « {subj.name } » : des notes ou saisies y sont déjà associées. "
            "Désactivez la matière pour préserver l'historique.",
            "danger",
        )
        return redirect(url_for("academics.class_subjects", class_id=ac.id))

    deleted_name = subj.name
    db.session.delete(subj)
    db.session.flush()
    record_audit_log(
        "SUBJECT_DELETE",
        f"Suppression de la matière '{deleted_name}' dans {ac.name}",
        target_type="Subject",
        target_id=subject_id,
        commit=True,
    )
    flash(f"Matière « {deleted_name} » supprimée.", "success")
    return redirect(url_for("academics.class_subjects", class_id=ac.id))


@academics_bp.route("/regles-et-appreciations", methods=["GET", "POST"])
@permission_required("subjects.view", module="subjects")
def policies_and_scales():
    all_years = get_accessible_years_query(current_user).all()
    year_id = request.args.get("year_id", type=int) or request.form.get("year_id", type=int)
    selected_year = db.session.get(SchoolYear, year_id) if year_id else get_selected_school_year()
    if selected_year and not user_can_access_establishment(current_user, selected_year.establishment_id):
        abort(403)

    year_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    establishment_cycle_options = (
        EducationalCycle.query.filter_by(establishment_id=selected_year.establishment_id or 1)
        .order_by(EducationalCycle.name)
        .all()
        if selected_year
        else []
    )

    raw_class_id = request.args.get("class_id")
    raw_cycle_id = request.args.get("cycle_id")
    if request.method == "POST":
        if raw_class_id is None:
            raw_class_id = request.form.get("class_id") or ""
        if raw_cycle_id is None:
            raw_cycle_id = request.form.get("cycle_id") or ""

    # Pour un enseignant titulaire, sélectionner par défaut sa classe sauf demande explicite d'une portée annuelle/cycle.
    default_teacher_class = (
        raw_class_id is None
        and raw_cycle_id is None
        and request.method == "GET"
        and is_strictly_scoped_teacher(current_user)
        and request.args.get("scope") not in {"year", "cycle"}
        and year_classes
    )
    if default_teacher_class:
        target_class = year_classes[0]
        target_class_id = target_class.id
    else:
        raw_class_str = (raw_class_id or "").strip()
        target_class_id = int(raw_class_str) if raw_class_str.isdigit() else None
        target_class = db.session.get(AcademicClass, target_class_id) if target_class_id else None
        if target_class and selected_year and target_class.school_year_id != selected_year.id:
            target_class = None
            target_class_id = None

    raw_cycle_str = (raw_cycle_id or "").strip()
    target_cycle_id = int(raw_cycle_str) if raw_cycle_str.isdigit() else None
    target_cycle = db.session.get(EducationalCycle, target_cycle_id) if target_cycle_id else None
    if target_cycle is not None and (
        selected_year is None
        or target_cycle.establishment_id != (selected_year.establishment_id or 1)
        or target_cycle not in establishment_cycle_options
    ):
        abort(400)
    if target_class is not None and target_cycle is not None:
        abort(400)

    if target_class is not None and not user_can_view_class(current_user, target_class.id):
        record_audit_log(
            "ACCESS_DENIED",
            f"Accès refusé aux barèmes de {target_class.name} pour {current_user.username} ({current_user.role_label})",
            commit=True,
        )
        abort(403)

    if target_class is not None:
        can_edit = user_can_manage_class_subjects(current_user, target_class)
    else:
        can_edit = (
            has_permission(current_user, "subjects.manage")
            and selected_year is not None
            and not selected_year.is_closed
        )

    inherited_cycle_policy = None
    resolved_class_cycle_id = None
    if target_class is not None:
        policy = CalculationPolicy.query.filter_by(
            school_year_id=selected_year.id,
            class_id=target_class.id,
            cycle_id=None,
        ).first()
        class_cycle_id = target_class.cycle_id
        if class_cycle_id is None and target_class.cycle_name:
            class_cycle = next(
                (cycle for cycle in establishment_cycle_options if cycle.name.strip().casefold() == target_class.cycle_name.strip().casefold()),
                None,
            )
            class_cycle_id = class_cycle.id if class_cycle else None
        resolved_class_cycle_id = class_cycle_id
        inherited_cycle_policy = (
            CalculationPolicy.query.filter_by(
                school_year_id=selected_year.id,
                class_id=None,
                cycle_id=class_cycle_id,
            ).first()
            if class_cycle_id
            else None
        )
        year_default_policy = CalculationPolicy.query.filter_by(
            school_year_id=selected_year.id,
            class_id=None,
            cycle_id=None,
        ).first()
        fallback_policy = inherited_cycle_policy or year_default_policy
    elif target_cycle is not None:
        policy = CalculationPolicy.query.filter_by(
            school_year_id=selected_year.id,
            class_id=None,
            cycle_id=target_cycle.id,
        ).first()
        year_default_policy = CalculationPolicy.query.filter_by(
            school_year_id=selected_year.id,
            class_id=None,
            cycle_id=None,
        ).first()
        fallback_policy = year_default_policy
    else:
        policy = CalculationPolicy.query.filter_by(
            school_year_id=selected_year.id,
            class_id=None,
            cycle_id=None,
        ).first() if selected_year else None
        year_default_policy = None
        fallback_policy = None
    display_policy = policy or fallback_policy
    scope_query = {
        "year_id": selected_year.id if selected_year else "",
        "class_id": target_class.id if target_class else "",
        "cycle_id": target_cycle.id if target_cycle else "",
    }

    scale_warnings: list[str] = []

    if request.method == "POST":
        if not can_edit or selected_year is None:
            record_audit_log(
                "ACCESS_DENIED",
                f"Modification des barèmes/règles refusée sur {request.path} (class_id={target_class_id}, cycle_id={target_cycle_id}) pour {current_user.username} ({current_user.role})",
                commit=True,
            )
            abort(403)

        if request.form.get("action") == "delete_override" and (target_class or target_cycle) and policy:
            deleted_scope = target_class.name if target_class else f"cycle {target_cycle.name}"
            db.session.delete(policy)
            record_audit_log(
                "POLICY_OVERRIDE_DELETE",
                f"Suppression de la règle spécifique de {deleted_scope}",
                commit=True,
            )
            if target_class:
                flash("La règle spécifique à la classe a été supprimée ; la règle de son cycle ou de l'année s'applique.", "info")
            else:
                flash("La règle spécifique au cycle a été supprimée ; la règle générale de l'année s'applique.", "info")
            return redirect(url_for("academics.policies_and_scales", **scope_query))

        try:
            gen_scale = _parse_dec(request.form.get("general_average_scale"), "Barème de moyenne générale")
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("academics.policies_and_scales", **scope_query))

        if gen_scale <= 0:
            flash("Le barème de moyenne générale doit être strictement positif.", "danger")
            return redirect(url_for("academics.policies_and_scales", **scope_query))

        decimal_places = request.form.get("decimal_places", type=int)
        if decimal_places is None or decimal_places not in (0, 1, 2, 3, 4):
            decimal_places = 2

        rounding_mode = request.form.get("rounding_mode") or ROUNDING_HALF_UP
        if rounding_mode not in ROUNDING_MODES:
            rounding_mode = ROUNDING_HALF_UP

        absence_policy = request.form.get("absence_policy") or ABSENCE_ZERO
        if absence_policy not in ABSENCE_POLICIES:
            absence_policy = ABSENCE_ZERO

        tie_mode = request.form.get("tie_breaking_mode") or TIE_COMPETITION
        if tie_mode not in TIE_MODES:
            tie_mode = TIE_COMPETITION

        annual_mode = request.form.get("annual_average_mode") or ANNUAL_SIMPLE
        if annual_mode not in ANNUAL_MODES:
            annual_mode = ANNUAL_SIMPLE

        annual_req_all = request.form.get("annual_require_all_periods") == "1"

        # Lecture des lignes de la grille des appréciations
        mins = request.form.getlist("scale_min[]")
        maxs = request.form.getlist("scale_max[]")
        labels = request.form.getlist("scale_label[]")
        raw_intervals: list[dict] = []
        for lo_s, hi_s, lb_s in zip(mins, maxs, labels):
            if not (lo_s.strip() or hi_s.strip() or lb_s.strip()):
                continue
            raw_intervals.append(
                {
                    "min_score": lo_s.strip().replace(",", "."),
                    "max_score": hi_s.strip().replace(",", "."),
                    "appreciation": lb_s.strip(),
                }
            )

        validation = validate_grading_scale_intervals(raw_intervals, gen_scale)
        if not validation.is_valid:
            for err in validation.errors:
                flash(err, "danger")
            return redirect(url_for("academics.policies_and_scales", **scope_query))

        if policy is None:
            policy = CalculationPolicy(
                school_year_id=selected_year.id,
                class_id=target_class.id if target_class else None,
                cycle_id=target_cycle.id if target_cycle else None,
                general_average_scale=gen_scale,
            )
            db.session.add(policy)
            db.session.flush()

        policy.general_average_scale = gen_scale
        policy.decimal_places = decimal_places
        policy.rounding_mode = rounding_mode
        policy.absence_policy = absence_policy
        policy.tie_breaking_mode = tie_mode
        policy.annual_average_mode = annual_mode
        policy.annual_require_all_periods = annual_req_all

        # Remplacement ordonné de la grille d'appréciations
        GradingScaleItem.query.filter_by(policy_id=policy.id).delete()
        sorted_intervals = sorted(
            raw_intervals,
            key=lambda it: (Decimal(it["min_score"]), Decimal(it["max_score"])),
        )
        for idx, item in enumerate(sorted_intervals, start=1):
            hi_dec = Decimal(item["max_score"])
            is_last = (idx == len(sorted_intervals)) and (hi_dec == gen_scale)
            db.session.add(
                GradingScaleItem(
                    policy_id=policy.id,
                    min_score=Decimal(item["min_score"]),
                    max_score=hi_dec,
                    appreciation=item["appreciation"][:100],
                    is_last_interval=is_last,
                    display_order=idx,
                )
            )

        scope_label = (
            target_class.name
            if target_class
            else (f"cycle {target_cycle.name}" if target_cycle else "Année entière")
        )
        record_audit_log(
            "CALCULATION_POLICY_SAVE",
            f"Enregistrement des règles de calcul et appréciations ({selected_year.label} - {scope_label})",
            target_type="CalculationPolicy",
            target_id=policy.id,
            commit=True,
        )
        for warn in validation.warnings:
            flash(warn, "warning")
        flash("Règles de calcul et grille des appréciations enregistrées avec succès.", "success")
        return redirect(url_for("academics.policies_and_scales", **scope_query))

    if display_policy is not None and display_policy.scale_items:
        chk = validate_grading_scale_intervals(
            [
                {
                    "min_score": str(it.min_score),
                    "max_score": str(it.max_score),
                    "appreciation": it.appreciation,
                }
                for it in display_policy.scale_items
            ],
            Decimal(str(display_policy.general_average_scale)),
        )
        scale_warnings = chk.warnings

    inherited_policy_source = ""
    if target_class is not None or target_cycle is not None:
        inherited_policy_source = f"règle générale de l'année ({selected_year.label})"
        if target_class is not None and inherited_cycle_policy is not None:
            inherited_cycle = target_class.educational_cycle or db.session.get(
                EducationalCycle,
                resolved_class_cycle_id,
            )
            if inherited_cycle is not None:
                inherited_policy_source = f"cycle {inherited_cycle.name}"

    return render_template(
        "academics/policies_scales.html",
        all_years=all_years,
        selected_year=selected_year,
        year_classes=year_classes,
        cycle_options=establishment_cycle_options,
        target_class=target_class,
        target_cycle=target_cycle,
        policy=display_policy,
        has_class_override=(policy is not None and target_class is not None),
        has_cycle_override=(policy is not None and target_cycle is not None),
        using_inherited_policy=(policy is None and fallback_policy is not None and (target_class is not None or target_cycle is not None)),
        inherited_policy_source=inherited_policy_source,
        scale_warnings=scale_warnings,
        can_edit=can_edit,
    )
