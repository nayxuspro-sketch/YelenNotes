"""Gestion des titulaires et de leurs cycles d'enseignement."""

from __future__ import annotations

import json

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from yelen_notes.extensions import db
from yelen_notes.models import (
    EstablishmentSettings,
    ROLE_ENSEIGNANT,
    ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
    ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    Titulaire,
    TitulaireCycle,
    User,
)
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


TEACHER_ROLE_CODES = frozenset(
    {
        ROLE_ENSEIGNANT,
        ROLE_ENSEIGNANT_PRIMAIRE_RESEAU,
        ROLE_ENSEIGNANT_SECONDAIRE_RESEAU,
    }
)


def _is_eligible_teacher_account(user: User, *, is_class_titular: bool = False) -> bool:
    """Accepte les rôles enseignant standards et réseau actifs.

    Un titulaire de classe primaire ne peut pas être lié à un compte réservé
    exclusivement à l'enseignement secondaire.
    """
    role_codes = user.active_role_codes
    eligible_codes = TEACHER_ROLE_CODES
    if is_class_titular:
        eligible_codes = eligible_codes - {ROLE_ENSEIGNANT_SECONDAIRE_RESEAU}
    return bool(role_codes & eligible_codes)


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


def _validate_teacher_link(
    raw_user_id: str | None,
    *,
    establishment_id: int,
    cycles: list[str],
    is_class_titular: bool,
    titulaire_id: int | None = None,
) -> tuple[int | None, list[str]]:
    raw = (raw_user_id or "").strip()
    user_id = int(raw) if raw.isdigit() else None
    errors: list[str] = []
    if raw and user_id is None:
        errors.append("Sélectionnez un compte enseignant valide.")
    if is_class_titular:
        if not any(cycle.casefold() == "primaire" for cycle in cycles):
            errors.append("Un titulaire de classe doit être associé au cycle Primaire.")
        if user_id is None:
            errors.append("Associez un compte enseignant pour désigner un titulaire de classe.")
    if user_id is not None:
        teacher = User.query.filter_by(
            id=user_id,
            establishment_id=establishment_id,
            is_active=True,
        ).first()
        if teacher is None or not _is_eligible_teacher_account(
            teacher,
            is_class_titular=is_class_titular,
        ):
            errors.append(
                "Le compte sélectionné doit être un compte enseignant actif compatible du même établissement."
            )
        duplicate = Titulaire.query.filter(
            Titulaire.user_id == user_id,
            Titulaire.id != (titulaire_id or -1),
        ).first()
        if duplicate:
            errors.append("Ce compte enseignant est déjà lié à un titulaire.")
    return user_id, errors


def _render_titulars(establishment_id: int, can_create: bool, can_update: bool):
    available = available_cycles(EstablishmentSettings.get_singleton())
    titulars = (
        Titulaire.query.filter_by(establishment_id=establishment_id)
        .order_by(Titulaire.full_name, Titulaire.id)
        .all()
    )
    linked_user_ids = {titulaire.user_id for titulaire in titulars if titulaire.user_id is not None}
    teacher_accounts = [
        user
        for user in User.query.filter_by(establishment_id=establishment_id, is_active=True)
        .order_by(User.full_name, User.id)
        .all()
        if _is_eligible_teacher_account(user)
    ]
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
            {
                "titulaire": titulaire,
                "selected_cycles": selected_cycles,
                "edit_cycles": edit_cycles,
                "edit_teacher_accounts": [
                    user for user in teacher_accounts
                    if user.id not in linked_user_ids or user.id == titulaire.user_id
                ],
            }
        )
    return render_template(
        "academics/titulars.html",
        cycle_options=available,
        teacher_accounts=[user for user in teacher_accounts if user.id not in linked_user_ids],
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
        is_class_titular = request.form.get("is_class_titular") == "1"
        linked_user_id, link_errors = _validate_teacher_link(
            request.form.get("user_id"),
            establishment_id=establishment_id,
            cycles=cycles,
            is_class_titular=is_class_titular,
        )
        errors = list(link_errors)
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
            user_id=linked_user_id,
            is_class_titular=is_class_titular,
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
            details={"cycles": cycles, "sex": sex, "user_id": linked_user_id, "is_class_titular": is_class_titular},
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
    is_class_titular = request.form.get("is_class_titular") == "1"
    linked_user_id, link_errors = _validate_teacher_link(
        request.form.get("user_id"),
        establishment_id=titulaire.establishment_id,
        cycles=cycles,
        is_class_titular=is_class_titular,
        titulaire_id=titulaire.id,
    )
    errors = list(link_errors)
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
    titulaire.user_id = linked_user_id
    titulaire.is_class_titular = is_class_titular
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
        details={
            "cycles": cycles,
            "sex": sex,
            "is_active": titulaire.is_active,
            "user_id": linked_user_id,
            "is_class_titular": is_class_titular,
        },
        commit=True,
    )
    flash(f"Informations du titulaire « {titulaire.full_name} » mises à jour.", "success")
    return redirect(url_for("titulars.manage_titulars"))
