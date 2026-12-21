"""Saisie individuelle/collective des notes, autosave AJAX CSRF/409, observations et historique (§8 CdC)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    ROLE_ADMIN,
    ROLE_DIRECTEUR,
    ROLE_ENSEIGNANT,
    STATUS_OUVERTE,
    AcademicClass,
    ClassEnrollment,
    CurriculumCoverageEntry,
    EvaluationPeriod,
    EstablishmentSettings,
    Grade,
    GradeHistory,
    PedagogicalResource,
    StudentPeriodObservation,
    Subject,
)
from yelen_notes.security import (
    any_permission_required,
    get_accessible_grade_classes_query,
    get_current_establishment_id,
    has_any_permission,
    is_multipostes_network_teacher,
    is_strictly_scoped_parent,
    has_permission,
    is_strictly_scoped_teacher,
    is_subject_limited_teacher_for_class,
    permission_required,
    record_audit_log,
    user_can_edit_grades,
    user_can_view_class,
    user_can_view_grade_class,
    user_can_view_subject,
)
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_period_class_results,
    format_compact_decimal_fr,
)
from yelen_notes.services.finance_service import financially_blocked_enrollment_ids, is_financially_blocked
from yelen_notes.services.grade_service import (
    GradeConflictError,
    GradeValidationError,
    format_grade_raw_input,
    save_student_observation,
    upsert_single_grade,
)
from yelen_notes.services.educational_cycles import cycle_director_for
from yelen_notes.services.offline_class_analysis import analyze_class_period
from yelen_notes.services.pedagogy_service import (
    build_remediation_signals,
    build_subject_progress,
    simulate_remediation_scenario,
)
from yelen_notes.services.pedagogical_library_service import PedagogicalLibraryError, resource_file_path
from yelen_notes.services.remediation_assistant_service import (
    build_remediation_plan,
    match_library_resources,
    normalize_tag,
)

grades_bp = Blueprint("grades", __name__)


def _class_cycle_label(academic_class: AcademicClass | None) -> str:
    if academic_class is None:
        return ""
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    return " ".join((cycle_name or "").casefold().replace("_", " ").replace("-", " ").split())


def _is_primary_class(academic_class: AcademicClass | None) -> bool:
    cycle_label = _class_cycle_label(academic_class)
    return ("primaire" in cycle_label or "primary" in cycle_label) and "post" not in cycle_label.split()


def _is_post_primary_secondary_class(academic_class: AcademicClass | None) -> bool:
    cycle_label = _class_cycle_label(academic_class)
    return ("post" in cycle_label.split() and "primaire" in cycle_label) or "secondaire" in cycle_label or "secondary" in cycle_label


def _resolve_class_and_period():
    selected_year = get_selected_school_year()
    classes = (
        get_accessible_grade_classes_query(current_user, selected_year.id).all()
        if selected_year
        else []
    )
    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=selected_year.id)
        .order_by(EvaluationPeriod.display_order)
        .all()
        if selected_year
        else []
    )

    class_id = request.args.get("class_id", type=int) or request.form.get("class_id", type=int)
    period_id = request.args.get("period_id", type=int) or request.form.get("period_id", type=int)

    selected_class = next((c for c in classes if c.id == class_id), None) if class_id else None
    if selected_class is None and classes:
        selected_class = classes[0]

    selected_period = next((p for p in periods if p.id == period_id), None) if period_id else None
    if selected_period is None and periods:
        open_periods = [p for p in periods if p.status == STATUS_OUVERTE]
        selected_period = open_periods[0] if open_periods else periods[0]

    return selected_year, classes, periods, selected_class, selected_period


@grades_bp.route("/notes")
@permission_required("grades.view", module="grades")
def grade_entry():
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    subject_filter_id = request.args.get("subject_id", type=int)
    only_missing = request.args.get("missing") == "1"
    search_q = (request.args.get("q") or "").strip().lower()

    can_edit = False
    edit_lock_reason = ""
    results = None
    subject_limited = bool(
        selected_class and is_subject_limited_teacher_for_class(current_user, selected_class)
    )
    all_subjects: list[Subject] = []
    displayed_subjects: list[Subject] = []
    grade_inputs: dict[tuple[int, int], tuple[str, int]] = {}
    displayed_rows = []

    if selected_class and selected_period:
        can_edit, edit_lock_reason = user_can_edit_grades(
            current_user, selected_class, selected_period
        )
        results = compute_period_class_results(selected_class, selected_period)
        all_subjects = [subject for subject in results.subjects if user_can_view_subject(current_user, subject)]
        if subject_filter_id:
            displayed_subjects = [s for s in all_subjects if s.id == subject_filter_id]
            if subject_limited and not displayed_subjects:
                abort(403)
        else:
            displayed_subjects = list(all_subjects)

        enr_ids = [r.enrollment.id for r in results.active_rows]
        subj_ids = [s.id for s in all_subjects]
        if enr_ids and subj_ids:
            grades_list = Grade.query.filter(
                Grade.period_id == selected_period.id,
                Grade.enrollment_id.in_(enr_ids),
                Grade.subject_id.in_(subj_ids),
            ).all()
            for g in grades_list:
                grade_inputs[(g.enrollment_id, g.subject_id)] = (
                    format_grade_raw_input(g),
                    g.version,
                )

        for row in results.active_rows:
            if search_q:
                st = row.enrollment.student
                hay = f"{row.enrollment.roll_number} {st.last_name} {st.first_names} {st.unique_code}".lower()
                if search_q not in hay:
                    continue
            if only_missing:
                if subject_filter_id:
                    cell = row.subject_cells.get(subject_filter_id)
                    if cell and cell.status != "NON_SAISIE":
                        continue
                elif subject_limited:
                    if not any(
                        (cell := row.subject_cells.get(subject.id)) is not None
                        and cell.status == "NON_SAISIE"
                        and subject.include_in_average
                        for subject in displayed_subjects
                    ):
                        continue
                elif row.missing_count == 0:
                    continue
            displayed_rows.append(row)

    return render_template(
        "grades/entry.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        all_subjects=all_subjects,
        displayed_subjects=displayed_subjects,
        subject_filter_id=subject_filter_id,
        only_missing=only_missing,
        search_q=search_q,
        results=results,
        displayed_rows=displayed_rows,
        grade_inputs=grade_inputs,
        can_edit=can_edit,
        edit_lock_reason=edit_lock_reason,
        subject_limited=subject_limited,
        primary_class=_is_primary_class(selected_class),
        secondary_class=_is_post_primary_secondary_class(selected_class),
    )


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
            {"role": "Titulaire de la classe", "title": "", "name": academic_class.titulaire_name},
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
        teacher_name = academic_class.titulaire_name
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
            teacher_name=academic_class.titulaire_name or "Titulaire non renseigné",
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


@grades_bp.route("/notes/progression-remediation")
@any_permission_required("grades.view", "bulletins.view", module="grades")
def progress_remediation():
    """Repères transparents de progression et pistes imprimables, sans diagnostic automatisé."""
    if is_multipostes_network_teacher(current_user):
        abort(403)
    if is_strictly_scoped_parent(current_user):
        return redirect(url_for("operations.parent_portal"))

    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    previous_period = None
    subject_progress = []
    signals = []
    scenario = None
    scenario_error = None
    scenario_gain_raw = request.args.get("scenario_gain", "10")
    try:
        scenario_gain = Decimal(scenario_gain_raw.strip().replace(",", "."))
        if not scenario_gain.is_finite() or scenario_gain < 0 or scenario_gain > Decimal("50"):
            raise InvalidOperation
    except (InvalidOperation, AttributeError):
        scenario_gain = None
        scenario_error = "Saisissez un gain hypothétique entre 0 et 50 points."

    if selected_class is not None and selected_period is not None:
        limited_subject_ids = (
            {
                subject.id
                for subject in selected_class.subjects
                if user_can_view_subject(current_user, subject)
            }
            if is_subject_limited_teacher_for_class(current_user, selected_class)
            else None
        )
        ordered_periods = [p for p in periods if p.school_year_id == selected_period.school_year_id]
        period_index = next((i for i, period in enumerate(ordered_periods) if period.id == selected_period.id), -1)
        if period_index > 0:
            previous_period = ordered_periods[period_index - 1]
        current_results = compute_period_class_results(selected_class, selected_period)
        previous_results = (
            compute_period_class_results(selected_class, previous_period)
            if previous_period is not None
            else None
        )
        subject_progress = build_subject_progress(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        signals = build_remediation_signals(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        if scenario_gain is not None:
            scenario = simulate_remediation_scenario(
                current_results,
                expected_gain_points=scenario_gain,
                subject_ids=limited_subject_ids,
            )

    return render_template(
        "grades/progress_remediation.html",
        settings=EstablishmentSettings.get_singleton(),
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        previous_period=previous_period,
        subject_progress=subject_progress,
        signals=signals,
        scenario=scenario,
        scenario_gain_raw=scenario_gain_raw,
        scenario_error=scenario_error,
    )


def _remediation_assistant_context() -> dict:
    """Construit des pistes transparentes depuis les notes et la bibliothèque de l'établissement."""
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    requested_class_id = request.args.get("class_id", type=int)
    requested_period_id = request.args.get("period_id", type=int)
    if requested_class_id is not None and (
        selected_class is None or selected_class.id != requested_class_id
    ):
        abort(404)
    if requested_period_id is not None and (
        selected_period is None or selected_period.id != requested_period_id
    ):
        abort(404)
    previous_period = None
    advice_items = []
    if selected_class is not None and selected_period is not None:
        if selected_class.school_year_id != selected_period.school_year_id:
            abort(404)
        if not user_can_view_grade_class(current_user, selected_class.id):
            abort(404)
        limited_subject_ids = (
            {
                subject.id
                for subject in selected_class.subjects
                if user_can_view_subject(current_user, subject)
            }
            if is_subject_limited_teacher_for_class(current_user, selected_class)
            else None
        )
        ordered_periods = [item for item in periods if item.school_year_id == selected_period.school_year_id]
        period_index = next((index for index, item in enumerate(ordered_periods) if item.id == selected_period.id), -1)
        if period_index > 0:
            previous_period = ordered_periods[period_index - 1]
        current_results = compute_period_class_results(selected_class, selected_period)
        previous_results = (
            compute_period_class_results(selected_class, previous_period)
            if previous_period is not None
            else None
        )
        signals = build_remediation_signals(
            current_results, previous_results, subject_ids=limited_subject_ids
        )
        coverage_rows = CurriculumCoverageEntry.query.filter_by(
            class_id=selected_class.id, status="TO_REVIEW"
        ).all()
        topics_by_subject: dict[int, list[str]] = {}
        for entry in coverage_rows:
            topics_by_subject.setdefault(entry.subject_id, []).append(entry.topic)
        resources = PedagogicalResource.query.filter_by(
            establishment_id=get_current_establishment_id(current_user)
        ).order_by(PedagogicalResource.title, PedagogicalResource.id).all()
        subjects_by_name = {
            normalize_tag(subject.name): subject
            for subject in selected_class.subjects
            if limited_subject_ids is None or subject.id in limited_subject_ids
        }
        level_labels = (selected_class.level_label, selected_class.name)
        for signal in signals:
            subject = subjects_by_name.get(normalize_tag(signal.subject_name))
            review_topics = topics_by_subject.get(subject.id, []) if subject else []
            advice_items.append({
                "signal": signal,
                "plan": build_remediation_plan(signal),
                "resources": match_library_resources(
                    resources,
                    level_labels=level_labels,
                    subject_name=signal.subject_name,
                    review_topics=review_topics,
                ),
            })

    return {
        "selected_year": selected_year,
        "classes": classes,
        "periods": periods,
        "selected_class": selected_class,
        "selected_period": selected_period,
        "previous_period": previous_period,
        "advice_items": advice_items,
        "generated_on": date.today(),
    }


@grades_bp.route("/notes/assistant-remediation")
@permission_required("grades.view", module="grades")
@permission_required("grades.remediation_assistant.view", module="grades")
def remediation_assistant():
    """Assistant local à règles explicites; les décisions et actions restent à l'enseignant."""
    context = _remediation_assistant_context()
    return render_template("grades/remediation_assistant.html", **context)


@grades_bp.route("/notes/assistant-remediation/ressource/<int:resource_id>")
@permission_required("grades.view", module="grades")
@permission_required("grades.remediation_assistant.view", module="grades")
def remediation_assistant_resource(resource_id: int):
    """Télécharge seulement une ressource recommandée pour une classe accessible et sa période."""
    context = _remediation_assistant_context()
    selected_class = context["selected_class"]
    selected_period = context["selected_period"]
    if selected_class is None or selected_period is None:
        abort(404)
    recommended = any(
        match.resource.id == resource_id
        for item in context["advice_items"]
        for match in item["resources"]
    )
    if not recommended:
        abort(404)
    resource = PedagogicalResource.query.filter_by(
        id=resource_id,
        establishment_id=get_current_establishment_id(current_user),
    ).first_or_404()
    try:
        path = resource_file_path(
            current_app.config["RUNTIME_PATHS"],
            resource.establishment_id,
            resource.storage_key,
        )
    except PedagogicalLibraryError:
        abort(404)
    if not path.is_file():
        abort(404)
    response = send_file(
        path,
        mimetype=resource.media_type,
        as_attachment=True,
        download_name=resource.original_filename,
        conditional=True,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@grades_bp.route("/notes/api/cellule", methods=["POST"])
@any_permission_required("grades.create", "grades.update", module="grades")
def api_save_cell():
    """API JSON d'enregistrement unitaire rapide avec contrôle CSRF, barème et conflit multiposte."""
    payload = request.get_json(silent=True) or {}
    enrollment_id = payload.get("enrollment_id")
    period_id = payload.get("period_id")
    subject_id = payload.get("subject_id")
    raw_value = payload.get("value", "")
    expected_version = payload.get("version")
    force_overwrite = bool(payload.get("force", False))

    try:
        enrollment = db.session.get(ClassEnrollment, int(enrollment_id))
        period = db.session.get(EvaluationPeriod, int(period_id))
        subject = db.session.get(Subject, int(subject_id))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Identifiants de cellule invalides."}), 400

    if not enrollment or not period or not subject:
        return jsonify({"ok": False, "error": "Élève, période ou matière introuvable."}), 404
    if subject.class_id != enrollment.class_id:
        return jsonify({"ok": False, "error": "Cette matière ne correspond pas à la classe de l'élève."}), 403
    if is_subject_limited_teacher_for_class(current_user, enrollment.academic_class) and not user_can_view_subject(current_user, subject):
        return jsonify({"ok": False, "error": "Vous ne pouvez saisir que les notes des matières qui vous sont affectées."}), 403
    if is_financially_blocked(enrollment.id):
        return jsonify({"ok": False, "error": "Saisie bloquée : aucun paiement de scolarité n'a été enregistré pour cet élève."}), 403

    allowed, reason = user_can_edit_grades(current_user, enrollment.academic_class, period)
    if not allowed:
        return jsonify({"ok": False, "error": reason}), 403

    exp_ver_int = None
    if expected_version not in (None, ""):
        try:
            exp_ver_int = int(expected_version)
        except (TypeError, ValueError):
            exp_ver_int = None

    try:
        grade, _ = upsert_single_grade(
            enrollment=enrollment,
            period=period,
            subject=subject,
            raw_input=str(raw_value),
            actor=current_user,
            expected_version=exp_ver_int,
            force_overwrite=force_overwrite,
            commit=True,
        )
    except GradeConflictError as conflict:
        db.session.rollback()
        return (
            jsonify(
                {
                    "ok": False,
                    "conflict": True,
                    "error": str(conflict),
                    "current_version": conflict.current_version,
                    "current_display": conflict.current_display,
                    "updated_by": conflict.updated_by,
                }
            ),
            409,
        )
    except GradeValidationError as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 400

    # Recalcul de la ligne de l'élève pour rafraîchir instantanément son état / moyenne provisoire
    results = compute_period_class_results(enrollment.academic_class, period)
    st_row = results.all_rows_by_enrollment.get(enrollment.id)
    response = {
        "ok": True,
        "normalized_input": format_grade_raw_input(grade),
        "status": grade.status,
        "version": grade.version,
    }
    if is_subject_limited_teacher_for_class(current_user, enrollment.academic_class):
        own_subjects = [subject for subject in results.subjects if user_can_view_subject(current_user, subject)]
        entered_count = sum(
            1
            for subject in own_subjects
            if st_row and st_row.subject_cells[subject.id].status != "NON_SAISIE"
        )
        response["subject_summary"] = {"entered_count": entered_count, "subject_count": len(own_subjects)}
    else:
        response["student_summary"] = {
            "is_complete": st_row.is_complete if st_row else False,
            "missing_count": st_row.missing_count if st_row else 0,
            "display_average": st_row.display_average if st_row else "—",
            "display_total_points": (
                format_compact_decimal_fr(st_row.total_weighted_points)
                if st_row else "—"
            ),
            "rank_label": st_row.rank_label if st_row else "—",
            "unranked_reason": st_row.unranked_reason if st_row else "",
        }
    return jsonify(response)


@grades_bp.route("/notes/enregistrer-grille", methods=["POST"])
@any_permission_required("grades.create", "grades.update", module="grades")
def save_grid_form():
    """Enregistrement groupé explicite du formulaire complet de notes (§8.2 CdC)."""
    class_id = request.form.get("class_id", type=int)
    period_id = request.form.get("period_id", type=int)
    subject_filter_id = request.form.get("subject_id", type=int)

    ac = db.get_or_404(AcademicClass, class_id)
    period = db.get_or_404(EvaluationPeriod, period_id)

    allowed, reason = user_can_edit_grades(current_user, ac, period)
    if not allowed:
        flash(reason, "danger")
        return redirect(url_for("grades.grade_entry", class_id=ac.id, period_id=period.id))

    subjects = [
        subject
        for subject in Subject.query.filter_by(class_id=ac.id, is_active=True).all()
        if not is_subject_limited_teacher_for_class(current_user, ac)
        or user_can_view_subject(current_user, subject)
    ]
    subj_map = {s.id: s for s in subjects}
    active_enrollments = [e for e in ac.enrollments if e.is_active]
    blocked_ids = financially_blocked_enrollment_ids([enrollment.id for enrollment in active_enrollments])
    enr_map = {e.id: e for e in active_enrollments if e.id not in blocked_ids}

    changed_count = 0
    errors: list[str] = []
    conflicts: list[str] = []

    for key, raw_val in request.form.items():
        if not key.startswith("cell_"):
            continue
        parts = key.split("_")
        if len(parts) != 3 or not (parts[1].isdigit() and parts[2].isdigit()):
            continue
        enr_id = int(parts[1])
        subj_id = int(parts[2])
        enr = enr_map.get(enr_id)
        subj = subj_map.get(subj_id)
        if not enr or not subj:
            continue

        ver_raw = request.form.get(f"ver_{enr_id}_{subj_id}", "")
        exp_ver = int(ver_raw) if ver_raw.isdigit() else None
        try:
            _, changed = upsert_single_grade(
                enrollment=enr,
                period=period,
                subject=subj,
                raw_input=raw_val,
                actor=current_user,
                expected_version=exp_ver,
                commit=False,
            )
            if changed:
                changed_count += 1
        except GradeConflictError as cf:
            conflicts.append(f"{enr.student.full_name} ({subj.name}) : {cf}")
        except GradeValidationError as ve:
            errors.append(f"{enr.student.full_name} — {ve}")

    if errors or conflicts:
        db.session.rollback()
        for err in errors[:10]:
            flash(err, "danger")
        for cf_msg in conflicts[:10]:
            flash(cf_msg, "warning")
    else:
        if changed_count > 0:
            record_audit_log(
                "GRADE_BATCH_SAVE",
                f"Enregistrement groupé de {changed_count} note(s) dans {ac.name} ({period.name})",
                target_type="AcademicClass",
                target_id=ac.id,
                commit=False,
            )
        db.session.commit()
        flash(f"Enregistrement terminé ({changed_count} cellule(s) modifiée(s)).", "success")

    return redirect(
        url_for(
            "grades.grade_entry",
            class_id=ac.id,
            period_id=period.id,
            subject_id=subject_filter_id or None,
        )
    )


@grades_bp.route("/notes/observations", methods=["GET", "POST"])
@permission_required("grades.view", module="grades")
def period_observations():
    if is_multipostes_network_teacher(current_user):
        abort(403)
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    if selected_class and is_subject_limited_teacher_for_class(current_user, selected_class):
        abort(403)
    scope = request.args.get("scope") or request.form.get("scope") or "PERIODE"
    if scope not in ("PERIODE", "ANNUEL"):
        scope = "PERIODE"

    can_edit = False
    blocked_ids = financially_blocked_enrollment_ids(
        [enrollment.id for enrollment in selected_class.enrollments]
    ) if selected_class else set()
    can_validate_director = has_permission(current_user, "grades.validate")
    if selected_class:
        if scope == "ANNUEL":
            can_edit = (
                has_any_permission(current_user, "grades.create", "grades.update")
                and user_can_view_class(current_user, selected_class.id)
                and not selected_class.school_year.is_closed
            )
        elif selected_period:
            can_edit, _ = user_can_edit_grades(current_user, selected_class, selected_period)

    if request.method == "POST" and selected_class:
        if not can_edit:
            abort(403)
        for enr in selected_class.enrollments:
            if not enr.is_active or enr.id in blocked_ids:
                continue
            t_obs = request.form.get(f"t_obs_{enr.id}")
            d_obs = (
                request.form.get(f"d_obs_{enr.id}")
                if can_validate_director
                else None
            )
            mention = request.form.get(f"mention_{enr.id}")
            if not can_validate_director:
                # Préserver l'observation éventuelle du directeur
                existing = StudentPeriodObservation.query.filter_by(
                    enrollment_id=enr.id,
                    period_id=(selected_period.id if scope == "PERIODE" and selected_period else None),
                    scope=scope,
                ).first()
                d_obs = existing.director_observation if existing else None

            save_student_observation(
                enrollment=enr,
                period=selected_period if scope == "PERIODE" else None,
                scope=scope,
                teacher_observation=t_obs,
                director_observation=d_obs,
                honors_mention=mention,
                actor=current_user,
                commit=False,
            )
            if scope == "ANNUEL" and has_permission(current_user, "bulletins.validate"):
                dec = (request.form.get(f"decision_{enr.id}") or "").strip()
                enr.annual_decision = dec[:40] or None

        record_audit_log(
            "OBSERVATIONS_SAVE",
            f"Enregistrement des appréciations/observations ({scope}) pour {selected_class.name}",
            target_type="AcademicClass",
            target_id=selected_class.id,
            commit=True,
        )
        flash("Les observations de bulletins ont été enregistrées.", "success")
        return redirect(
            url_for(
                "grades.period_observations",
                class_id=selected_class.id,
                period_id=selected_period.id if selected_period else None,
                scope=scope,
            )
        )

    obs_by_enrollment: dict[int, StudentPeriodObservation] = {}
    active_enrollments = []
    computed_results = None
    student_results_by_enrollment = {}
    if selected_class:
        active_enrollments = [e for e in selected_class.enrollments if e.is_active and e.id not in blocked_ids]
        enr_ids = [e.id for e in active_enrollments]
        if enr_ids:
            q = StudentPeriodObservation.query.filter(
                StudentPeriodObservation.enrollment_id.in_(enr_ids),
                StudentPeriodObservation.scope == scope,
            )
            if scope == "PERIODE" and selected_period:
                q = q.filter(StudentPeriodObservation.period_id == selected_period.id)
            for item in q.all():
                obs_by_enrollment[item.enrollment_id] = item

        if scope == "ANNUEL":
            computed_results = compute_annual_class_results(selected_class, periods)
            student_results_by_enrollment = computed_results.all_rows_by_enrollment
        elif selected_period:
            computed_results = compute_period_class_results(selected_class, selected_period)
            student_results_by_enrollment = computed_results.all_rows_by_enrollment

    return render_template(
        "grades/observations.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        scope=scope,
        active_enrollments=active_enrollments,
        obs_by_enrollment=obs_by_enrollment,
        computed_results=computed_results,
        student_results_by_enrollment=student_results_by_enrollment,
        can_edit=can_edit,
    )


@grades_bp.route("/notes/historique")
@permission_required("grades.view", module="grades")
def grade_history_view():
    """Consultation de l'historique horodaté des saisies et corrections de notes (§8.2 CdC)."""
    if is_multipostes_network_teacher(current_user):
        abort(403)
    selected_year, classes, periods, selected_class, selected_period = _resolve_class_and_period()
    entries = []
    enr_lookup = {}
    subj_lookup = {}

    if selected_class and selected_period:
        if not user_can_view_grade_class(current_user, selected_class.id):
            abort(403)
        blocked_ids = financially_blocked_enrollment_ids([e.id for e in selected_class.enrollments])
        enr_lookup = {e.id: e for e in selected_class.enrollments if e.id not in blocked_ids}
        subj_lookup = {
            subject.id: subject
            for subject in selected_class.subjects
            if user_can_view_subject(current_user, subject)
        }
        if enr_lookup and subj_lookup:
            entries = (
                GradeHistory.query.filter(
                    GradeHistory.period_id == selected_period.id,
                    GradeHistory.enrollment_id.in_(list(enr_lookup.keys())),
                    GradeHistory.subject_id.in_(list(subj_lookup.keys())),
                )
                .order_by(GradeHistory.changed_at.desc(), GradeHistory.id.desc())
                .limit(300)
                .all()
            )

    return render_template(
        "grades/history.html",
        selected_year=selected_year,
        classes=classes,
        periods=periods,
        selected_class=selected_class,
        selected_period=selected_period,
        entries=entries,
        enr_lookup=enr_lookup,
        subj_lookup=subj_lookup,
    )
