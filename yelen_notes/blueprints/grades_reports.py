"""Grade routes for reports."""

from __future__ import annotations
from yelen_notes.blueprints.grades_context import *  # noqa: F401,F403
from yelen_notes.blueprints.grades_context import (
    _is_post_primary_secondary_class,
    _is_primary_class,
)
from yelen_notes.services.class_titular_service import class_titular_display


def _render_secondary_subject_check_sheet(*, weighted_mode: bool):
    """Construit la fiche de vérification des moyennes ou des points pondérés."""
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    if not class_id or not period_id:
        return redirect(url_for("grades.grade_entry", class_id=class_id, period_id=period_id))

    academic_class = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if (
        academic_class.school_year_id != period.school_year_id
        or not _is_post_primary_secondary_class(academic_class)
        or not user_can_view_grade_class(current_user, academic_class.id)
        or is_subject_limited_teacher_for_class(current_user, academic_class)
    ):
        abort(403)

    results = compute_period_class_results(academic_class, period)
    subjects = [subject for subject in results.subjects if user_can_view_subject(current_user, subject)]
    if not subjects:
        abort(404)
    rows = results.active_rows
    weighted_totals = {}
    if weighted_mode:
        for row in rows:
            weighted_points = [
                row.subject_cells[subject.id].weighted_points
                for subject in subjects
                if row.subject_cells[subject.id].weighted_points is not None
            ]
            weighted_totals[row.enrollment.id] = (
                format_compact_decimal_fr(sum(weighted_points)) if weighted_points else "—"
            )
    settings = EstablishmentSettings.get_singleton()
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    cycle_profile = cycle_director_for(
        settings,
        cycle_name,
        establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or 1,
    )
    signatory = cycle_profile or {"title": "Responsable du cycle", "name": ""}
    return render_template(
        "grades/subject_average_check_sheet.html",
        settings=settings,
        academic_class=academic_class,
        period=period,
        subjects=subjects,
        rows=rows,
        weighted_totals=weighted_totals,
        weighted_mode=weighted_mode,
        signatory=signatory,
        signatory_configured=bool(cycle_profile and cycle_profile.get("name")),
        print_date=date.today(),
    )


@grades_bp.route("/notes/fiche-controle-moyennes")
@permission_required("grades.view", module="grades")
@permission_required("grades.print_results_sheet", module="grades")
def print_secondary_subject_averages():
    """Fiche de contrôle des moyennes saisies par discipline."""
    return _render_secondary_subject_check_sheet(weighted_mode=False)


@grades_bp.route("/notes/fiche-controle-notes-ponderees")
@permission_required("grades.view", module="grades")
@permission_required("grades.print_results_sheet", module="grades")
def print_secondary_weighted_scores():
    """Fiche de contrôle des notes pondérées et de leur total par élève."""
    return _render_secondary_subject_check_sheet(weighted_mode=True)


@grades_bp.route("/notes/repartition-moyennes")
@permission_required("grades.view", module="grades")
@permission_required("grades.print_results_sheet", module="grades")
def average_distribution_sheet():
    """Fiche A4 de répartition des élèves par tranche, par genre et par classe du cycle."""
    if is_multipostes_network_teacher(current_user):
        abort(403)

    selected_year = get_selected_school_year()
    accessible_classes = (
        get_accessible_grade_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )

    def cycle_name_for(academic_class):
        return (
            (academic_class.cycle_name or "").strip()
            or (academic_class.educational_cycle.name if academic_class.educational_cycle else "").strip()
            or "Cycle non renseigné"
        )

    cycle_groups = {}
    for academic_class in accessible_classes:
        label = cycle_name_for(academic_class)
        key = label.casefold()
        cycle_groups.setdefault(key, {"key": key, "label": label, "classes": []})["classes"].append(academic_class)
    cycles = sorted(cycle_groups.values(), key=lambda item: item["label"].casefold())

    requested_class_id = request.args.get("class_id", type=int)
    requested_class = None
    if requested_class_id:
        requested_class = next(
            (item for item in accessible_classes if item.id == requested_class_id),
            None,
        )
        if requested_class is None:
            abort(403)

    requested_cycle = (request.args.get("cycle_name") or "").strip()
    if requested_class is not None:
        inferred_cycle = cycle_name_for(requested_class)
        if requested_cycle and requested_cycle.casefold() != inferred_cycle.casefold():
            abort(403)
        requested_cycle = inferred_cycle
    selected_cycle = cycle_groups.get(requested_cycle.casefold()) if requested_cycle else None
    if requested_cycle and selected_cycle is None:
        abort(403)

    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=selected_year.id)
        .order_by(EvaluationPeriod.display_order)
        .all()
        if selected_year
        else []
    )
    period_id = request.args.get("period_id", type=int)
    selected_period = None
    if period_id:
        selected_period = next((item for item in periods if item.id == period_id), None)
        if selected_period is None:
            abort(403)

    selected_classes = selected_cycle["classes"] if selected_cycle else []
    if any(is_subject_limited_teacher_for_class(current_user, item) for item in selected_classes):
        abort(403)

    class_results = []
    if selected_cycle and selected_period:
        class_results = [
            compute_period_class_results(academic_class, selected_period)
            for academic_class in selected_classes
        ]
    max_general_scale = max(
        (item.general_scale for item in class_results),
        default=None,
    )
    general_scale_text = (
        format_compact_decimal_fr(max_general_scale)
        if max_general_scale is not None
        else ""
    )

    raw_mins = request.args.getlist("range_min")
    raw_maxes = request.args.getlist("range_max")
    range_values = [
        {"minimum": low, "maximum": high}
        for low, high in zip(raw_mins, raw_maxes)
    ]
    if not range_values:
        range_values = [{"minimum": "", "maximum": ""}]

    errors = []
    class_distributions = []
    summary = None
    submitted = "range_min" in request.args or "range_max" in request.args
    if submitted:
        if selected_cycle is None:
            errors.append("Sélectionnez un cycle.")
        if selected_period is None:
            errors.append("Sélectionnez un trimestre ou une période d’évaluation.")
        if len(raw_mins) != len(raw_maxes):
            errors.append("Chaque tranche doit avoir une moyenne minimale et maximale.")

        parsed_ranges = []
        max_scale = max_general_scale if max_general_scale is not None else Decimal("0")
        for index, (low_raw, high_raw) in enumerate(zip(raw_mins, raw_maxes), start=1):
            if not low_raw.strip() or not high_raw.strip():
                errors.append(f"Renseignez les deux bornes de la tranche {index}.")
                continue
            try:
                low = Decimal(low_raw.strip().replace(",", "."))
                high = Decimal(high_raw.strip().replace(",", "."))
            except InvalidOperation:
                errors.append(f"Les bornes de la tranche {index} doivent être des nombres valides.")
                continue
            if not low.is_finite() or not high.is_finite():
                errors.append(f"Les bornes de la tranche {index} doivent être des nombres finis.")
            elif low < 0 or high > max_scale:
                errors.append(
                    f"Les bornes de la tranche {index} doivent être comprises entre 0 et {format_compact_decimal_fr(max_scale)}."
                )
            elif low >= high:
                errors.append(f"La moyenne minimale de la tranche {index} doit être inférieure à la moyenne maximale.")
            else:
                parsed_ranges.append({"minimum": low, "maximum": high})

        parsed_ranges.sort(key=lambda item: (item["minimum"], item["maximum"]))
        for previous, current in zip(parsed_ranges, parsed_ranges[1:]):
            if current["minimum"] < previous["maximum"]:
                errors.append("Les tranches ne doivent pas se chevaucher.")
                break

        if parsed_ranges and selected_cycle and selected_period and not errors:
            scale_limit = max_general_scale or Decimal("0")
            if any(item["maximum"] > scale_limit for item in parsed_ranges):
                errors.append(
                    f"Les tranches doivent rester sur le barème général maximal du cycle (/ {format_compact_decimal_fr(scale_limit)})."
                )
            else:
                for results in class_results:
                    ranges = []
                    for index, item in enumerate(parsed_ranges):
                        low, high = item["minimum"], item["maximum"]
                        include_upper_bound = index == len(parsed_ranges) - 1
                        counts = {"F": 0, "M": 0, "X": 0}
                        for row in results.ranked_rows:
                            average = row.rounded_average
                            if average is None or average < low:
                                continue
                            if average < high or (include_upper_bound and average == high):
                                sex = row.enrollment.student.sex
                                counts[sex if sex in ("F", "M") else "X"] += 1
                        ranges.append({
                            "label": f"{format_compact_decimal_fr(low)} – {format_compact_decimal_fr(high)}",
                            "counts": counts,
                            "total": sum(counts.values()),
                            "include_upper_bound": include_upper_bound,
                        })

                    in_range_ids = set()
                    for row in results.ranked_rows:
                        average = row.rounded_average
                        if average is None:
                            continue
                        for index, item in enumerate(parsed_ranges):
                            if average >= item["minimum"] and (
                                average < item["maximum"]
                                or (index == len(parsed_ranges) - 1 and average == item["maximum"])
                            ):
                                in_range_ids.add(row.enrollment.id)
                                break

                    out_of_range = {"F": 0, "M": 0, "X": 0}
                    for row in results.ranked_rows:
                        if row.enrollment.id not in in_range_ids:
                            sex = row.enrollment.student.sex
                            out_of_range[sex if sex in ("F", "M") else "X"] += 1
                    missing_average = {"F": 0, "M": 0, "X": 0}
                    ranked_ids = {row.enrollment.id for row in results.ranked_rows}
                    for row in results.active_rows:
                        if row.enrollment.id not in ranked_ids:
                            sex = row.enrollment.student.sex
                            missing_average[sex if sex in ("F", "M") else "X"] += 1
                    in_range_by_sex = {
                        sex: sum(item["counts"][sex] for item in ranges)
                        for sex in ("F", "M", "X")
                    }
                    class_gender_totals = {"F": 0, "M": 0, "X": 0}
                    for row in results.active_rows:
                        sex = row.enrollment.student.sex
                        class_gender_totals[sex if sex in ("F", "M") else "X"] += 1
                    class_distributions.append({
                        "academic_class": results.academic_class,
                        "general_scale": format_compact_decimal_fr(results.general_scale),
                        "active_count": results.active_count,
                        "ranked_count": len(results.ranked_rows),
                        "in_range_count": len(in_range_ids),
                        "in_range_by_sex": in_range_by_sex,
                        "class_gender_totals": class_gender_totals,
                        "out_of_range": out_of_range,
                        "missing_average": missing_average,
                        "ranges": ranges,
                    })
                summary = {
                    "cycle_name": selected_cycle["label"],
                    "class_count": len(class_distributions),
                    "active_count": sum(item["active_count"] for item in class_distributions),
                    "generated_at": date.today(),
                }

    return render_template(
        "grades/average_distribution.html",
        cycles=cycles,
        selected_cycle=selected_cycle,
        periods=periods,
        selected_period=selected_period,
        range_values=range_values,
        class_distributions=class_distributions,
        summary=summary,
        general_scale_text=general_scale_text,
        errors=errors,
        submitted=submitted,
    )


@grades_bp.route("/notes/bilan-trimestriel")
@permission_required("grades.view", module="grades")
def class_period_balance():
    """Bilan de classe imprimable avec diagnostic pédagogique local et explicable."""
    if is_multipostes_network_teacher(current_user):
        abort(403)
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    if not class_id or not period_id:
        return redirect(url_for("grades.grade_entry", class_id=class_id, period_id=period_id))

    academic_class = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if (
        academic_class.school_year_id != period.school_year_id
        or not user_can_view_grade_class(current_user, academic_class.id)
        or is_subject_limited_teacher_for_class(current_user, academic_class)
    ):
        abort(403)

    results = compute_period_class_results(academic_class, period)
    previous_period = (
        EvaluationPeriod.query.filter(
            EvaluationPeriod.school_year_id == period.school_year_id,
            EvaluationPeriod.display_order < period.display_order,
        )
        .order_by(EvaluationPeriod.display_order.desc())
        .first()
    )
    previous_results = (
        compute_period_class_results(academic_class, previous_period)
        if previous_period is not None
        else None
    )
    analysis = analyze_class_period(results, previous_results)
    threshold = results.general_scale / 2
    student_rows = [*results.ranked_rows, *results.unranked_active_rows]
    summary_rows = []
    for sex, label in (("F", "Filles"), ("M", "Garçons")):
        students_of_sex = [
            row for row in results.active_rows if row.enrollment.student.sex == sex
        ]
        ranked_of_sex = [
            row for row in results.ranked_rows if row.enrollment.student.sex == sex
        ]
        summary_rows.append(
            {
                "label": label,
                "enrolled": len(students_of_sex),
                "composed": sum(row.entered_count > 0 for row in students_of_sex),
                "passed": sum(
                    row.rounded_average is not None and row.rounded_average >= threshold
                    for row in ranked_of_sex
                ),
            }
        )
    summary_rows.append(
        {
            "label": "Total",
            "enrolled": results.active_count,
            "composed": sum(row.entered_count > 0 for row in results.active_rows),
            "passed": results.pass_count,
        }
    )
    settings = EstablishmentSettings.get_singleton()
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    cycle_profile = cycle_director_for(
        settings,
        cycle_name,
        establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or 1,
    )
    cycle_signatory = {
        "role": cycle_profile["title"] if cycle_profile else "Responsable du cycle",
        "title": "",
        "name": cycle_profile["name"] if cycle_profile else "",
    }
    signatories = (
        [
            {"role": "Titulaire de la classe", "title": "", "name": class_titular_display(academic_class, fallback="Titulaire non renseigné")},
            cycle_signatory,
        ]
        if _is_primary_class(academic_class)
        else [cycle_signatory]
    )
    return render_template(
        "grades/class_period_balance.html",
        settings=settings,
        academic_class=academic_class,
        period=period,
        results=results,
        analysis=analysis,
        previous_period=previous_period,
        student_rows=student_rows,
        summary_rows=summary_rows,
        signatories=signatories,
        cycle_signatory_configured=bool(cycle_profile and cycle_profile.get("name")),
        issue_date=date.today(),
    )


@grades_bp.route("/notes/releve/imprimer")
@permission_required("grades.view", module="grades")
@permission_required("grades.print_results_sheet", module="grades")
def print_subject_grade_sheet():
    """Fiche imprimable par matière, ou relevé complet signé au primaire."""
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    subject_id = request.args.get("subject_id", type=int)
    print_all = request.args.get("all") == "1"
    if not class_id or not period_id or (not subject_id and not print_all):
        return redirect(url_for("grades.grade_entry", class_id=class_id, period_id=period_id))

    academic_class = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if academic_class.school_year_id != period.school_year_id:
        abort(403)

    if print_all:
        if not _is_primary_class(academic_class) or not user_can_view_grade_class(current_user, academic_class.id):
            abort(403)
        subjects = Subject.query.filter_by(class_id=academic_class.id, is_active=True).order_by(
            Subject.display_order, Subject.name
        ).all()
        if not subjects:
            abort(404)
        teacher_name = class_titular_display(academic_class, fallback="Titulaire non renseigné")
    else:
        subject = db.get_or_404(Subject, subject_id)
        if (
            subject.class_id != academic_class.id
            or not subject.is_active
            or not user_can_view_subject(current_user, subject)
        ):
            abort(403)
        subjects = [subject]
        teacher_name = (
            subject.titulaire.full_name if subject.titulaire
            else subject.teacher.full_name if subject.teacher
            else "Enseignant(e) non affecté(e)"
        )

    results = compute_period_class_results(academic_class, period)
    # Le relevé complet suit le classement; les dossiers incomplets restent à la fin.
    rows = (
        [*results.ranked_rows, *results.unranked_active_rows]
        if print_all
        else results.active_rows
    )
    recorded_count = sum(
        row.subject_cells[subj.id].status != "NON_SAISIE"
        for row in rows for subj in subjects
    )
    settings = EstablishmentSettings.get_singleton()
    return render_template(
        "grades/subject_grade_sheet.html",
        settings=settings,
        academic_class=academic_class,
        period=period,
        subjects=subjects,
        all_subjects=print_all,
        teacher_name=teacher_name,
        rows=rows,
        recorded_count=recorded_count,
    )


@grades_bp.route("/notes/releve-vierge/imprimer")
@permission_required("grades.view", module="grades")
@permission_required("grades.print_blank_sheet", module="grades")
def print_blank_subject_grade_sheet():
    """Fiche vierge par matière au secondaire, ou toutes matières au primaire."""
    class_id = request.args.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int)
    subject_id = request.args.get("subject_id", type=int)
    print_all = request.args.get("all") == "1"
    if not class_id or not period_id or (not subject_id and not print_all):
        return redirect(url_for("grades.grade_entry", class_id=class_id, period_id=period_id))

    academic_class = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)
    if academic_class.school_year_id != period.school_year_id:
        abort(403)

    if print_all:
        if not _is_primary_class(academic_class) or not user_can_view_grade_class(current_user, academic_class.id):
            abort(403)
        results = compute_period_class_results(academic_class, period)
        settings = EstablishmentSettings.get_singleton()
        subjects = results.subjects
        if not subjects:
            abort(404)
        return render_template(
            "grades/blank_primary_grade_sheet.html",
            settings=settings,
            academic_class=academic_class,
            period=period,
            subjects=subjects,
            rows=results.active_rows,
            teacher_name=class_titular_display(academic_class, fallback="Titulaire non renseigné"),
            girls_count=sum(row.enrollment.student.sex == "F" for row in results.active_rows),
            boys_count=sum(row.enrollment.student.sex == "M" for row in results.active_rows),
        )

    subject = db.get_or_404(Subject, subject_id)
    if (
        not _is_post_primary_secondary_class(academic_class)
        or subject.class_id != academic_class.id
        or not subject.is_active
        or not user_can_view_subject(current_user, subject)
    ):
        abort(403)

    results = compute_period_class_results(academic_class, period)
    settings = EstablishmentSettings.get_singleton()
    teacher_name = (
        subject.titulaire.full_name if subject.titulaire
        else subject.teacher.full_name if subject.teacher
        else "Enseignant(e) non affecté(e)"
    )
    return render_template(
        "grades/blank_subject_grade_sheet.html",
        settings=settings,
        academic_class=academic_class,
        period=period,
        subject=subject,
        rows=results.active_rows,
        teacher_name=teacher_name,
        girls_count=sum(row.enrollment.student.sex == "F" for row in results.active_rows),
        boys_count=sum(row.enrollment.student.sex == "M" for row in results.active_rows),
    )
