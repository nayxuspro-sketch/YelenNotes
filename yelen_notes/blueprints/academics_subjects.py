"""Academic routes for subjects."""

from __future__ import annotations
from yelen_notes.blueprints.academics_context import *  # noqa: F401,F403
from yelen_notes.blueprints.academics_context import (
    _available_establishment_cycles,
    _copyable_titulaire_id,
    _parse_dec,
    _subject_level_options,
    _teachers_for_cycle,
    _titulars_for_cycle,
    _user_can_delete_class_subjects,
)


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
