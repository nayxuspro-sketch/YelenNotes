"""License routes for features."""

from __future__ import annotations
from yelen_notes.blueprints.licensing_context import *  # noqa: F401,F403


@licensing_bp.route("/administration/licences/fonctionnalites", methods=["GET", "POST"])
@super_admin_only
def manage_license_features():
    license_type = (
        request.form.get("license_type") if request.method == "POST"
        else request.args.get("license_type")
    ) or LICENSE_MONOPOSTE
    license_type = license_type.strip().upper()
    if license_type not in LICENSE_TYPES:
        abort(400, description="Type de licence invalide.")

    if request.method == "POST":
        enabled_codes = set(request.form.getlist("enabled_features"))
        catalog_codes = all_feature_codes()
        if not enabled_codes.issubset(catalog_codes):
            abort(400, description="La liste des fonctionnalités contient une valeur invalide.")

        for feature_code in sorted(catalog_codes):
            row = LicenseFeatureAvailability.query.filter_by(
                license_type=license_type,
                feature_code=feature_code,
            ).first()
            if row is None:
                row = LicenseFeatureAvailability(
                    license_type=license_type,
                    feature_code=feature_code,
                    is_enabled=feature_code in enabled_codes,
                    updated_by_id=current_user.id,
                )
                db.session.add(row)
            else:
                row.is_enabled = feature_code in enabled_codes
                row.updated_by_id = current_user.id

        record_audit_log(
            "LICENSE_FEATURE_MATRIX_UPDATE",
            f"Mise à jour des fonctionnalités de la licence {license_type}",
            module="licensing",
            details={"license_type": license_type, "enabled_features": sorted(enabled_codes)},
            commit=True,
        )
        flash("Disponibilité des fonctionnalités enregistrée.", "success")
        return redirect(url_for("licensing.manage_license_features", license_type=license_type))

    return render_template(
        "admin/license_features.html",
        license_type=license_type,
        feature_groups=grouped_feature_matrix(license_type),
        LICENSE_MONOPOSTE=LICENSE_MONOPOSTE,
        LICENSE_MULTIPOSTE=LICENSE_MULTIPOSTE,
        LICENSE_TYPE_LABELS=LICENSE_TYPE_LABELS,
    )
