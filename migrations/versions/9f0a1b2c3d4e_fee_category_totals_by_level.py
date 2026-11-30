"""Montants totaux par catégorie et niveau pour plafonner les tranches."""

from alembic import op
import sqlalchemy as sa

revision = "9f0a1b2c3d4e"
down_revision = "8e9f0a1b2c3d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "fee_category_totals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("establishment_id", sa.Integer(), sa.ForeignKey("establishments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("school_year_id", sa.Integer(), sa.ForeignKey("school_years.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("finance_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("academic_level", sa.String(length=80), nullable=False, server_default="*"),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.CheckConstraint("total_amount > 0", name="ck_fee_category_total_positive"),
        sa.UniqueConstraint(
            "establishment_id", "school_year_id", "category_id", "academic_level",
            name="uq_fee_category_total_scope",
        ),
    )
    op.create_index("ix_fee_category_totals_establishment_id", "fee_category_totals", ["establishment_id"])
    op.create_index("ix_fee_category_totals_school_year_id", "fee_category_totals", ["school_year_id"])
    op.create_index("ix_fee_category_totals_category_id", "fee_category_totals", ["category_id"])

    # Reprise sans perte : les anciennes rubriques étaient déjà des tranches;
    # leur somme devient le total défini pour chaque catégorie/niveau.
    op.execute(
        sa.text(
            """
            INSERT INTO fee_category_totals
                (establishment_id, school_year_id, category_id, academic_level, total_amount, created_at, updated_at)
            SELECT establishment_id, school_year_id, category_id,
                   COALESCE(academic_level, '*'), SUM(amount_due), CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM fee_schedules
            GROUP BY establishment_id, school_year_id, category_id, COALESCE(academic_level, '*')
            HAVING SUM(amount_due) > 0
            """
        )
    )


def downgrade():
    op.drop_index("ix_fee_category_totals_category_id", table_name="fee_category_totals")
    op.drop_index("ix_fee_category_totals_school_year_id", table_name="fee_category_totals")
    op.drop_index("ix_fee_category_totals_establishment_id", table_name="fee_category_totals")
    op.drop_table("fee_category_totals")
