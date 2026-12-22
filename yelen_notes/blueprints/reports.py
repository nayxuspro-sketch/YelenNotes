"""Façade de compatibilité pour les routes de résultats et rapports."""

from __future__ import annotations

from yelen_notes.blueprints.reports_context import *  # noqa: F401,F403
from yelen_notes.blueprints.reports_context import _archive_document, _select_context

from yelen_notes.blueprints.reports_results import (
    period_releve,
    period_releve_pdf,
    period_releve_excel,
    merit_ranking,
    merit_ranking_pdf,
    merit_ranking_excel,
)
from yelen_notes.blueprints.reports_bulletins import (
    _build_bulletin_audio_summary,
    bulletins_center,
    bulletin_audio,
    bulletins_pdf,
    bulletin_signature_public_key_download,
    bulletin_verify_offline,
)
from yelen_notes.blueprints.reports_synoptic import (
    synoptic_report,
    synoptic_report_pdf,
    synoptic_report_excel,
)
from yelen_notes.blueprints.reports_end_of_year import (
    _build_proposition_trace_payload,
    end_of_year_proposition,
    archive_proposition_trace,
    validate_end_of_year_decisions,
    end_of_year_proposition_pdf,
    end_of_year_proposition_excel,
)
