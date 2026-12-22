"""Compatibilité historique pour les routes de rapports financiers."""

from yelen_notes.blueprints.operations_payment_reports import (
    student_payment_report,
    debtor_register,
    payment_reminders,
)
from yelen_notes.blueprints.operations_certificates import (
    non_debtor_certificates,
    non_debtor_certificate_pdf,
    school_enrollment_certificates,
    school_enrollment_certificate_pdf,
    accounting_export_csv,
)
