"""Intégration du serveur SMSGate local et états d'envoi.

Revision ID: 5b7c8d9e0f12
Revises: 5a6b7c8d9e10
Create Date: 2026-11-25
"""
from alembic import op
import sqlalchemy as sa


revision = "5b7c8d9e0f12"
down_revision = "5a6b7c8d9e10"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("family_sms_outbox", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_family_sms_outbox_status", type_="check")
        batch_op.create_check_constraint(
            "ck_family_sms_outbox_status",
            "status IN ('PENDING_REVIEW', 'CANCELLED', 'SENDING', 'SUBMITTED', 'FAILED', 'UNKNOWN')",
        )
        batch_op.add_column(sa.Column("submitted_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("gateway_message_id", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("last_error", sa.String(length=400), nullable=True))

    op.create_table(
        "family_sms_gateway_configs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("base_url", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=128), nullable=False),
        sa.Column("password_ciphertext", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("establishment_id", name="uq_family_sms_gateway_establishment"),
    )
    op.create_index(
        "ix_family_sms_gateway_configs_establishment_id",
        "family_sms_gateway_configs",
        ["establishment_id"],
        unique=False,
    )


def downgrade():
    op.drop_table("family_sms_gateway_configs")
    with op.batch_alter_table("family_sms_outbox", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_family_sms_outbox_status", type_="check")
        batch_op.create_check_constraint(
            "ck_family_sms_outbox_status",
            "status IN ('PENDING_REVIEW', 'CANCELLED')",
        )
        batch_op.drop_column("last_error")
        batch_op.drop_column("gateway_message_id")
        batch_op.drop_column("submitted_at")
