"""Relie chaque matière au titulaire choisi parmi les cycles admissibles."""

from alembic import op
import sqlalchemy as sa


revision = "p4a5b6c7d8e9"
down_revision = "n3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "subjects" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("subjects")}
    if "titulaire_id" not in columns:
        foreign_key = (
            [sa.ForeignKey("titulars.id", name="fk_subjects_titulaire_id_titulars", ondelete="SET NULL")]
            if bind.dialect.name != "sqlite"
            else []
        )
        op.add_column("subjects", sa.Column("titulaire_id", sa.Integer(), *foreign_key, nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("subjects")}
    if "ix_subjects_titulaire_id" not in indexes:
        op.create_index("ix_subjects_titulaire_id", "subjects", ["titulaire_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "subjects" not in inspector.get_table_names():
        return
    if "ix_subjects_titulaire_id" in {index["name"] for index in inspector.get_indexes("subjects")}:
        op.drop_index("ix_subjects_titulaire_id", table_name="subjects")
    if "titulaire_id" in {column["name"] for column in sa.inspect(bind).get_columns("subjects")}:
        op.drop_column("subjects", "titulaire_id")
