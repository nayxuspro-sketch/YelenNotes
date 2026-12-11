"""Ajoute la bibliothèque pédagogique locale partageable."""

from alembic import op
import sqlalchemy as sa


revision = "u1d2e3f4a5b6"
down_revision = "t0d1e2f3a4b5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pedagogical_resources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("educational_level", sa.String(length=80), nullable=False),
        sa.Column("subject", sa.String(length=100), nullable=False),
        sa.Column("notion", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("storage_key", sa.String(length=64), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_extension", sa.String(length=10), nullable=False),
        sa.Column("media_type", sa.String(length=120), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("storage_key", name="uq_pedagogical_resources_storage_key"),
        sa.UniqueConstraint(
            "establishment_id", "sha256", "title",
            name="uq_pedagogical_resource_content_title",
        ),
    )
    op.create_index(
        "ix_pedagogical_resources_establishment_id",
        "pedagogical_resources",
        ["establishment_id"],
    )
    op.create_index(
        "ix_pedagogical_resources_sha256",
        "pedagogical_resources",
        ["sha256"],
    )
    op.create_index(
        "ix_pedagogical_resource_establishment_level",
        "pedagogical_resources",
        ["establishment_id", "educational_level"],
    )
    op.create_index(
        "ix_pedagogical_resource_establishment_subject",
        "pedagogical_resources",
        ["establishment_id", "subject"],
    )


def downgrade():
    op.drop_index("ix_pedagogical_resource_establishment_subject", table_name="pedagogical_resources")
    op.drop_index("ix_pedagogical_resource_establishment_level", table_name="pedagogical_resources")
    op.drop_index("ix_pedagogical_resources_sha256", table_name="pedagogical_resources")
    op.drop_index("ix_pedagogical_resources_establishment_id", table_name="pedagogical_resources")
    op.drop_table("pedagogical_resources")
