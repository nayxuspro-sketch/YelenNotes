"""Gestion des titulaires et de leurs cycles d'enseignement."""

from __future__ import annotations

import json

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from yelen_notes.extensions import db
from yelen_notes.models import EstablishmentSettings, Titulaire, TitulaireCycle
from yelen_notes.security import (
    get_current_establishment_id,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
)
from yelen_notes.services.educational_cycles import available_cycles, read_cycle_list
from yelen_notes.services.cycle_registry import ensure_educational_cycle


titulars_bp = Blueprint("titulars", __name__)


def _get_titulaire_or_404(titulaire_id: int) -> Titulaire:
    titulaire = db.get_or_404(Titulaire, titulaire_id)
    if not user_can_access_establishment(current_user, titulaire.establishment_id):
        abort(404)
    return titulaire


def _submitted_cycles(allowed_cycles: list[str]) -> list[str]:
    allowed = {cycle.casefold(): cycle for cycle in allowed_cycles}
    result: list[str] = []
    seen: set[str] = set()
    for raw in request.form.getlist("cycle_names"):
        cycle = (raw or "").strip()
        key = cycle.casefold()
        if key in allowed and key not in seen:
            result.append(allowed[key])
            seen.add(key)
    return result


def _render_titulars(establishment_id: int, can_create: bool, can_update: bool):
    available = available_cycles(EstablishmentSettings.get_singleton())
    titulars = (
        Titulaire.query.filter_by(establishment_id=establishment_id)
        .order_by(Titulaire.full_name, Titulaire.id)
        .all()
    )
    titular_rows = []
    for titulaire in titulars:
        selected_cycles = sorted(
            {link.cycle.name for link in titulaire.cycle_links if link.cycle is not None},
            key=str.casefold,
        ) or read_cycle_list(titulaire.cycle_names_json)
        edit_cycles = list(available)
        known = {cycle.casefold() for cycle in edit_cycles}
        for cycle in selected_cycles:
            if cycle.casefold() not in known:
                edit_cycles.append(cycle)
                known.add(cycle.casefold())
        titular_rows.append(
            {"titulaire": titulaire, "selected_cycles": selected_cycles, "edit_cycles": edit_cycles}
        )
    return render_template(
        "academics/titulars.html",
        cycle_options=available,
        titular_rows=titular_rows,
        can_create=can_create,
        can_update=can_update,
    )


@titulars_bp.route("/titulaires", methods=["GET", "POST"])
@permission_required("classes.view", module="classes")
def manage_titulars():
    establishment_id = get_current_establishment_id(current_user)
    if not user_can_access_establishment(current_user, establishment_id):
        abort(403)
    can_create = has_permission(current_user, "classes.create")
    can_update = has_permission(current_user, "classes.update")

    if request.method == "POST":
        if not can_create:
            abort(403)
        full_name = (request.form.get("full_name") or "").strip()
        sex = (request.form.get("sex") or "").strip().upper()
        cycles = _submitted_cycles(available_cycles(EstablishmentSettings.get_singleton()))
        errors = []
        if len(full_name) < 2:
            errors.append("Le nom et les prénoms du titulaire sont obligatoires.")
        if sex not in {"H", "F"}:
            errors.append("Sélectionnez le sexe du titulaire : H (Homme) ou F (Femme).")
        if not cycles:
            errors.append("Cochez au moins un cycle disponible pour ce titulaire.")
        if errors:
            for error in errors:
                flash(error, "danger")
            return redirect(url_for("titulars.manage_titulars"))

        titulaire = Titulaire(
            establishment_id=establishment_id,
            full_name=full_name,
            sex=sex,
            cycle_names_json=json.dumps(cycles, ensure_ascii=False),
            is_active=True,
        )
        db.session.add(titulaire)
        db.session.flush()
        for cycle_name in cycles:
            cycle_record = ensure_educational_cycle(establishment_id, cycle_name, is_active=True)
            db.session.add(TitulaireCycle(titulaire_id=titulaire.id, cycle_id=cycle_record.id))
        record_audit_log(
            "TITULAR_CREATE",
            f"Création du titulaire « {titulaire.full_name} »",
            target_type="Titulaire",
            target_id=titulaire.id,
            details={"cycles": cycles, "sex": sex},
            commit=True,
        )
        flash(f"Titulaire « {titulaire.full_name} » ajouté.", "success")
        return redirect(url_for("titulars.manage_titulars"))

    return _render_titulars(establishment_id, can_create, can_update)


@titulars_bp.route("/titulaires/<int:titulaire_id>/modifier", methods=["POST"])
@permission_required("classes.view", module="classes")
def update_titulaire(titulaire_id: int):
    titulaire = _get_titulaire_or_404(titulaire_id)
    if not has_permission(current_user, "classes.update"):
        abort(403)

    full_name = (request.form.get("full_name") or "").strip()
    sex = (request.form.get("sex") or "").strip().upper()
    allowed_cycles = available_cycles(EstablishmentSettings.get_singleton())
    old_cycles = read_cycle_list(titulaire.cycle_names_json)
    allowed_cycles.extend(cycle for cycle in old_cycles if cycle.casefold() not in {item.casefold() for item in allowed_cycles})
    cycles = _submitted_cycles(allowed_cycles)
    errors = []
    if len(full_name) < 2:
        errors.append("Le nom et les prénoms du titulaire sont obligatoires.")
    if sex not in {"H", "F"}:
        errors.append("Sélectionnez le sexe du titulaire : H (Homme) ou F (Femme).")
    if not cycles:
        errors.append("Cochez au moins un cycle pour ce titulaire.")
    if errors:
        for error in errors:
            flash(error, "danger")
        return redirect(url_for("titulars.manage_titulars"))

    previous_name = titulaire.full_name
    titulaire.full_name = full_name
    titulaire.sex = sex
    titulaire.cycle_names_json = json.dumps(cycles, ensure_ascii=False)
    active_cycle_names = {cycle.casefold() for cycle in available_cycles(EstablishmentSettings.get_singleton())}
    titulaire.cycle_links.clear()
    for cycle_name in cycles:
        cycle_record = ensure_educational_cycle(
            titulaire.establishment_id,
            cycle_name,
            is_active=cycle_name.casefold() in active_cycle_names,
        )
        titulaire.cycle_links.append(TitulaireCycle(cycle=cycle_record))
    titulaire.is_active = request.form.get("is_active") == "1"
    record_audit_log(
        "TITULAR_UPDATE",
        f"Modification du titulaire « {previous_name} » vers « {titulaire.full_name} »",
        target_type="Titulaire",
        target_id=titulaire.id,
        details={"cycles": cycles, "sex": sex, "is_active": titulaire.is_active},
        commit=True,
    )
    flash(f"Informations du titulaire « {titulaire.full_name} » mises à jour.", "success")
    return redirect(url_for("titulars.manage_titulars"))
