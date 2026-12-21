"""Ajoute le carnet partagé des visites pédagogiques."""

from alembic import op
import sqlalchemy as sa


revision = "x4c5d6e7f8a9"
down_revision = "w3b4c5d6e7f8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pedagogical_visits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), nullable=False),
        sa.Column("class_id", sa.Integer(), nullable=False),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("purpose", sa.String(length=160), nullable=False),
        sa.Column("discussion", sa.Text(), nullable=False),
        sa.Column("agreed_actions", sa.Text(), nullable=False),
        sa.Column("follow_up_date", sa.Date(), nullable=True),
        sa.Column("follow_up_status", sa.String(length=20), nullable=False, server_default="TO_FOLLOW"),
        sa.Column("follow_up_note", sa.String(length=1500), nullable=False, server_default=""),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "follow_up_status IN ('TO_FOLLOW', 'IN_PROGRESS', 'COMPLETED')",
            name="ck_pedagogical_visit_follow_up_status",
        ),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["class_id"], ["academic_classes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_pedagogical_visits_establishment_id", "pedagogical_visits", ["establishment_id"])
    op.create_index("ix_pedagogical_visits_class_id", "pedagogical_visits", ["class_id"])
    op.create_index("ix_pedagogical_visits_visit_date", "pedagogical_visits", ["visit_date"])
    op.create_index("ix_pedagogical_visit_class_date", "pedagogical_visits", ["class_id", "visit_date"])


def downgrade():
    op.drop_index("ix_pedagogical_visit_class_date", table_name="pedagogical_visits")
    op.drop_index("ix_pedagogical_visits_visit_date", table_name="pedagogical_visits")
    op.drop_index("ix_pedagogical_visits_class_id", table_name="pedagogical_visits")
    op.drop_index("ix_pedagogical_visits_establishment_id", table_name="pedagogical_visits")
    op.drop_table("pedagogical_visits")
