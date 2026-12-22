"""RBAC routes for audit."""

from __future__ import annotations
from yelen_notes.blueprints.rbac_context import *  # noqa: F401,F403


@rbac_bp.route("/journaux/exporter")
@permission_required("audit.export", module="audit")
def export_audit_logs_csv():
    query = AuditLog.query
    allowed_ests = get_user_accessible_establishment_ids(current_user)
    if allowed_ests is not None:
        query = query.filter(
            or_(AuditLog.establishment_id.in_(allowed_ests), AuditLog.establishment_id.is_(None))
        )
    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(2000).all()

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "ID",
            "Date_Heure_UTC",
            "Etablissement_ID",
            "Utilisateur",
            "Roles",
            "Module",
            "Action",
            "Resultat",
            "Cible",
            "Adresse_IP",
            "Resume",
        ]
    )
    for item in logs:
        writer.writerow(
            [
                item.id,
                item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else "",
                item.establishment_id or 1,
                item.username_snapshot,
                item.role_snapshot or "",
                item.module or "",
                item.action,
                item.status or "SUCCESS",
                f"{item.target_type or ''}:{item.target_id or ''}".strip(":"),
                item.ip_address or "",
                item.summary,
            ]
        )

    record_audit_log(
        "AUDIT_LOG_EXPORT",
        f"Export CSV du journal d'audit ({len(logs)} entrées)",
        module="audit",
        commit=True,
    )
    mem = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    return send_file(
        mem,
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name="journal_audit_yelen_notes.csv",
    )


@rbac_bp.route("/journaux/exporter-integrite")
@permission_required("audit.export", module="audit")
def export_audit_logs_integrity():
    """Exporte un instantané JSONL chaîné, authentifié avec le secret de l'application."""
    record_audit_log(
        "AUDIT_LOG_EXPORT_INTEGRITY",
        "Export JSONL du journal d'audit avec chaîne HMAC",
        module="audit",
        commit=True,
    )
    query = AuditLog.query
    allowed_ests = get_user_accessible_establishment_ids(current_user)
    if allowed_ests is not None:
        query = query.filter(
            or_(AuditLog.establishment_id.in_(allowed_ests), AuditLog.establishment_id.is_(None))
        )
    logs = query.order_by(AuditLog.id.desc()).limit(20_000).all()
    logs.reverse()

    try:
        key = derive_audit_export_key(current_app.config["SECRET_KEY"])
        payload = build_audit_chain_export(logs, key)
    except AuditIntegrityError:
        current_app.logger.exception("Impossible de construire l'export d'audit intègre.")
        abort(500)

    return send_file(
        io.BytesIO(payload),
        mimetype="application/x-ndjson",
        as_attachment=True,
        download_name="journal_audit_yelen_notes_integrite.jsonl",
        max_age=0,
    )
