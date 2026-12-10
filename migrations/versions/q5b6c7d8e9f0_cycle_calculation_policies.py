"""Ajoute des règles de calcul et grilles propres à chaque cycle."""

from alembic import op
import sqlalchemy as sa


revision = "q5b6c7d8e9f0"
down_revision = "p4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "calculation_policies" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("calculation_policies")}
    if "cycle_id" not in columns:
        foreign_key = (
            [sa.ForeignKey("educational_cycles.id", ondelete="CASCADE")]
            if bind.dialect.name != "sqlite"
            else []
        )
        op.add_column("calculation_policies", sa.Column("cycle_id", sa.Integer(), *foreign_key, nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("calculation_policies")}
    if "ix_calculation_policies_cycle_id" not in indexes:
        op.create_index("ix_calculation_policies_cycle_id", "calculation_policies", ["cycle_id"], unique=False)
    if "uq_policy_year_cycle" not in indexes:
        op.create_index(
            "uq_policy_year_cycle",
            "calculation_policies",
            ["school_year_id", "cycle_id"],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "calculation_policies" not in inspector.get_table_names():
        return
    indexes = {index["name"] for index in inspector.get_indexes("calculation_policies")}
    if "uq_policy_year_cycle" in indexes:
        op.drop_index("uq_policy_year_cycle", table_name="calculation_policies")
    if "ix_calculation_policies_cycle_id" in indexes:
        op.drop_index("ix_calculation_policies_cycle_id", table_name="calculation_policies")
    if "cycle_id" in {column["name"] for column in sa.inspect(bind).get_columns("calculation_policies")}:
        op.drop_column("calculation_policies", "cycle_id")
