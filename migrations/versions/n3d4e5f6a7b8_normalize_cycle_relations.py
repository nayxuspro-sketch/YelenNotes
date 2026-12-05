"""Normalise les cycles, niveaux, responsables et inscriptions annuelles."""

from __future__ import annotations

import json
from datetime import datetime

from alembic import op
import sqlalchemy as sa


revision = "n3d4e5f6a7b8"
down_revision = "m2c3d4e5f6a7"
branch_labels = None
depends_on = None

STANDARD_CYCLES = {
    "primaire": "Primaire",
    "post_primaire_secondaire": "Post-primaire et Secondaire",
    "prescolaire": "Pré-scolaire",
}


def _json(raw, fallback):
    try:
        value = json.loads(raw or "")
        return value if isinstance(value, type(fallback)) else fallback
    except (TypeError, json.JSONDecodeError):
        return fallback


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "establishments" not in tables:
        return

    if "educational_cycles" not in tables:
        op.create_table(
            "educational_cycles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("establishment_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("establishment_id", "name", name="uq_educational_cycle_establishment_name"),
        )
        op.create_index("ix_educational_cycles_establishment_id", "educational_cycles", ["establishment_id"])
    if "educational_levels" not in tables:
        op.create_table(
            "educational_levels",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("cycle_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["cycle_id"], ["educational_cycles.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("cycle_id", "name", name="uq_educational_level_cycle_name"),
        )
        op.create_index("ix_educational_levels_cycle_id", "educational_levels", ["cycle_id"])
    if "cycle_directors" not in tables:
        op.create_table(
            "cycle_directors",
            sa.Column("cycle_id", sa.Integer(), primary_key=True),
            sa.Column("title", sa.String(length=100), nullable=False),
            sa.Column("full_name", sa.String(length=150), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["cycle_id"], ["educational_cycles.id"], ondelete="CASCADE"),
        )
    if "titulaire_cycles" not in tables:
        op.create_table(
            "titulaire_cycles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("titulaire_id", sa.Integer(), nullable=False),
            sa.Column("cycle_id", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["titulaire_id"], ["titulars.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["cycle_id"], ["educational_cycles.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("titulaire_id", "cycle_id", name="uq_titulaire_cycle"),
        )
        op.create_index("ix_titulaire_cycles_titulaire_id", "titulaire_cycles", ["titulaire_id"])
        op.create_index("ix_titulaire_cycles_cycle_id", "titulaire_cycles", ["cycle_id"])

    for table, column, fk_name, target in (
        ("academic_classes", "cycle_id", "fk_academic_classes_cycle_id_educational_cycles", "educational_cycles.id"),
        ("subjects", "cycle_id", "fk_subjects_cycle_id_educational_cycles", "educational_cycles.id"),
        ("subjects", "level_id", "fk_subjects_level_id_educational_levels", "educational_levels.id"),
        ("class_enrollments", "school_year_id", "fk_enrollments_school_year_id_school_years", "school_years.id"),
    ):
        if table not in tables:
            continue
        columns = {item["name"] for item in sa.inspect(bind).get_columns(table)}
        if column in columns:
            continue
        # SQLite can add a nullable FK column directly. Avoid Alembic batch mode here:
        # rebuilding these parent tables can fail when populated child tables reference them.
        column_args = [sa.ForeignKey(target, name=fk_name, ondelete="RESTRICT")] if bind.dialect.name != "sqlite" else []
        op.add_column(
            table,
            sa.Column(column, sa.Integer(), *column_args, nullable=True),
        )
        op.create_index(f"ix_{table}_{column}", table, [column], unique=False)

    now = datetime.utcnow()
    settings = None
    if "establishment_settings" in tables:
        settings = bind.execute(
            sa.text("SELECT educational_cycles_json, custom_cycles_json, selected_custom_cycles_json, cycle_directors_json FROM establishment_settings WHERE id = 1")
        ).mappings().first()
    selected_codes = _json(settings["educational_cycles_json"], []) if settings else []
    all_custom = _json(settings["custom_cycles_json"], []) if settings else []
    active_custom = _json(settings["selected_custom_cycles_json"], []) if settings else []
    director_map = _json(settings["cycle_directors_json"], {}) if settings else {}
    configured = list(STANDARD_CYCLES.values()) + [name for name in all_custom if isinstance(name, str)]
    active_names = {
        STANDARD_CYCLES[code].casefold() for code in selected_codes if code in STANDARD_CYCLES
    } | {name.casefold() for name in active_custom if isinstance(name, str)}

    cycle_ids = {}
    level_ids = {}

    def ensure_cycle(establishment_id, label, active=None):
        clean = " ".join((label or "").split())[:80]
        if not clean:
            return None
        key = (int(establishment_id or 1), clean.casefold())
        if key in cycle_ids:
            if active is not None:
                bind.execute(sa.text("UPDATE educational_cycles SET is_active = :active WHERE id = :id"), {"active": bool(active), "id": cycle_ids[key]})
            return cycle_ids[key]
        row = bind.execute(
            sa.text("SELECT id FROM educational_cycles WHERE establishment_id = :est AND lower(name) = :name"),
            {"est": key[0], "name": clean.casefold()},
        ).first()
        if row:
            cycle_id = row[0]
            if active is not None:
                bind.execute(sa.text("UPDATE educational_cycles SET is_active = :active WHERE id = :id"), {"active": bool(active), "id": cycle_id})
        else:
            is_active = clean.casefold() in active_names if active is None else bool(active)
            bind.execute(
                sa.text("INSERT INTO educational_cycles (establishment_id, name, is_active, created_at, updated_at) VALUES (:est, :name, :active, :created, :updated)"),
                {"est": key[0], "name": clean, "active": is_active, "created": now, "updated": now},
            )
            cycle_id = bind.execute(
                sa.text("SELECT id FROM educational_cycles WHERE establishment_id = :est AND lower(name) = :name"),
                {"est": key[0], "name": clean.casefold()},
            ).scalar_one()
        cycle_ids[key] = int(cycle_id)
        return int(cycle_id)

    def ensure_level(cycle_id, label):
        clean = " ".join((label or "").split())[:80]
        if not clean:
            return None
        key = (int(cycle_id), clean.casefold())
        if key in level_ids:
            return level_ids[key]
        row = bind.execute(
            sa.text("SELECT id FROM educational_levels WHERE cycle_id = :cycle AND lower(name) = :name"),
            {"cycle": key[0], "name": clean.casefold()},
        ).first()
        if row:
            level_id = int(row[0])
        else:
            bind.execute(
                sa.text("INSERT INTO educational_levels (cycle_id, name, created_at) VALUES (:cycle, :name, :created)"),
                {"cycle": key[0], "name": clean, "created": now},
            )
            level_id = int(
                bind.execute(
                    sa.text("SELECT id FROM educational_levels WHERE cycle_id = :cycle AND lower(name) = :name"),
                    {"cycle": key[0], "name": clean.casefold()},
                ).scalar_one()
            )
        level_ids[key] = level_id
        return level_id

    establishments = [row[0] for row in bind.execute(sa.text("SELECT id FROM establishments"))]
    for establishment_id in establishments:
        for label in configured:
            ensure_cycle(establishment_id, label, label.casefold() in active_names)

    if "school_years" in tables and "academic_classes" in tables:
        for cls in bind.execute(sa.text("SELECT c.id, c.establishment_id, c.cycle_name, c.level_label, y.establishment_id AS year_establishment_id FROM academic_classes c LEFT JOIN school_years y ON y.id = c.school_year_id")).mappings():
            est_id = cls["establishment_id"] or cls["year_establishment_id"] or 1
            cycle_name = cls["cycle_name"]
            if cycle_name:
                cycle_id = ensure_cycle(est_id, cycle_name)
                bind.execute(sa.text("UPDATE academic_classes SET cycle_id = :cycle WHERE id = :id"), {"cycle": cycle_id, "id": cls["id"]})
                if cls["level_label"]:
                    ensure_level(cycle_id, cls["level_label"])

    if "subjects" in tables and "academic_classes" in tables:
        for subject in bind.execute(sa.text("SELECT s.id, s.cycle_name, s.level_label, c.cycle_name AS class_cycle, c.level_label AS class_level, c.establishment_id, c.cycle_id FROM subjects s JOIN academic_classes c ON c.id = s.class_id LEFT JOIN school_years y ON y.id = c.school_year_id")).mappings():
            cycle_name = subject["cycle_name"] or subject["class_cycle"]
            cycle_id = subject["cycle_id"]
            if not cycle_id and cycle_name:
                cycle_id = ensure_cycle(subject["establishment_id"] or 1, cycle_name)
            level_name = subject["level_label"] or subject["class_level"]
            level_id = ensure_level(cycle_id, level_name) if cycle_id and level_name else None
            bind.execute(sa.text("UPDATE subjects SET cycle_id = :cycle, level_id = :level WHERE id = :id"), {"cycle": cycle_id, "level": level_id, "id": subject["id"]})

    if "titulars" in tables:
        for titulaire in bind.execute(sa.text("SELECT id, establishment_id, cycle_names_json FROM titulars")).mappings():
            for label in _json(titulaire["cycle_names_json"], []):
                cycle_id = ensure_cycle(titulaire["establishment_id"], label)
                if cycle_id:
                    bind.execute(
                        sa.text("INSERT INTO titulaire_cycles (titulaire_id, cycle_id) SELECT :titulaire, :cycle WHERE NOT EXISTS (SELECT 1 FROM titulaire_cycles WHERE titulaire_id = :titulaire AND cycle_id = :cycle)"),
                        {"titulaire": titulaire["id"], "cycle": cycle_id},
                    )

    if director_map:
        for label, profile in director_map.items():
            if not isinstance(profile, dict):
                continue
            cycle_id = ensure_cycle(1, label)
            title = str(profile.get("title") or "").strip()[:100]
            full_name = str(profile.get("name") or "").strip()[:150]
            if cycle_id and title and full_name:
                existing = bind.execute(
                    sa.text("SELECT cycle_id FROM cycle_directors WHERE cycle_id = :cycle"),
                    {"cycle": cycle_id},
                ).first()
                values = {"cycle": cycle_id, "title": title, "name": full_name, "updated": now}
                if existing:
                    bind.execute(
                        sa.text("UPDATE cycle_directors SET title = :title, full_name = :name, updated_at = :updated WHERE cycle_id = :cycle"),
                        values,
                    )
                else:
                    bind.execute(
                        sa.text("INSERT INTO cycle_directors (cycle_id, title, full_name, updated_at) VALUES (:cycle, :title, :name, :updated)"),
                        values,
                    )

    if "class_enrollments" in tables and "academic_classes" in tables:
        bind.execute(
            sa.text("UPDATE class_enrollments SET school_year_id = (SELECT school_year_id FROM academic_classes WHERE academic_classes.id = class_enrollments.class_id) WHERE school_year_id IS NULL")
        )
        # A unique index enforces the annual rule without rebuilding the table.
        # Keep the added column nullable for old/manual rows; the ORM always populates it.
        op.create_index(
            "uq_enrollment_student_school_year",
            "class_enrollments",
            ["student_id", "school_year_id"],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "class_enrollments" in tables and "school_year_id" in {col["name"] for col in sa.inspect(bind).get_columns("class_enrollments")}:
        op.drop_index("uq_enrollment_student_school_year", table_name="class_enrollments")
        op.drop_index("ix_class_enrollments_school_year_id", table_name="class_enrollments")
        op.drop_column("class_enrollments", "school_year_id")
    for table, column, constraint_name in (
        ("subjects", "level_id", "fk_subjects_level_id_educational_levels"),
        ("subjects", "cycle_id", "fk_subjects_cycle_id_educational_cycles"),
        ("academic_classes", "cycle_id", "fk_academic_classes_cycle_id_educational_cycles"),
    ):
        if table in tables and column in {col["name"] for col in sa.inspect(bind).get_columns(table)}:
            op.drop_index(f"ix_{table}_{column}", table_name=table)
            op.drop_column(table, column)
    for table in ("titulaire_cycles", "cycle_directors", "educational_levels", "educational_cycles"):
        if table in tables:
            op.drop_table(table)
