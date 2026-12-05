"""Récupère une migration SQLite interrompue pendant la reconstruction de subjects."""

from pathlib import Path

from flask_migrate import upgrade as alembic_upgrade

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths


def test_subject_cycle_migration_recovers_orphaned_batch_table(tmp_path):
    app = create_app(
        runtime_paths=build_runtime_paths(data_dir_override=tmp_path / "data"),
        auto_init_db=False,
    )
    migrations_dir = str(Path(__file__).resolve().parents[1] / "migrations")

    with app.app_context():
        alembic_upgrade(directory=migrations_dir, revision="j9e0f1a2b3c4")
        db.session.execute(
            db.text("CREATE TABLE _alembic_tmp_subjects (id INTEGER PRIMARY KEY, marker TEXT)")
        )
        db.session.commit()

        # La migration doit supprimer la copie orpheline quand subjects est intact.
        alembic_upgrade(directory=migrations_dir, revision="k0a1b2c3d4e5")

        inspector = db.inspect(db.engine)
        assert "_alembic_tmp_subjects" not in inspector.get_table_names()
        columns = {column["name"] for column in inspector.get_columns("subjects")}
        assert {"cycle_name", "level_label", "teacher_id"}.issubset(columns)

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
