"""Reprise des rubriques historiques lors de l'ajout des plafonds par niveau."""

from pathlib import Path

from flask_migrate import upgrade as alembic_upgrade

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths


def test_existing_fee_schedules_are_backfilled_as_category_level_totals(tmp_path):
    app = create_app(
        runtime_paths=build_runtime_paths(data_dir_override=tmp_path / "data"),
        auto_init_db=False,
    )
    migrations_dir = str(Path(__file__).resolve().parents[1] / "migrations")

    with app.app_context():
        alembic_upgrade(directory=migrations_dir, revision="8e9f0a1b2c3d")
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
            db.text("INSERT INTO finance_categories (id, establishment_id, name, is_schooling, is_active, created_at, updated_at) VALUES (1, 1, 'Scolarité', 1, 1, :now, :now)"),
            {"now": now},
        )
        schedules = [
            (1, "Tranche CM2 1", "CM2", 4000),
            (2, "Tranche CM2 2", "CM2", 6000),
            (3, "Frais généraux", None, 12000),
        ]
        for schedule_id, name, level, amount in schedules:
            db.session.execute(
                db.text("INSERT INTO fee_schedules (id, establishment_id, school_year_id, category_id, name, academic_level, amount_due, is_active, created_at, updated_at) VALUES (:id, 1, 1, 1, :name, :level, :amount, 1, :now, :now)"),
                {"id": schedule_id, "name": name, "level": level, "amount": amount, "now": now},
            )
        db.session.commit()

        alembic_upgrade(directory=migrations_dir)
        rows = db.session.execute(
            db.text("SELECT academic_level, total_amount FROM fee_category_totals ORDER BY academic_level")
        ).all()
        assert rows == [("*", 12000), ("CM2", 10000)]

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
