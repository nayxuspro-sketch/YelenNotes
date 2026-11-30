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
        now = "2026-11-25 12:00:00"
        db.session.execute(
            db.text("INSERT INTO establishments (id, code, name, created_at, updated_at) VALUES (1, 'TEST', 'École test', :now, :now)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO school_years (id, establishment_id, label, age_reference_date, status, default_director_title, created_at, updated_at) VALUES (1, 1, '2026-2027', '2026-10-01', 'OUVERTE', 'Le Directeur', :now, :now)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO students (id, unique_code, last_name, first_names, sex, birth_date, created_at, updated_at, establishment_id) VALUES (1, 'TEST-1', 'Test', 'Élève', 'M', '2015-01-01', :now, :now, 1)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO academic_classes (id, establishment_id, school_year_id, name, director_name, director_title, titulaire_name, display_order, is_active, created_at, updated_at) VALUES (1, 1, 1, 'CP1', 'Directeur', 'Le Directeur', 'Titulaire', 1, 1, :now, :now)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO class_enrollments (id, student_id, class_id, roll_number, is_active, created_at, updated_at) VALUES (1, 1, 1, 1, 1, :now, :now)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO student_statuses (id, establishment_id, label, display_order, is_active, created_at, updated_at) VALUES (1, 1, 'PDI', 1, 1, :now, :now)"),
            {"now": now},
        )
        db.session.execute(
            db.text("INSERT INTO enrollment_student_statuses (id, enrollment_id, status_id, created_at) VALUES (1, 1, 1, :now)"),
            {"now": now},
        )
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
        assert db.session.execute(
            db.text("SELECT status_id FROM enrollment_student_statuses WHERE enrollment_id = 1")
        ).scalar_one() == 1

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
