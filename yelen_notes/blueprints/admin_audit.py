"""Administration routes for audit."""

from __future__ import annotations
from yelen_notes.blueprints.admin_context import *  # noqa: F401,F403


@admin_bp.route("/journaux")
@permission_required("audit.view", module="audit")
def audit_logs_view():
    action_filter = (request.args.get("action") or "").strip()
    module_filter = (request.args.get("module") or "").strip()
    status_filter = (request.args.get("status") or "").strip()

    query = AuditLog.query
    allowed_ests = get_user_accessible_establishment_ids(current_user)
    if allowed_ests is not None:
        query = query.filter(
            or_(AuditLog.establishment_id.in_(allowed_ests), AuditLog.establishment_id.is_(None))
        )

    if action_filter:
        query = query.filter(AuditLog.action == action_filter)
    if module_filter:
        query = query.filter(AuditLog.module == module_filter)
    if status_filter:
        query = query.filter(AuditLog.status == status_filter)

    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(250).all()

    distinct_actions = [
        r[0] for r in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action).all() if r[0]
    ]
    distinct_modules = [
        r[0] for r in db.session.query(AuditLog.module).distinct().order_by(AuditLog.module).all() if r[0]
    ]
    paths: RuntimePaths = current_app.config["RUNTIME_PATHS"]
    db_ok, db_msg = run_active_database_integrity_check(paths)
    if db.engine.dialect.name == "sqlite":
        journal_mode = "inconnu"
        try:
            row = db.session.execute(db.text("PRAGMA journal_mode;")).fetchone()
            if row:
                journal_mode = str(row[0]).upper()
        except Exception:
            pass
    else:
        journal_mode = "PostgreSQL"

    return render_template(
        "admin/audit_logs.html",
        logs=logs,
        distinct_actions=distinct_actions,
        distinct_modules=distinct_modules,
        action_filter=action_filter,
        module_filter=module_filter,
        status_filter=status_filter,
        can_export_audit=has_permission(current_user, "audit.export"),
        paths=paths,
        db_ok=db_ok,
        db_msg=db_msg,
        journal_mode=journal_mode,
        lan_ips=detect_lan_ip_addresses(),
    )
