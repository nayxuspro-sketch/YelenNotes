"""RBAC routes for establishments."""

from __future__ import annotations
from yelen_notes.blueprints.rbac_context import *  # noqa: F401,F403


@rbac_bp.route("/etablissements/creer", methods=["POST"])
@permission_required("settings.manage", module="settings")
def create_establishment():
    if not is_super_admin(current_user):
        abort(403)
    code = (request.form.get("code") or "").strip().upper()[:50]
    name = (request.form.get("name") or "").strip()[:200]
    ceb = (request.form.get("ceb") or "").strip()[:150] or None
    locality = (request.form.get("locality") or "").strip()[:120] or None

    if not code or not name:
        flash("Le code et le nom de l'établissement sont obligatoires.", "danger")
        return redirect(url_for("rbac_admin.index", tab="establishments"))
    if Establishment.query.filter_by(code=code).first():
        flash(f"Le code établissement « {code} » existe déjà.", "danger")
        return redirect(url_for("rbac_admin.index", tab="establishments"))

    est = Establishment(code=code, name=name, ceb=ceb, locality=locality, is_active=True)
    db.session.add(est)
    db.session.flush()
    record_audit_log(
        "ESTABLISHMENT_CREATE",
        f"Création du nouvel établissement '{est.name}' ({est.code})",
        module="settings",
        establishment_id=est.id,
        target_type="Establishment",
        target_id=est.id,
        commit=True,
    )
    flash(f"Établissement « {est.name} » créé avec isolation des données.", "success")
    return redirect(url_for("rbac_admin.index", tab="establishments"))


@rbac_bp.route("/etablissements/<int:establishment_id>/suspendre", methods=["POST"])
@permission_required("settings.manage", module="settings")
def suspend_establishment(establishment_id: int):
    if not is_super_admin(current_user):
        abort(403)
    establishment = db.get_or_404(Establishment, establishment_id)
    until_text = (request.form.get("until_date") or "").strip()
    reason = (request.form.get("reason") or "").strip()
    try:
        until_date = datetime.strptime(until_text, "%Y-%m-%d")
        suspended_until = until_date.replace(hour=23, minute=59, second=59)
    except ValueError:
        flash("Choisissez une date de fin valide pour la suspension.", "danger")
        return redirect(url_for("rbac_admin.index", tab="establishments"))
    if suspended_until <= utcnow_naive():
        flash("La date de fin doit être aujourd'hui ou une date future.", "danger")
        return redirect(url_for("rbac_admin.index", tab="establishments"))
    if len(reason) < 3 or len(reason) > 255:
        flash("Le motif doit comporter entre 3 et 255 caractères.", "danger")
        return redirect(url_for("rbac_admin.index", tab="establishments"))

    previous_until = establishment.suspended_until
    establishment.suspended_until = suspended_until
    establishment.suspension_reason = reason
    record_audit_log(
        "ESTABLISHMENT_SUSPEND",
        f"Suspension temporaire de l'établissement « {establishment.name} » jusqu'au {suspended_until:%d/%m/%Y}",
        module="settings",
        establishment_id=establishment.id,
        target_type="Establishment",
        target_id=establishment.id,
        details={
            "previous_until": previous_until.isoformat() if previous_until else None,
            "suspended_until": suspended_until.isoformat(),
            "reason": reason,
        },
        commit=True,
    )
    flash(f"Accès à « {establishment.name} » suspendu jusqu'au {suspended_until:%d/%m/%Y}.", "warning")
    return redirect(url_for("rbac_admin.index", tab="establishments"))


@rbac_bp.route("/etablissements/<int:establishment_id>/lever-suspension", methods=["POST"])
@permission_required("settings.manage", module="settings")
def lift_establishment_suspension(establishment_id: int):
    if not is_super_admin(current_user):
        abort(403)
    establishment = db.get_or_404(Establishment, establishment_id)
    previous_until = establishment.suspended_until
    previous_reason = establishment.suspension_reason
    establishment.suspended_until = None
    establishment.suspension_reason = None
    record_audit_log(
        "ESTABLISHMENT_SUSPENSION_LIFT",
        f"Levée de la suspension de l'établissement « {establishment.name} »",
        module="settings",
        establishment_id=establishment.id,
        target_type="Establishment",
        target_id=establishment.id,
        details={
            "previous_until": previous_until.isoformat() if previous_until else None,
            "previous_reason": previous_reason,
        },
        commit=True,
    )
    flash(f"Suspension levée pour « {establishment.name} ».", "success")
    return redirect(url_for("rbac_admin.index", tab="establishments"))


@rbac_bp.route("/etablissements/basculer", methods=["POST"])
@login_required
def switch_establishment():
    est_id = request.form.get("establishment_id", type=int)
    if not est_id or not user_can_access_establishment(current_user, est_id):
        record_audit_log(
            "ACCESS_DENIED",
            f"Tentative de bascule vers l'établissement non autorisé #{est_id}",
            module="settings",
            status="DENIED",
            commit=True,
        )
        abort(403)
    est = db.get_or_404(Establishment, est_id)
    session["selected_establishment_id"] = est.id
    session.pop("selected_school_year_id", None)
    flash(f"Périmètre actif basculé sur : {est.name} ({est.code}).", "info")
    return redirect(request.referrer or url_for("dashboard.index"))
