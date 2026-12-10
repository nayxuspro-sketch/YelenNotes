"""Préférences familiales et file locale de SMS courts.

Revision ID: 5a6b7c8d9e10
Revises: 4d5e6f7a8b9c
Create Date: 2026-11-25
"""
from alembic import op
import sqlalchemy as sa


revision = "5a6b7c8d9e10"
down_revision = "4d5e6f7a8b9c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "family_sms_preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parent_student_link_id", sa.Integer(), nullable=False),
        sa.Column("phone_number", sa.String(length=24), nullable=True),
        sa.Column("allow_results", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("allow_absences", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("consent_source", sa.String(length=24), server_default="PARENT_PORTAL", nullable=False),
        sa.Column("consent_updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["parent_student_link_id"], ["parent_student_links.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parent_student_link_id", name="uq_family_sms_parent_student"),
    )
    op.create_index(
        "ix_family_sms_preferences_parent_student_link_id",
        "family_sms_preferences",
        ["parent_student_link_id"],
        unique=False,
    )

    op.create_table(
        "family_sms_outbox",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("parent_student_link_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("source_key", sa.String(length=120), nullable=False),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("destination_phone", sa.String(length=24), nullable=False),
        sa.Column("message_text", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="PENDING_REVIEW", nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('PENDING_REVIEW', 'CANCELLED')", name="ck_family_sms_outbox_status"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_student_link_id"], ["parent_student_links.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key", name="uq_family_sms_outbox_dedupe"),
    )
    for column in ("establishment_id", "parent_student_link_id", "student_id", "category", "status", "created_at"):
        op.create_index(f"ix_family_sms_outbox_{column}", "family_sms_outbox", [column], unique=False)


def downgrade():
    op.drop_table("family_sms_outbox")
    op.drop_table("family_sms_preferences")
