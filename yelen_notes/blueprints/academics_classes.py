"""Academic routes for classes."""

from __future__ import annotations
from yelen_notes.blueprints.academics_context import *  # noqa: F401,F403
from yelen_notes.blueprints.academics_context import (
    _available_establishment_cycles,
    _copyable_titulaire_id,
)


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
