"""Façade de compatibilité des générateurs PDF OviCloud Notes.

Les implémentations sont réparties par domaine dans des modules dédiés; les imports
historiques depuis ``yelen_notes.services.pdf_service`` restent valides.
"""

from __future__ import annotations

from yelen_notes.services.pdf_support import (
    FONT_REGULAR, FONT_BOLD, ensure_pdf_fonts, _build_styles, _safe,
    _make_logo_flowable, _build_official_header,
    _is_post_primary_or_secondary_class, _bulletin_print_place_date,
    _cycle_signatory_for_bulletin, _build_signature_block,
    _footer_canvas_callback, _stamp_pdf_page_numbers,
)
from yelen_notes.services.pdf_certificates import (
    generate_school_enrollment_certificate_pdf,
    generate_non_debtor_certificate_pdf,
    generate_payment_reminders_pdf,
)
from yelen_notes.services.pdf_registers import (
    generate_school_life_register_pdf,
    generate_debtor_register_pdf,
)
from yelen_notes.services.pdf_reports import (
    generate_period_releve_pdf,
    generate_merit_ranking_pdf,
    generate_synoptic_period_pdf,
    generate_end_of_year_proposition_pdf,
)
from yelen_notes.services.pdf_bulletins import (
    _build_single_periodic_bulletin_flowables,
    _generate_signed_bulletin_batch,
    generate_periodic_bulletins_pdf,
    _build_single_annual_bulletin_flowables,
    generate_annual_bulletins_pdf,
)

__all__ = [
    "ensure_pdf_fonts",
    "generate_school_enrollment_certificate_pdf",
    "generate_non_debtor_certificate_pdf",
    "generate_payment_reminders_pdf",
    "generate_school_life_register_pdf",
    "generate_debtor_register_pdf",
    "generate_period_releve_pdf",
    "generate_merit_ranking_pdf",
    "generate_periodic_bulletins_pdf",
    "generate_annual_bulletins_pdf",
    "generate_synoptic_period_pdf",
    "generate_end_of_year_proposition_pdf",
]
