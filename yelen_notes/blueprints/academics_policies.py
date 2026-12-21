"""Academic routes for policies."""

from __future__ import annotations
from yelen_notes.blueprints.academics_context import *  # noqa: F401,F403
from yelen_notes.blueprints.academics_context import (
    _parse_dec,
)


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
