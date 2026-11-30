"""Migration des anciens versements vers des reçus mono-ligne sans perte d'historique."""

from pathlib import Path

from flask_migrate import upgrade as alembic_upgrade

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.paths import build_runtime_paths


def test_old_student_payments_are_preserved_as_individual_receipts(tmp_path):
    app = create_app(
        runtime_paths=build_runtime_paths(data_dir_override=tmp_path / "data"),
        auto_init_db=False,
    )
    migrations_dir = str(Path(__file__).resolve().parents[1] / "migrations")

    with app.app_context():
        alembic_upgrade(directory=migrations_dir, revision="a0b1c2d3e4f5")
        now = "2026-11-25 12:00:00"
        inserts = [
            "INSERT INTO establishments (id, code, name, created_at, updated_at) VALUES (1, 'TEST', 'École test', :now, :now)",
            "INSERT INTO school_years (id, establishment_id, label, age_reference_date, status, default_director_title, created_at, updated_at) VALUES (1, 1, '2026-2027', '2026-10-01', 'OUVERTE', 'Le Directeur', :now, :now)",
            "INSERT INTO finance_categories (id, establishment_id, name, is_schooling, is_active, created_at, updated_at) VALUES (1, 1, 'Scolarité', 1, 1, :now, :now)",
            "INSERT INTO students (id, unique_code, last_name, first_names, sex, birth_date, created_at, updated_at, establishment_id) VALUES (1, 'TEST-1', 'Test', 'Élève', 'M', '2015-01-01', :now, :now, 1)",
            "INSERT INTO academic_classes (id, establishment_id, school_year_id, name, director_name, director_title, titulaire_name, display_order, is_active, created_at, updated_at) VALUES (1, 1, 1, 'CM2', 'Directeur', 'Le Directeur', 'Titulaire', 1, 1, :now, :now)",
            "INSERT INTO class_enrollments (id, student_id, class_id, roll_number, is_active, created_at, updated_at) VALUES (1, 1, 1, 1, 1, :now, :now)",
            "INSERT INTO fee_schedules (id, establishment_id, school_year_id, category_id, name, academic_level, amount_due, is_active, created_at, updated_at) VALUES (1, 1, 1, 1, 'Tranche 1', 'CM2', 5000, 1, :now, :now)",
            "INSERT INTO student_payments (id, establishment_id, enrollment_id, fee_schedule_id, amount, payment_method, payment_date, receipt_number, fee_category_name_snapshot, fee_name_snapshot, amount_due_snapshot, created_at) VALUES (1, 1, 1, 1, 5000, 'Mobile Money', '2026-11-25', 'REC-2026-0000001', 'Scolarité', 'Tranche 1', 5000, :now)",
        ]
        for statement in inserts:
            db.session.execute(db.text(statement), {"now": now})
        db.session.commit()

        alembic_upgrade(directory=migrations_dir)
        row = db.session.execute(
            db.text("SELECT payment.receipt_number, payment.receipt_id, receipt.receipt_number, receipt.payment_method FROM student_payments AS payment JOIN student_payment_receipts AS receipt ON receipt.id = payment.receipt_id WHERE payment.id = 1")
        ).one()
        assert row == ("REC-2026-0000001", 1, "REC-2026-0000001", "Mobile Money")
        assert db.session.execute(db.text("SELECT COUNT(*) FROM student_payment_receipts")).scalar_one() == 1

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
