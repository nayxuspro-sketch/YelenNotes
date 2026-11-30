"""Récupération d'une migration SQLite de statuts interrompue avant le remplacement de table."""

from pathlib import Path

from flask_migrate import upgrade as alembic_upgrade

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths


def test_finance_migration_removes_orphaned_sqlite_batch_table(tmp_path):
    app = create_app(
        runtime_paths=build_runtime_paths(data_dir_override=tmp_path / "data"),
        auto_init_db=False,
    )
    migrations_dir = str(Path(__file__).resolve().parents[1] / "migrations")

    with app.app_context():
        alembic_upgrade(directory=migrations_dir, revision="7d9e0f1a2b3c")
        db.session.execute(
            db.text("CREATE TABLE _alembic_tmp_student_statuses (id INTEGER PRIMARY KEY)")
        )
        db.session.commit()

        # Simule une ancienne tentative interrompue : Alembic n'a pas avancé
        # sa version, la table d'origine existe toujours, mais le staging reste.
        alembic_upgrade(directory=migrations_dir)

        inspector = db.inspect(db.engine)
        tables = set(inspector.get_table_names())
        columns = {column["name"] for column in inspector.get_columns("student_statuses")}
        assert "student_statuses" in tables
        assert "_alembic_tmp_student_statuses" not in tables
        assert "is_schooling_mandatory" in columns
        assert {"finance_categories", "fee_schedules", "student_payments"}.issubset(tables)

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
