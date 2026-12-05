"""Ajoute le cycle, le niveau et l'enseignant aux matières."""

from alembic import op
import sqlalchemy as sa


revision = "k0a1b2c3d4e5"
down_revision = "j9e0f1a2b3c4"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    # If an earlier SQLite launch stopped during batch recreation, discard the
    # stale staging copy only when the original table is still present. If the
    # swap had already removed the original, restore the staged table instead.
    if bind.dialect.name == "sqlite" and "_alembic_tmp_subjects" in table_names:
        if "subjects" in table_names:
            op.drop_table("_alembic_tmp_subjects")
        else:
            op.rename_table("_alembic_tmp_subjects", "subjects")
        inspector = sa.inspect(bind)
        table_names = set(inspector.get_table_names())

    if "subjects" not in table_names:
        return

    columns = {column["name"] for column in inspector.get_columns("subjects")}
    if "cycle_name" not in columns:
        op.add_column("subjects", sa.Column("cycle_name", sa.String(length=80), nullable=True))
    if "level_label" not in columns:
        op.add_column("subjects", sa.Column("level_label", sa.String(length=80), nullable=True))
    if "teacher_id" not in columns:
        teacher_fk = (
            [sa.ForeignKey("users.id", name="fk_subjects_teacher_id_users", ondelete="SET NULL")]
            if bind.dialect.name != "sqlite"
            else []
        )
        op.add_column("subjects", sa.Column("teacher_id", sa.Integer(), *teacher_fk, nullable=True))

    index_names = {index["name"] for index in sa.inspect(bind).get_indexes("subjects")}
    if "teacher_id" in {column["name"] for column in sa.inspect(bind).get_columns("subjects")} and "ix_subjects_teacher_id" not in index_names:
        op.create_index("ix_subjects_teacher_id", "subjects", ["teacher_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "subjects" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("subjects")}
    indexes = {index["name"] for index in inspector.get_indexes("subjects")}
    if "ix_subjects_teacher_id" in indexes:
        op.drop_index("ix_subjects_teacher_id", table_name="subjects")
    # Direct column alterations avoid rebuilding subjects while grades reference it.
    for column in ("teacher_id", "level_label", "cycle_name"):
        if column in columns:
            op.drop_column("subjects", column)
