"""Accorder la création de classes au rôle enseignant prédéfini."""

from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "c2d3e4f5a6b7"
down_revision = "b1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required_tables = {"rbac_roles", "rbac_permissions", "rbac_role_permissions"}
    if not required_tables.issubset(set(inspector.get_table_names())):
        return

    role_id = bind.execute(
        sa.text("SELECT id FROM rbac_roles WHERE code = :code"),
        {"code": "ENSEIGNANT"},
    ).scalar()
    permission_id = bind.execute(
        sa.text("SELECT id FROM rbac_permissions WHERE code = :code"),
        {"code": "classes.create"},
    ).scalar()
    if role_id is None or permission_id is None:
        # Installation vierge : ensure_rbac_initialized() crée le rôle et ses droits par défaut.
        return

    existing = bind.execute(
        sa.text(
            "SELECT id FROM rbac_role_permissions "
            "WHERE role_id = :role_id AND permission_id = :permission_id"
        ),
        {"role_id": role_id, "permission_id": permission_id},
    ).scalar()
    if existing is None:
        bind.execute(
            sa.text(
                "INSERT INTO rbac_role_permissions (role_id, permission_id, created_at) "
                "VALUES (:role_id, :permission_id, :created_at)"
            ),
            {
                "role_id": role_id,
                "permission_id": permission_id,
                "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
            },
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required_tables = {"rbac_roles", "rbac_permissions", "rbac_role_permissions"}
    if not required_tables.issubset(set(inspector.get_table_names())):
        return

    bind.execute(
        sa.text(
            "DELETE FROM rbac_role_permissions "
            "WHERE role_id = (SELECT id FROM rbac_roles WHERE code = :role_code) "
            "AND permission_id = (SELECT id FROM rbac_permissions WHERE code = :permission_code)"
        ),
        {"role_code": "ENSEIGNANT", "permission_code": "classes.create"},
    )
