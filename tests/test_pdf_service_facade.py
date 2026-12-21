"""Contrats d'import du service PDF découpé par domaine."""

from yelen_notes.services import (
    pdf_bulletins,
    pdf_certificates,
    pdf_registers,
    pdf_reports,
    pdf_service,
)


def test_legacy_pdf_service_imports_are_preserved():
    functions = (
        ("generate_school_enrollment_certificate_pdf", pdf_certificates),
        ("generate_non_debtor_certificate_pdf", pdf_certificates),
        ("generate_payment_reminders_pdf", pdf_certificates),
        ("generate_school_life_register_pdf", pdf_registers),
        ("generate_debtor_register_pdf", pdf_registers),
        ("generate_period_releve_pdf", pdf_reports),
        ("generate_merit_ranking_pdf", pdf_reports),
        ("generate_synoptic_period_pdf", pdf_reports),
        ("generate_end_of_year_proposition_pdf", pdf_reports),
        ("generate_periodic_bulletins_pdf", pdf_bulletins),
        ("generate_annual_bulletins_pdf", pdf_bulletins),
    )
    for function_name, domain_module in functions:
        assert getattr(pdf_service, function_name) is getattr(domain_module, function_name)

    assert callable(pdf_service.ensure_pdf_fonts)
    assert callable(pdf_service._build_styles)
    assert callable(pdf_service._build_single_annual_bulletin_flowables)
