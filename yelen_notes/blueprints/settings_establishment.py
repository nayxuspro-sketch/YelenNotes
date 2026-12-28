"""Settings routes for establishment."""

from __future__ import annotations
from yelen_notes.blueprints.settings_context import *  # noqa: F401,F403
from yelen_notes.blueprints.settings_context import (
    _cycle_director_form_values,
    _cycle_director_user_form_values,
)


@settings_bp.route("/logo-etablissement")
@login_required
def school_logo():
    settings = EstablishmentSettings.get_singleton()
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    if not settings.logo_filename:
        abort(404)
    logo_file = paths.logos_dir / settings.logo_filename
    if not logo_file.is_file():
        abort(404)
    return send_from_directory(paths.logos_dir, settings.logo_filename)


@settings_bp.route("/etablissement", methods=["GET", "POST"])
@permission_required("settings.view", module="settings")
def establishment():
    settings = EstablishmentSettings.get_singleton()
    years = get_accessible_years_query(current_user).all()
    can_edit = has_permission(current_user, "settings.update")
    cur_est_id = get_current_establishment_id(current_user)
    cur_est = db.session.get(Establishment, cur_est_id)
    cycle_directors = read_cycle_directors(settings.cycle_directors_json)
    director_cycle_catalog = [label for _code, label in ESTABLISHMENT_CYCLES] + read_cycle_list(settings.custom_cycles_json)
    available_cycle_labels = available_cycles(settings)
    cycle_records = EducationalCycle.query.filter_by(establishment_id=cur_est_id).all()
    cycle_director_user_ids = {
        cycle.name: cycle.director.user_id if cycle.director else None
        for cycle in cycle_records
    }
    linked_user_ids = {user_id for user_id in cycle_director_user_ids.values() if user_id is not None}
    cycle_director_users = [
        user
        for user in User.query.order_by(User.full_name, User.username).all()
        if user.id in linked_user_ids
        or (user.is_active and not user.is_suspended() and user_can_access_establishment(user, cur_est_id))
    ]
    eligible_cycle_director_user_ids = {user.id for user in cycle_director_users}

    if request.method == "POST":
        if not can_edit:
            record_audit_log(
                "ACCESS_DENIED",
                f"Modification des paramètres d'établissement refusée pour '{current_user.username}'",
                module="settings",
                status="DENIED",
                commit=True,
            )
            abort(403)

        valid_cycle_codes = {code for code, _label in ESTABLISHMENT_CYCLES}
        selected_cycle_codes = list(dict.fromkeys(
            code for code in request.form.getlist("educational_cycles") if code in valid_cycle_codes
        ))
        canonical_labels = {label.casefold() for _code, label in ESTABLISHMENT_CYCLES}
        custom_cycle_names = []
        seen_custom_cycles = set(canonical_labels)
        for raw_name in request.form.getlist("custom_cycle_names"):
            name = " ".join((raw_name or "").split())[:80]
            normalized = name.casefold()
            if name and normalized not in seen_custom_cycles and len(custom_cycle_names) < 20:
                custom_cycle_names.append(name)
                seen_custom_cycles.add(normalized)
        selected_custom_values = {
            " ".join((value or "").split()).casefold()
            for value in request.form.getlist("selected_custom_cycles")
        }
        selected_custom_cycle_names = [
            name for name in custom_cycle_names if name.casefold() in selected_custom_values
        ]
        selected_standard_cycle_labels = [
            label for code, label in ESTABLISHMENT_CYCLES if code in selected_cycle_codes
        ]
        active_cycle_labels = selected_standard_cycle_labels + selected_custom_cycle_names
        cycle_directors, director_errors = _cycle_director_form_values(
            active_cycle_labels,
            read_cycle_directors(settings.cycle_directors_json),
        )
        director_account_ids, account_errors = _cycle_director_user_form_values(
            active_cycle_labels,
            eligible_cycle_director_user_ids,
        )
        director_errors.extend(account_errors)
        if director_errors:
            for error in director_errors:
                flash(error, "danger")
            return redirect(url_for("settings.establishment"))

        cycle_catalog = [label for _code, label in ESTABLISHMENT_CYCLES] + custom_cycle_names
        registered_cycles = sync_cycle_registry(cur_est_id, cycle_catalog, active_cycle_labels)
        for cycle_label in active_cycle_labels:
            profile = cycle_directors[cycle_label]
            cycle_record = registered_cycles[cycle_label.casefold()]
            save_cycle_director(
                cycle_record,
                profile["title"],
                profile["name"],
                user_id=director_account_ids.get(cycle_label),
            )
        cycle_director_user_ids.update(director_account_ids)

        settings.cycle_directors_json = json.dumps(cycle_directors, ensure_ascii=False)
        settings.educational_cycles_json = json.dumps(selected_cycle_codes, ensure_ascii=False)
        settings.custom_cycles_json = json.dumps(custom_cycle_names, ensure_ascii=False)
        settings.selected_custom_cycles_json = json.dumps(selected_custom_cycle_names, ensure_ascii=False)

        settings.country = (request.form.get("country") or "Burkina Faso").strip()[:100]
        settings.motto = (request.form.get("motto") or "").strip()[:200]
        settings.establishment_motto = (request.form.get("establishment_motto") or "").strip()[:200]
        settings.ceb = (request.form.get("ceb") or "").strip()[:150]
        settings.school_name = (request.form.get("school_name") or "").strip()[:200]
        settings.school_code = (request.form.get("school_code") or "").strip()[:50] or None
        settings.locality = (request.form.get("locality") or "").strip()[:120] or None
        settings.address = (request.form.get("address") or "").strip()[:255] or None
        settings.phone = (request.form.get("phone") or "").strip()[:60] or None
        settings.email = (request.form.get("email") or "").strip()[:120] or None

        if cur_est is not None and cur_est.id == 1:
            if settings.school_name:
                cur_est.name = settings.school_name
            if settings.school_code:
                cur_est.code = settings.school_code
            cur_est.ceb = settings.ceb
            cur_est.locality = settings.locality
            cur_est.address = settings.address
            cur_est.phone = settings.phone
            cur_est.email = settings.email

        active_yr_id = request.form.get("active_school_year_id", type=int)
        if active_yr_id:
            yr_obj = db.session.get(SchoolYear, active_yr_id)
            if yr_obj and user_can_access_establishment(current_user, yr_obj.establishment_id):
                settings.active_school_year_id = active_yr_id
                session["selected_school_year_id"] = active_yr_id

        if has_permission(current_user, "settings.manage"):
            timeout_min = request.form.get("session_timeout_minutes", type=int)
            if timeout_min and timeout_min >= 5:
                settings.session_timeout_minutes = min(timeout_min, 480)

        # Suppression éventuelle du logo
        paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
        if request.form.get("remove_logo") == "1" and settings.logo_filename:
            (paths.logos_dir / settings.logo_filename).unlink(missing_ok=True)
            settings.logo_filename = None

        # Téléversement sécurisé d'un logo image local (vérifié et normalisé via Pillow)
        uploaded_logo = request.files.get("logo_file")
        if uploaded_logo and uploaded_logo.filename:
            try:
                img = Image.open(uploaded_logo.stream)
                img.verify()
                uploaded_logo.stream.seek(0)
                img_clean = Image.open(uploaded_logo.stream).convert("RGBA")
                img_clean.thumbnail((360, 360))
                dest_name = "logo_etablissement.png"
                img_clean.save(paths.logos_dir / dest_name, format="PNG")
                settings.logo_filename = dest_name
            except Exception:
                flash("Le fichier logo fourni n'est pas une image valide (PNG ou JPG attendu).", "danger")
                return render_template(
                    "settings/establishment.html",
                    settings=settings,
                    years=years,
                    can_edit=can_edit,
                    establishment_cycles=ESTABLISHMENT_CYCLES,
                    selected_cycle_codes=selected_cycle_codes,
                    custom_cycle_names=custom_cycle_names,
                    selected_custom_cycle_names=selected_custom_cycle_names,
                    cycle_directors=cycle_directors,
                    cycle_director_user_ids=cycle_director_user_ids,
                    cycle_director_users=cycle_director_users,
                    director_cycle_catalog=director_cycle_catalog,
                    available_cycle_labels=active_cycle_labels,
                )

        record_audit_log(
            "ESTABLISHMENT_UPDATE",
            f"Mise à jour des paramètres de l'établissement ({settings.school_name or 'sans nom'})",
            target_type="EstablishmentSettings",
            target_id=1,
            commit=True,
        )
        flash("Les paramètres de l'établissement ont été enregistrés.", "success")
        return redirect(url_for("settings.establishment"))

    return render_template(
        "settings/establishment.html",
        settings=settings,
        years=years,
        can_edit=can_edit,
        establishment_cycles=ESTABLISHMENT_CYCLES,
        selected_cycle_codes=read_cycle_list(settings.educational_cycles_json),
        custom_cycle_names=read_cycle_list(settings.custom_cycles_json),
        selected_custom_cycle_names=read_cycle_list(settings.selected_custom_cycles_json),
        cycle_directors=cycle_directors,
        cycle_director_user_ids=cycle_director_user_ids,
        cycle_director_users=cycle_director_users,
        director_cycle_catalog=director_cycle_catalog,
        available_cycle_labels=available_cycle_labels,
    )
