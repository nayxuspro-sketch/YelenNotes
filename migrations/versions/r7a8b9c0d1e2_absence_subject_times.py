"""Ajoute la matière et les horaires aux événements du registre vie scolaire."""

from alembic import op
import sqlalchemy as sa


revision = "r7a8b9c0d1e2"
down_revision = "q5b6c7d8e9f0"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "student_absence_records" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("student_absence_records")}
    if "subject_id" not in columns:
        foreign_key = (
            [sa.ForeignKey("subjects.id", ondelete="SET NULL")]
            if bind.dialect.name != "sqlite"
            else []
        )
        op.add_column(
            "student_absence_records",
            sa.Column("subject_id", sa.Integer(), *foreign_key, nullable=True),
        )
    for column_name in ("start_time", "end_time"):
        if column_name not in columns:
            op.add_column(
                "student_absence_records",
                sa.Column(column_name, sa.Time(), nullable=True),
            )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("student_absence_records")}
    if "ix_student_absence_records_subject_id" not in indexes:
        op.create_index(
            "ix_student_absence_records_subject_id",
            "student_absence_records",
            ["subject_id"],
            unique=False,
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "student_absence_records" not in inspector.get_table_names():
        return
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("student_absence_records")}
    if "ix_student_absence_records_subject_id" in indexes:
        op.drop_index("ix_student_absence_records_subject_id", table_name="student_absence_records")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("student_absence_records")}
    for column_name in ("end_time", "start_time", "subject_id"):
        if column_name in columns:
            op.drop_column("student_absence_records", column_name)
