"""Settings routes for years."""

from __future__ import annotations
from yelen_notes.blueprints.settings_context import *  # noqa: F401,F403
from yelen_notes.blueprints.settings_context import (
    _parse_optional_date,
)


@settings_bp.route("/annees-scolaires", methods=["GET", "POST"])
@permission_required("evaluations.view", module="evaluations")
def school_years():
    years = get_accessible_years_query(current_user).all()
    settings = EstablishmentSettings.get_singleton()
    can_edit = has_permission(current_user, "evaluations.create") or has_permission(
        current_user, "evaluations.update"
    )

    if request.method == "POST":
        if not has_permission(current_user, "evaluations.create"):
            record_audit_log(
                "ACCESS_DENIED",
                f"Création d'année scolaire refusée pour '{current_user.username}'",
                module="evaluations",
                status="DENIED",
                commit=True,
            )
            abort(403)

        label = (request.form.get("label") or "").strip()
        def_dir_name = (request.form.get("default_director_name") or "").strip() or None
        def_dir_title = (request.form.get("default_director_title") or "Le Directeur").strip()
        make_active = request.form.get("make_active") == "1"

        if not label:
            flash("L'intitulé de l'année scolaire (ex. 2026-2027) est obligatoire.", "danger")
            return redirect(url_for("settings.school_years"))
        if SchoolYear.query.filter_by(label=label).first():
            flash(f"L'année scolaire « {label} » existe déjà.", "danger")
            return redirect(url_for("settings.school_years"))

        try:
            age_ref = _parse_optional_date(request.form.get("age_reference_date"))
            start_d = _parse_optional_date(request.form.get("start_date"))
            end_d = _parse_optional_date(request.form.get("end_date"))
        except ValueError:
            flash("Format de date invalide.", "danger")
            return redirect(url_for("settings.school_years"))

        if age_ref is None:
            flash("La date de référence pour le calcul de l'âge des élèves est obligatoire.", "danger")
            return redirect(url_for("settings.school_years"))
        if start_d and end_d and start_d > end_d:
            flash("La date de début doit précéder la date de fin.", "danger")
            return redirect(url_for("settings.school_years"))

        yr = SchoolYear(
            establishment_id=get_current_establishment_id(current_user),
            label=label,
            start_date=start_d,
            end_date=end_d,
            age_reference_date=age_ref,
            status=STATUS_OUVERTE,
            default_director_name=def_dir_name,
            default_director_title=def_dir_title,
        )
        db.session.add(yr)
        db.session.flush()

        if make_active or settings.active_school_year_id is None:
            settings.active_school_year_id = yr.id
            session["selected_school_year_id"] = yr.id

        record_audit_log(
            "SCHOOL_YEAR_CREATE",
            f"Création de l'année scolaire {yr.label}",
            target_type="SchoolYear",
            target_id=yr.id,
            commit=True,
        )
        flash(f"Année scolaire « {yr.label} » créée. Vous pouvez maintenant définir ses périodes.", "success")
        return redirect(url_for("settings.periods", year_id=yr.id))

    return render_template(
        "settings/school_years.html",
        years=years,
        settings=settings,
        can_edit=can_edit,
    )


@settings_bp.route("/annees-scolaires/<int:year_id>/modifier", methods=["POST"])
@any_permission_required("evaluations.update", "evaluations.validate", "evaluations.manage", module="evaluations")
def update_school_year(year_id: int):
    yr = db.get_or_404(SchoolYear, year_id)
    if not user_can_access_establishment(current_user, yr.establishment_id):
        abort(403)
    action = request.form.get("action", "update")

    if action == "activate":
        settings = EstablishmentSettings.get_singleton()
        settings.active_school_year_id = yr.id
        session["selected_school_year_id"] = yr.id
        record_audit_log(
            "SCHOOL_YEAR_ACTIVATE",
            f"Définition de {yr.label} comme année scolaire active",
            target_type="SchoolYear",
            target_id=yr.id,
            commit=True,
        )
        flash(f"L'année scolaire « {yr.label} » est désormais l'année active.", "success")
        return redirect(url_for("settings.school_years"))

    if action == "close":
        if not has_permission(current_user, "evaluations.validate"):
            abort(403)
        yr.status = STATUS_CLOTUREE
        yr.closed_at = utcnow_naive()
        yr.closed_by_id = current_user.id
        for p in yr.periods:
            if p.status != STATUS_CLOTUREE:
                p.status = STATUS_CLOTUREE
                p.closed_at = utcnow_naive()
                p.closed_by_id = current_user.id
        record_audit_log(
            "SCHOOL_YEAR_CLOSE",
            f"Clôture définitive de l'année scolaire {yr.label} (consultation conservée)",
            target_type="SchoolYear",
            target_id=yr.id,
            commit=True,
        )
        flash(
            f"L'année scolaire « {yr.label} » a été clôturée. Ses résultats restent consultables à tout moment.",
            "warning",
        )
        return redirect(url_for("settings.school_years"))

    if action == "reopen":
        if not has_permission(current_user, "evaluations.manage"):
            abort(403)
        yr.status = STATUS_OUVERTE
        yr.closed_at = None
        record_audit_log(
            "SCHOOL_YEAR_REOPEN",
            f"Réouverture administrative de l'année scolaire {yr.label}",
            target_type="SchoolYear",
            target_id=yr.id,
            commit=True,
        )
        flash(f"L'année scolaire « {yr.label} » a été rouverte par l'administrateur.", "info")
        return redirect(url_for("settings.school_years"))

    if yr.is_closed:
        flash("Impossible de modifier une année clôturée.", "danger")
        return redirect(url_for("settings.school_years"))

    try:
        age_ref = _parse_optional_date(request.form.get("age_reference_date"))
        start_d = _parse_optional_date(request.form.get("start_date"))
        end_d = _parse_optional_date(request.form.get("end_date"))
    except ValueError:
        flash("Format de date invalide.", "danger")
        return redirect(url_for("settings.school_years"))

    if age_ref:
        yr.age_reference_date = age_ref
    yr.start_date = start_d
    yr.end_date = end_d
    yr.default_director_name = (request.form.get("default_director_name") or "").strip() or None
    yr.default_director_title = (request.form.get("default_director_title") or "Le Directeur").strip()
    record_audit_log(
        "SCHOOL_YEAR_UPDATE",
        f"Modification des paramètres de l'année {yr.label}",
        target_type="SchoolYear",
        target_id=yr.id,
        commit=True,
    )
    flash(f"Année scolaire « {yr.label} » mise à jour.", "success")
    return redirect(url_for("settings.school_years"))
