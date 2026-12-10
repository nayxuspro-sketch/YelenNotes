"""Accorde aux enseignants la gestion des dossiers et statuts des élèves de leurs classes."""

from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "g6b7c8d9e0f1"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None

PERMISSIONS = ("students.create", "students.update", "students.delete")


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required = {"rbac_roles", "rbac_permissions", "rbac_role_permissions"}
    if not required.issubset(set(inspector.get_table_names())):
        return

    role_id = bind.execute(
        sa.text("SELECT id FROM rbac_roles WHERE code = :code"),
        {"code": "ENSEIGNANT"},
    ).scalar()
    if role_id is None:
        return  # Installation neuve : le catalogue prédéfini sera initialisé par le service RBAC.

    timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for permission_code in PERMISSIONS:
        permission_id = bind.execute(
            sa.text("SELECT id FROM rbac_permissions WHERE code = :code"),
            {"code": permission_code},
        ).scalar()
        if permission_id is None:
            continue
        exists = bind.execute(
            sa.text(
                "SELECT id FROM rbac_role_permissions "
                "WHERE role_id = :role_id AND permission_id = :permission_id"
            ),
            {"role_id": role_id, "permission_id": permission_id},
        ).scalar()
        if exists is None:
            bind.execute(
                sa.text(
                    "INSERT INTO rbac_role_permissions (role_id, permission_id, created_at) "
                    "VALUES (:role_id, :permission_id, :created_at)"
                ),
                {"role_id": role_id, "permission_id": permission_id, "created_at": timestamp},
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required = {"rbac_roles", "rbac_permissions", "rbac_role_permissions"}
    if not required.issubset(set(inspector.get_table_names())):
        return
    for permission_code in PERMISSIONS:
        bind.execute(
            sa.text(
                "DELETE FROM rbac_role_permissions "
                "WHERE role_id = (SELECT id FROM rbac_roles WHERE code = :role_code) "
                "AND permission_id = (SELECT id FROM rbac_permissions WHERE code = :permission_code)"
            ),
            {"role_code": "ENSEIGNANT", "permission_code": permission_code},
        )
