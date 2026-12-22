"""Settings routes for periods."""

from __future__ import annotations
from yelen_notes.blueprints.settings_context import *  # noqa: F401,F403
from yelen_notes.blueprints.settings_context import (
    _parse_optional_date,
)


@settings_bp.route("/periodes", methods=["GET", "POST"])
@permission_required("evaluations.view", module="evaluations")
def periods():
    all_years = get_accessible_years_query(current_user).all()
    year_id = request.args.get("year_id", type=int) or request.form.get("year_id", type=int)
    selected_year = db.session.get(SchoolYear, year_id) if year_id else get_selected_school_year()
    if selected_year and not user_can_access_establishment(current_user, selected_year.establishment_id):
        abort(403)
    can_create_period = bool(
        selected_year
        and not selected_year.is_closed
        and has_any_permission(current_user, "evaluations.create", "periods.create")
        and (
            not is_strictly_scoped_teacher(current_user)
            or user_can_modify_year_periods(current_user, selected_year)
        )
    )
    can_modify_periods = user_can_modify_year_periods(current_user, selected_year)
    can_open_periods = bool(
        selected_year and not selected_year.is_closed and has_permission(current_user, "evaluations.validate")
    )
    can_close_periods = user_can_close_year_periods(current_user, selected_year)

    if request.method == "POST":
        if not can_create_period or selected_year is None:
            abort(403)
        if selected_year.is_closed:
            flash("Cette année scolaire est clôturée : impossible d'y ajouter une période.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))

        name = (request.form.get("name") or "").strip()
        short_code = (request.form.get("short_code") or "").strip()
        display_order = request.form.get("display_order", type=int)
        status = (request.form.get("status") or STATUS_OUVERTE).strip().upper()
        if status not in LIFECYCLE_STATUSES:
            status = STATUS_BROUILLON

        try:
            weight = Decimal((request.form.get("annual_weight") or "1").replace(",", "."))
            start_d = _parse_optional_date(request.form.get("start_date"))
            end_d = _parse_optional_date(request.form.get("end_date"))
        except (InvalidOperation, ValueError):
            flash("Poids annuel ou dates invalides.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))

        if not name or not short_code:
            flash("L'intitulé et le code court de la période sont obligatoires.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))
        if weight <= 0:
            flash("Le poids annuel de la période doit être strictement positif.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))
        if start_d and end_d and start_d > end_d:
            flash("La date de début ne peut pas être postérieure à la date de fin.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))

        if not display_order or display_order <= 0:
            max_ord = (
                db.session.query(db.func.max(EvaluationPeriod.display_order))
                .filter_by(school_year_id=selected_year.id)
                .scalar()
            )
            display_order = (int(max_ord) + 1) if max_ord else 1

        if EvaluationPeriod.query.filter_by(school_year_id=selected_year.id, name=name).first():
            flash(f"Une période nommée « {name} » existe déjà pour cette année.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))
        if EvaluationPeriod.query.filter_by(
            school_year_id=selected_year.id, display_order=display_order
        ).first():
            flash(f"L'ordre d'affichage {display_order} est déjà utilisé.", "danger")
            return redirect(url_for("settings.periods", year_id=selected_year.id))

        p = EvaluationPeriod(
            school_year_id=selected_year.id,
            name=name,
            short_code=short_code[:20],
            display_order=display_order,
            annual_weight=weight,
            start_date=start_d,
            end_date=end_d,
            status=status,
        )
        db.session.add(p)
        db.session.flush()
        record_audit_log(
            "PERIOD_CREATE",
            f"Création de la période '{p.name}' ({p.status}) pour {selected_year.label}",
            target_type="EvaluationPeriod",
            target_id=p.id,
            commit=True,
        )
        flash(f"Période « {p.name} » enregistrée.", "success")
        return redirect(url_for("settings.periods", year_id=selected_year.id))

    periods_list = (
        EvaluationPeriod.query.filter_by(school_year_id=selected_year.id)
        .order_by(EvaluationPeriod.display_order)
        .all()
        if selected_year
        else []
    )
    return render_template(
        "settings/periods.html",
        all_years=all_years,
        selected_year=selected_year,
        periods=periods_list,
        can_edit=can_create_period,
        can_create_period=can_create_period,
        can_modify_periods=can_modify_periods,
        can_open_periods=can_open_periods,
        can_close_periods=can_close_periods,
        can_validate_periods=can_open_periods,
    )


@settings_bp.route("/periodes/<int:period_id>/statut", methods=["POST"])
@any_permission_required("evaluations.validate", "periods.close", module="evaluations")
def change_period_status(period_id: int):
    period = db.get_or_404(EvaluationPeriod, period_id)
    school_year = period.school_year
    if not user_can_access_establishment(current_user, school_year.establishment_id):
        abort(403)
    if school_year.is_closed:
        if is_strictly_scoped_teacher(current_user):
            from yelen_notes.models import AcademicClass, TeacherClassAssignment

            has_year_class = (
                TeacherClassAssignment.query.join(
                    AcademicClass, TeacherClassAssignment.class_id == AcademicClass.id
                )
                .filter(
                    TeacherClassAssignment.user_id == current_user.id,
                    TeacherClassAssignment.can_edit_grades.is_(True),
                    AcademicClass.school_year_id == school_year.id,
                )
                .first()
                is not None
            )
            if not has_year_class:
                abort(403)
        flash("L'année scolaire est clôturée : le statut des périodes est figé.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    new_status = (request.form.get("status") or "").strip().upper()
    if new_status not in LIFECYCLE_STATUSES:
        flash("Statut de période invalide.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    if new_status == STATUS_CLOTUREE:
        if not user_can_close_year_periods(current_user, school_year):
            record_audit_log(
                "ACCESS_DENIED",
                f"Tentative non autorisée de clôture de la période '{period.name}' ({school_year.label}) par {current_user.username}",
                module="evaluations",
                target_type="EvaluationPeriod",
                target_id=period.id,
                status="REFUSED",
                commit=True,
            )
            abort(403)
    else:
        if not has_permission(current_user, "evaluations.validate"):
            record_audit_log(
                "ACCESS_DENIED",
                f"Tentative non autorisée de réouverture/changement de statut ({new_status}) de la période '{period.name}' ({school_year.label}) par {current_user.username}",
                module="evaluations",
                target_type="EvaluationPeriod",
                target_id=period.id,
                status="REFUSED",
                commit=True,
            )
            abort(403)

    old_status = period.status
    period.status = new_status
    if new_status == STATUS_CLOTUREE:
        period.closed_at = utcnow_naive()
        period.closed_by_id = current_user.id
    else:
        period.closed_at = None

    record_audit_log(
        "PERIOD_STATUS_CHANGE",
        f"Changement de statut de la période '{period.name}' ({school_year.label}) : {old_status} -> {new_status}",
        module="evaluations",
        target_type="EvaluationPeriod",
        target_id=period.id,
        commit=True,
    )
    flash(f"Statut de « {period.name} » mis à jour : {new_status}.", "success")
    return redirect(url_for("settings.periods", year_id=school_year.id))


@settings_bp.route("/periodes/<int:period_id>/modifier", methods=["POST"])
@any_permission_required("evaluations.update", "periods.update", module="evaluations")
def update_period(period_id: int):
    period = db.get_or_404(EvaluationPeriod, period_id)
    school_year = period.school_year
    if not user_can_access_establishment(current_user, school_year.establishment_id):
        abort(403)
    if school_year.is_closed:
        if is_strictly_scoped_teacher(current_user):
            # Si l'enseignant n'est même pas titulaire d'une classe de cette année, refuser 403
            from yelen_notes.models import AcademicClass, TeacherClassAssignment

            has_year_class = (
                TeacherClassAssignment.query.join(
                    AcademicClass, TeacherClassAssignment.class_id == AcademicClass.id
                )
                .filter(
                    TeacherClassAssignment.user_id == current_user.id,
                    TeacherClassAssignment.can_edit_grades.is_(True),
                    AcademicClass.school_year_id == school_year.id,
                )
                .first()
                is not None
            )
            if not has_year_class:
                abort(403)
        flash("Impossible de modifier une période d'une année clôturée.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    if not user_can_modify_year_periods(current_user, school_year):
        record_audit_log(
            "ACCESS_DENIED",
            f"Tentative non autorisée de modification de la période '{period.name}' ({school_year.label}) par {current_user.username}",
            module="evaluations",
            target_type="EvaluationPeriod",
            target_id=period.id,
            status="REFUSED",
            commit=True,
        )
        abort(403)

    name = (request.form.get("name") or "").strip()
    short_code = (request.form.get("short_code") or "").strip()
    raw_order = (request.form.get("display_order") or "").strip()

    try:
        display_order = int(raw_order) if raw_order else period.display_order
        weight = Decimal(
            (request.form.get("annual_weight") or str(period.annual_weight)).replace(",", ".")
        )
        start_d = _parse_optional_date(request.form.get("start_date"))
        end_d = _parse_optional_date(request.form.get("end_date"))
    except (InvalidOperation, ValueError):
        flash("Valeurs d'ordre, de poids annuel ou de dates invalides.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    if not name or not short_code:
        flash("L'intitulé et le code court de la période sont obligatoires.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))
    if display_order <= 0:
        flash("L'ordre d'affichage doit être un entier strictement positif.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))
    if weight <= 0:
        flash("Le poids annuel de la période doit être strictement positif.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))
    if start_d and end_d and start_d > end_d:
        flash("La date de début ne peut pas être postérieure à la date de fin.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    duplicate_name = EvaluationPeriod.query.filter(
        EvaluationPeriod.school_year_id == school_year.id,
        EvaluationPeriod.name == name,
        EvaluationPeriod.id != period.id,
    ).first()
    if duplicate_name is not None:
        flash(f"Une autre période nommée « {name} » existe déjà pour l'année {school_year.label}.", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    duplicate_order = EvaluationPeriod.query.filter(
        EvaluationPeriod.school_year_id == school_year.id,
        EvaluationPeriod.display_order == display_order,
        EvaluationPeriod.id != period.id,
    ).first()
    if duplicate_order is not None:
        flash(f"L'ordre d'affichage {display_order} est déjà utilisé par « {duplicate_order.name} ».", "danger")
        return redirect(url_for("settings.periods", year_id=school_year.id))

    old_summary = f"{period.name} [{period.short_code}] (ordre={period.display_order}, poids={period.annual_weight})"
    period.name = name
    period.short_code = short_code[:20]
    period.display_order = display_order
    period.annual_weight = weight
    period.start_date = start_d
    period.end_date = end_d

    record_audit_log(
        "PERIOD_UPDATE",
        f"Modification de la période ({school_year.label}) : {old_summary} -> {period.name} [{period.short_code}] (ordre={period.display_order}, poids={period.annual_weight})",
        module="evaluations",
        target_type="EvaluationPeriod",
        target_id=period.id,
        commit=True,
    )
    flash(f"Période « {period.name} » mise à jour.", "success")
    return redirect(url_for("settings.periods", year_id=school_year.id))
