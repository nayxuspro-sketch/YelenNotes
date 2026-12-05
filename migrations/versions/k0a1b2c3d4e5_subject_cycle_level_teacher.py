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
    with op.batch_alter_table("subjects") as batch_op:
        if "cycle_name" not in columns:
            batch_op.add_column(sa.Column("cycle_name", sa.String(length=80), nullable=True))
        if "level_label" not in columns:
            batch_op.add_column(sa.Column("level_label", sa.String(length=80), nullable=True))
        if "teacher_id" not in columns:
            batch_op.add_column(
                sa.Column(
                    "teacher_id",
                    sa.Integer(),
                    sa.ForeignKey("users.id", name="fk_subjects_teacher_id_users", ondelete="SET NULL"),
                    nullable=True,
                )
            )
            batch_op.create_index("ix_subjects_teacher_id", ["teacher_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "subjects" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("subjects")}
    with op.batch_alter_table("subjects") as batch_op:
        if "teacher_id" in columns:
            batch_op.drop_index("ix_subjects_teacher_id")
            batch_op.drop_column("teacher_id")
        for column in ("level_label", "cycle_name"):
            if column in columns:
                batch_op.drop_column(column)
