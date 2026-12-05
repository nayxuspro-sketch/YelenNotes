"""Récupère la migration SQLite des matières sans casser les notes liées."""

from pathlib import Path

from flask_migrate import upgrade as alembic_upgrade

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths


def test_subject_cycle_migration_recovers_orphaned_batch_table_with_existing_grades(tmp_path):
    app = create_app(
        runtime_paths=build_runtime_paths(data_dir_override=tmp_path / "data"),
        auto_init_db=False,
    )
    migrations_dir = str(Path(__file__).resolve().parents[1] / "migrations")

    with app.app_context():
        alembic_upgrade(directory=migrations_dir, revision="j9e0f1a2b3c4")
        now = "2026-11-25 12:00:00"
        statements = [
            "INSERT INTO establishments (id, code, name, created_at, updated_at) VALUES (1, 'TEST', 'École test', :now, :now)",
            "INSERT INTO school_years (id, establishment_id, label, age_reference_date, status, default_director_title, created_at, updated_at) VALUES (1, 1, '2026-2027', '2026-10-01', 'OUVERTE', 'Le Directeur', :now, :now)",
            "INSERT INTO students (id, unique_code, last_name, first_names, sex, birth_date, created_at, updated_at, establishment_id) VALUES (1, 'TEST-1', 'Test', 'Élève', 'M', '2015-01-01', :now, :now, 1)",
            "INSERT INTO academic_classes (id, establishment_id, school_year_id, name, director_name, director_title, titulaire_name, display_order, is_active, created_at, updated_at) VALUES (1, 1, 1, 'CP1', 'Directeur', 'Le Directeur', 'Titulaire', 1, 1, :now, :now)",
            "INSERT INTO evaluation_periods (id, school_year_id, name, short_code, display_order, annual_weight, status, created_at, updated_at) VALUES (1, 1, 'Trimestre 1', 'T1', 1, 1, 'OUVERTE', :now, :now)",
            "INSERT INTO class_enrollments (id, student_id, class_id, roll_number, is_active, created_at, updated_at) VALUES (1, 1, 1, 1, 1, :now, :now)",
            "INSERT INTO subjects (id, class_id, name, coefficient, min_score, max_score, reference_scale, include_in_average, allow_exemption, display_order, is_active, created_at, updated_at) VALUES (1, 1, 'Lecture', 1, 0, 10, 10, 1, 0, 1, 1, :now, :now)",
            "INSERT INTO grades (id, enrollment_id, period_id, subject_id, status, numeric_value, version, created_at, updated_at) VALUES (1, 1, 1, 1, 'NON_SAISIE', NULL, 1, :now, :now)",
            # Simule un staging table abandonné après un précédent lancement.
            "CREATE TABLE _alembic_tmp_subjects (id INTEGER PRIMARY KEY, marker TEXT)",
        ]
        for statement in statements:
            db.session.execute(db.text(statement), {"now": now})
        db.session.commit()

        alembic_upgrade(directory=migrations_dir, revision="k0a1b2c3d4e5")

        inspector = db.inspect(db.engine)
        assert "_alembic_tmp_subjects" not in inspector.get_table_names()
        columns = {column["name"] for column in inspector.get_columns("subjects")}
        assert {"cycle_name", "level_label", "teacher_id"}.issubset(columns)
        assert db.session.execute(db.text("SELECT subject_id FROM grades WHERE id = 1")).scalar_one() == 1

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
