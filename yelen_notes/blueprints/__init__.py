"""Enregistrement centralisé des Blueprints Flask."""

from flask import Flask

from yelen_notes.blueprints.academics import academics_bp
from yelen_notes.blueprints.admin import admin_bp
from yelen_notes.blueprints.auth import auth_bp
from yelen_notes.blueprints.dashboard import dashboard_bp
from yelen_notes.blueprints.curriculum_coverage import curriculum_coverage_bp
from yelen_notes.blueprints.conduct import conduct_bp
from yelen_notes.blueprints.grades import grades_bp
from yelen_notes.blueprints.licensing import licensing_bp
from yelen_notes.blueprints.multigrade import multigrade_bp
from yelen_notes.blueprints.pedagogical_library import pedagogical_library_bp
from yelen_notes.blueprints.pedagogical_visits import pedagogical_visits_bp
from yelen_notes.blueprints.operations import operations_bp
from yelen_notes.blueprints.paper_assessments import paper_assessments_bp
from yelen_notes.blueprints.rbac_admin import rbac_bp
from yelen_notes.blueprints.reports import reports_bp
from yelen_notes.blueprints.settings import settings_bp
from yelen_notes.blueprints.students import students_bp
from yelen_notes.blueprints.student_cards import student_cards_bp
from yelen_notes.blueprints.titulars import titulars_bp
from yelen_notes.blueprints.timetables import timetables_bp


def register_all_blueprints(app: Flask) -> None:
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(curriculum_coverage_bp)
    app.register_blueprint(conduct_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(academics_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(student_cards_bp)
    app.register_blueprint(titulars_bp)
    app.register_blueprint(grades_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(rbac_bp)
    app.register_blueprint(operations_bp)
    app.register_blueprint(paper_assessments_bp)
    app.register_blueprint(licensing_bp)
    app.register_blueprint(multigrade_bp)
    app.register_blueprint(pedagogical_library_bp)
    app.register_blueprint(pedagogical_visits_bp)
    app.register_blueprint(timetables_bp)
