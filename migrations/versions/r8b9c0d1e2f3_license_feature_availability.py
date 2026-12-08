"""Ajoute la matrice de disponibilité des fonctionnalités par type de licence."""

from alembic import op
import sqlalchemy as sa


revision = "r8b9c0d1e2f3"
down_revision = "r7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "license_feature_availability" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "license_feature_availability",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("license_type", sa.String(length=20), nullable=False),
        sa.Column("feature_code", sa.String(length=80), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column(
            "updated_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "license_type IN ('MONOPOSTE', 'MULTIPOSTE')",
            name="ck_license_feature_license_type",
        ),
        sa.UniqueConstraint(
            "license_type", "feature_code", name="uq_license_feature_type_code"
        ),
    )
    op.create_index(
        "ix_license_feature_availability_license_type",
        "license_feature_availability",
        ["license_type"],
        unique=False,
    )


def downgrade():
    bind = op.get_bind()
    if "license_feature_availability" not in sa.inspect(bind).get_table_names():
        return
    indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("license_feature_availability")
    }
    if "ix_license_feature_availability_license_type" in indexes:
        op.drop_index(
            "ix_license_feature_availability_license_type",
            table_name="license_feature_availability",
        )
    op.drop_table("license_feature_availability")
