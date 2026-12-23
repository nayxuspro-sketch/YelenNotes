"""Façade de compatibilité pour les routes opérationnelles historiques.

Les routes sont réparties par domaine dans des modules dédiés, mais restent
enregistrées sur le même blueprint et accessibles depuis ce module.
"""

from __future__ import annotations

from yelen_notes.blueprints.operations_context import *  # noqa: F401,F403
from yelen_notes.blueprints.operations_context import (
    _is_primary_class,
    _is_secondary_class,
    _load_smsgate_endpoint,
    _normalized_class_cycle,
    _require_network_finance_license,
)

from yelen_notes.blueprints.operations_parent import (
    parent_portal,
    parent_sms_preferences,
    parent_child_bulletin_pdf,
    parent_child_followup,
    family_sms_center,
)
from yelen_notes.blueprints.operations_absences import (
    absences_register_pdf,
    absences_manage,
)
from yelen_notes.blueprints.operations_accounting import accounting_manage
from yelen_notes.blueprints.operations_finance_reports import (
    student_payment_report,
    debtor_register,
    payment_reminders,
    non_debtor_certificates,
    non_debtor_certificate_pdf,
    school_enrollment_certificates,
    school_enrollment_certificate_pdf,
    accounting_export_csv,
)
from yelen_notes.blueprints.operations_finance_payments import (
    finance_schedules_manage,
    student_payment_record,
    student_payment_receipt,
)
