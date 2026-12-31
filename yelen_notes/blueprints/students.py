"""Façade de compatibilité pour les routes de gestion des élèves."""

from __future__ import annotations

from yelen_notes.blueprints.students_context import *  # noqa: F401,F403
from yelen_notes.blueprints.students_context import (
    _network_student_data_enabled,
    _network_student_family_details_enabled,
    _network_student_photos_enabled,
)

from yelen_notes.blueprints.students_registry import (
    student_registry,
    student_record_detail,
    students_list,
)
from yelen_notes.blueprints.students_records import (
    student_statuses_manage,
    alphabetical_class_list,
    student_detail,
    correct_enrollment_class,
)
from yelen_notes.blueprints.students_status_report import (
    student_status_report,
    student_status_report_excel,
)
from yelen_notes.blueprints.students_admin import (
    students_bulk_edit,
    toggle_student_status,
    renumber_class,
)
from yelen_notes.blueprints.students_excel import (
    download_excel_template,
    import_excel,
    export_excel,
)
from yelen_notes.blueprints.students_year_transition import year_transition
from yelen_notes.blueprints.students_transfers import (
    transfer_export,
    transfer_import,
    student_transfer_record_detail,
)
