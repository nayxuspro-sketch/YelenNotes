"""Génération PDF — Bulletins périodiques et annuels."""

from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Sequence
from xml.sax.saxutils import escape

import fitz
import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from yelen_notes.models import ANNUAL_WEIGHTED, ConductPeriodPolicy, EstablishmentSettings
from yelen_notes.paths import RuntimePaths
from yelen_notes.services.class_titular_service import class_titular_display
from yelen_notes.services.conduct_service import conduct_score
from yelen_notes.services.numbered_pdf_canvas import NumberedCanvas
from yelen_notes.services.bulletin_signature_service import (
    load_or_create_bulletin_signing_key,
    sign_bulletin_pdf,
)
from yelen_notes.services.educational_cycles import cycle_director_for
from yelen_notes.services.offline_class_analysis import (
    analyze_student_annual_work,
    analyze_student_period_work,
)
from yelen_notes.version import APP_NAME
from yelen_notes.services.calculation_service import (
    PROPOSITION_NON_DETERMINE,
    PROPOSITION_PASSE,
    PROPOSITION_REDOUBLE,
    AnnualClassResults,
    EndOfYearPropositionReport,
    PeriodClassResults,
    StudentAnnualComputed,
    StudentPeriodComputed,
    SynopticPeriodReport,
    format_compact_decimal_fr,
    format_decimal_fr,
)


from yelen_notes.services.pdf_support import (
    FONT_REGULAR, FONT_BOLD, ensure_pdf_fonts, _build_styles, _safe,
    _make_logo_flowable, _build_official_header,
    _is_post_primary_or_secondary_class, _bulletin_print_place_date,
    _cycle_signatory_for_bulletin, _build_signature_block,
    _footer_canvas_callback, _stamp_pdf_page_numbers,
)

def _build_single_periodic_bulletin_flowables(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    results: PeriodClassResults,
    student_row: StudentPeriodComputed,
    styles: dict[str, ParagraphStyle],
    usable_width: float,
) -> list:
    flow: list = []
    ac = results.academic_class
    st = student_row.enrollment.student
    enr = student_row.enrollment

    flow.extend(_build_official_header(settings, paths, ac.school_year.label, styles, usable_width))
    flow.append(
        Paragraph(
            f"BULLETIN SCOLAIRE — {_safe(results.period.name.upper())}",
            styles["doc_title"],
        )
    )

    # Bloc identité de l'élève
    id_left = Paragraph(
        f"<b>Élève :</b> {_safe(st.full_name)}<br/>"
        f"<b>Matricule :</b> {_safe(st.unique_code)} &nbsp;&nbsp;|&nbsp;&nbsp; <b>N° :</b> {enr.roll_number}<br/>"
        f"<b>Sexe :</b> {'Féminin (F)' if st.sex == 'F' else 'Masculin (M)'} &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"<b>Né(e) le :</b> {st.birth_date.strftime('%d/%m/%Y')} ({student_row.age} ans)",
        styles["cell"],
    )
    id_right = Paragraph(
        f"<b>Classe :</b> {_safe(ac.name)} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Effectif :</b> {results.active_count}<br/>"
        f"<b>Scolarité :</b> {_safe(enr.schooling_status or '—')}<br/>"
        f"<b>Classe redoublée :</b> {_safe(enr.repeated_class_detail or 'Néant')}",
        styles["cell"],
    )
    id_tbl = Table([[id_left, id_right]], colWidths=[usable_width * 0.54, usable_width * 0.46])
    id_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#374151")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F9FAFB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    flow.append(id_tbl)
    flow.append(Spacer(1, 3 * mm))

    # Tableau des disciplines (§12.1 CdC)
    gen_scale_str = format_compact_decimal_fr(results.general_scale)
    subj_headers = [
        Paragraph("<b>Matières</b>", styles["cell_bold"]),
        Paragraph("<b>Note obtenue</b>", styles["cell_bold_center"]),
        Paragraph("<b>Barème</b>", styles["cell_bold_center"]),
        Paragraph("<b>Moy. / Réf.</b>", styles["cell_bold_center"]),
        Paragraph("<b>Coef.</b>", styles["cell_bold_center"]),
        Paragraph("<b>Points</b>", styles["cell_bold_center"]),
        Paragraph("<b>Appréciation</b>", styles["cell_bold_center"]),
    ]
    subj_rows = [subj_headers]

    for subj in results.subjects:
        cell = student_row.subject_cells[subj.id]
        ref_str = format_compact_decimal_fr(subj.reference_scale)
        bar_str = format_compact_decimal_fr(subj.max_score)
        coef_disp = (
            format_compact_decimal_fr(cell.coefficient_applied)
            if cell.coefficient_applied > 0
            else "—"
        )
        moy_ref_disp = (
            f"{cell.display_on_ref} /{ref_str}"
            if cell.on_subject_scale is not None
            else cell.display_on_ref
        )
        subj_rows.append(
            [
                Paragraph(_safe(subj.name), styles["cell"]),
                Paragraph(f"<b>{_safe(cell.display_raw)}</b>", styles["cell_bold_center"]),
                Paragraph(f"/{bar_str}", styles["cell_center"]),
                Paragraph(_safe(moy_ref_disp), styles["cell_center"]),
                Paragraph(_safe(coef_disp), styles["cell_center"]),
                Paragraph(_safe(cell.display_points), styles["cell_center"]),
                Paragraph(_safe(cell.appreciation), styles["cell_center"]),
            ]
        )

    subj_rows.append(
        [
            Paragraph("<b>TOTAUX</b>", styles["cell_bold"]),
            Paragraph("", styles["cell_center"]),
            Paragraph("", styles["cell_center"]),
            Paragraph("", styles["cell_center"]),
            Paragraph(
                f"<b>{format_compact_decimal_fr(student_row.total_coefficients)}</b>",
                styles["cell_bold_center"],
            ),
            Paragraph(
                f"<b>{format_decimal_fr(student_row.total_weighted_points, results.decimal_places, results.rounding_mode)}</b>",
                styles["cell_bold_center"],
            ),
            Paragraph("", styles["cell_center"]),
        ]
    )

    col_w = [
        usable_width * 0.30,
        usable_width * 0.12,
        usable_width * 0.10,
        usable_width * 0.13,
        usable_width * 0.08,
        usable_width * 0.11,
        usable_width * 0.16,
    ]
    grades_tbl = Table(subj_rows, colWidths=col_w, repeatRows=1)
    grades_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3F4F6")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    flow.append(grades_tbl)
    flow.append(Spacer(1, 3 * mm))

    # Encadré synthèse Moyenne générale & Rang
    rank_text = (
        f"{student_row.rank_label} sur {results.ranked_count} classés"
        if student_row.is_rankable
        else f"Non classé ({student_row.unranked_reason})"
    )
    mention_line = (
        f"<br/><b>Distinction :</b> {_safe(student_row.honors_mention)}"
        if student_row.honors_mention
        else ""
    )
    sum_left = Paragraph(
        f"<font size=10><b>MOYENNE GÉNÉRALE : {_safe(student_row.display_average)} / {gen_scale_str}</b></font><br/>"
        f"<b>RANG :</b> {_safe(rank_text)}<br/>"
        f"<b>APPRÉCIATION GÉNÉRALE :</b> {_safe(student_row.appreciation or '—')}"
        f"{mention_line}",
        styles["cell"],
    )
    sum_right = Paragraph(
        f"<b>Repères de la classe :</b><br/>"
        f"Moyenne de la classe : {format_decimal_fr(results.class_average, results.decimal_places, results.rounding_mode)} / {gen_scale_str}<br/>"
        f"Plus forte moyenne : {format_decimal_fr(results.max_average, results.decimal_places, results.rounding_mode)} / {gen_scale_str}<br/>"
        f"Plus faible moyenne : {format_decimal_fr(results.min_average, results.decimal_places, results.rounding_mode)} / {gen_scale_str}",
        styles["cell"],
    )
    sum_tbl = Table([[sum_left, sum_right]], colWidths=[usable_width * 0.56, usable_width * 0.44])
    sum_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#1F2937")),
                ("LINEBEFORE", (1, 0), (1, 0), 0.5, colors.HexColor("#4B5563")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F4F6")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flow.append(sum_tbl)
    conduct_policy = (
        ConductPeriodPolicy.query.filter_by(period_id=results.period.id).first()
        if _is_post_primary_or_secondary_class(ac) else None
    )
    if conduct_policy:
        conduct = conduct_score(enr.id, results.period.id)
        flow.append(Spacer(1, 2 * mm))
        flow.append(Paragraph(
            f"<b>NOTE DE CONDUITE — {_safe(results.period.name)} :</b> "
            f"{format_compact_decimal_fr(conduct['initial'])} − {format_compact_decimal_fr(conduct['penalties'])} "
            f"+ {format_compact_decimal_fr(conduct['bonuses'])} = "
            f"<b>{format_compact_decimal_fr(conduct['score'])} / {format_compact_decimal_fr(conduct_policy.maximum_score)}</b>",
            styles["cell"],
        ))
    flow.append(Spacer(1, 3 * mm))

    # Les signatures du primaire restent inchangées; au post-primaire/secondaire, le bloc indique le lieu et la date d’impression.
    t_obs = _safe(student_row.teacher_observation or enr.observations or "....................................................................................................")
    d_obs = _safe(student_row.director_observation or "....................................................................................................")
    if _is_post_primary_or_secondary_class(ac):
        analysis, recommendations = analyze_student_period_work(results, student_row)
        obs_left = Paragraph(
            f"<b>Analyse du travail de l’élève :</b><br/>{_safe(analysis)}<br/><br/>"
            f"<b>Recommandations pédagogiques :</b><br/>{_safe(recommendations)}<br/><br/>"
            "<font size='7' color='#4B5563'>Analyse locale fondée sur les notes enregistrées; recommandations à valider par l’équipe pédagogique.</font>",
            styles["cell"],
        )
        cycle_signatory = _cycle_signatory_for_bulletin(settings, ac)
        obs_right = Paragraph(
            f"<b>{_safe(_bulletin_print_place_date(settings))}</b><br/><br/>"
            f"<b>{_safe(cycle_signatory['title'])}</b><br/><br/><br/><br/><br/><br/>"
            f"<b>{_safe(cycle_signatory['name'])}</b>",
            styles["cell"],
        )
    else:
        obs_left = Paragraph(
            f"<b>Observations et signature du Titulaire :</b><br/>{t_obs}<br/><br/><br/><br/><br/>"
            f"<b>{_safe(class_titular_display(ac, fallback='Titulaire non renseigné'))}</b>",
            styles["cell"],
        )
        obs_right = Paragraph(
            f"<b>Visa, cachet et observations de la Direction :</b><br/>{d_obs}<br/><br/>"
            f"<b>{_safe(ac.director_title)}</b><br/><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
            styles["cell"],
        )
    obs_tbl = Table([[obs_left, obs_right]], colWidths=[usable_width * 0.50, usable_width * 0.50])
    obs_tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flow.append(obs_tbl)
    return flow

def _generate_signed_bulletin_batch(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    selected_rows: Sequence[StudentPeriodComputed | StudentAnnualComputed],
    *,
    title: str,
    document_type: str,
    empty_message: str,
    build_flowables: Callable[[Any, dict[str, ParagraphStyle], float], list],
    printed_by: str | None = None,
) -> bytes:
    """Construit chaque bulletin séparément, le signe page par page puis assemble le lot."""
    printed_at = datetime.now()

    def bulletin_footer(canvas, doc):
        _footer_canvas_callback(canvas, doc, printed_by=printed_by, printed_at=printed_at)

    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)
    margin = 11 * mm
    usable_width = A4[0] - 2 * margin
    signing_key = load_or_create_bulletin_signing_key(paths) if selected_rows else None
    combined = fitz.open()

    if not selected_rows:
        buffer = io.BytesIO()
        empty_doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=10 * mm,
            bottomMargin=48 * mm,
            title=title,
        )
        empty_doc.build(
            [Paragraph(empty_message, styles["doc_title"])],
            onFirstPage=bulletin_footer,
            onLaterPages=bulletin_footer,
            canvasmaker=NumberedCanvas,
        )
        empty_pdf = fitz.open(stream=buffer.getvalue(), filetype="pdf")
        try:
            combined.insert_pdf(empty_pdf)
        finally:
            empty_pdf.close()
    else:
        bulletin_pdfs: list[bytes] = []
        total_pages = 0

        def unsigned_canvasmaker(*args, **kwargs):
            return NumberedCanvas(*args, page_numbering=False, **kwargs)

        for row in selected_rows:
            buffer = io.BytesIO()
            single_doc = SimpleDocTemplate(
                buffer,
                pagesize=A4,
                leftMargin=margin,
                rightMargin=margin,
                topMargin=10 * mm,
                bottomMargin=48 * mm,  # réserve le cartouche de vérification QR
                title=title,
            )
            single_doc.build(
                build_flowables(row, styles, usable_width),
                onFirstPage=bulletin_footer,
                onLaterPages=bulletin_footer,
                canvasmaker=unsigned_canvasmaker,
            )
            bulletin_pdf = buffer.getvalue()
            bulletin_document = fitz.open(stream=bulletin_pdf, filetype="pdf")
            try:
                total_pages += bulletin_document.page_count
            finally:
                bulletin_document.close()
            bulletin_pdfs.append(bulletin_pdf)

        current_page = 1
        for bulletin_pdf in bulletin_pdfs:
            bulletin_document = fitz.open(stream=bulletin_pdf, filetype="pdf")
            try:
                bulletin_page_count = bulletin_document.page_count
            finally:
                bulletin_document.close()
            numbered_bulletin = _stamp_pdf_page_numbers(bulletin_pdf, current_page, total_pages)
            signed_bytes = sign_bulletin_pdf(
                numbered_bulletin,
                private_key=signing_key,
                issuer_name=settings.school_name or "Établissement",
                document_type=document_type,
            )
            signed_document = fitz.open(stream=signed_bytes, filetype="pdf")
            try:
                combined.insert_pdf(signed_document)
            finally:
                signed_document.close()
            current_page += bulletin_page_count

    combined.set_metadata({"title": title, "author": settings.school_name or "OviCloud Notes"})
    result = combined.tobytes(garbage=4, deflate=True)
    combined.close()
    return result

def generate_periodic_bulletins_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    results: PeriodClassResults,
    enrollment_ids: Sequence[int] | None = None,
    *,
    printed_by: str | None = None,
) -> bytes:
    """Produit des bulletins périodiques A4 signés, chacun avec un QR sur chaque page."""
    if enrollment_ids:
        wanted = set(enrollment_ids)
        selected_rows = [
            r for r in (results.active_rows + results.inactive_rows) if r.enrollment.id in wanted
        ]
    else:
        selected_rows = list(results.active_rows)
    title = f"Bulletins - {results.academic_class.name} - {results.period.name}"
    return _generate_signed_bulletin_batch(
        settings,
        paths,
        selected_rows,
        title=title,
        document_type="periodic",
        empty_message="Aucun élève sélectionné pour l'édition du bulletin.",
        build_flowables=lambda row, styles, width: _build_single_periodic_bulletin_flowables(
            settings, paths, results, row, styles, width
        ),
        printed_by=printed_by,
    )

def _build_single_annual_bulletin_flowables(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    annual_results: AnnualClassResults,
    student_row: StudentAnnualComputed,
    styles: dict[str, ParagraphStyle],
    usable_width: float,
) -> list:
    flow: list = []
    ac = annual_results.academic_class
    st = student_row.enrollment.student
    enr = student_row.enrollment

    flow.extend(_build_official_header(settings, paths, ac.school_year.label, styles, usable_width))
    flow.append(
        Paragraph(
            f"BULLETIN SCOLAIRE ANNUEL — ANNÉE {_safe(ac.school_year.label)}",
            styles["doc_title"],
        )
    )

    id_left = Paragraph(
        f"<b>Élève :</b> {_safe(st.full_name)}<br/>"
        f"<b>Matricule :</b> {_safe(st.unique_code)} &nbsp;&nbsp;|&nbsp;&nbsp; <b>N° :</b> {enr.roll_number}<br/>"
        f"<b>Sexe :</b> {st.sex} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Né(e) le :</b> {st.birth_date.strftime('%d/%m/%Y')} ({student_row.age} ans)",
        styles["cell"],
    )
    id_right = Paragraph(
        f"<b>Classe :</b> {_safe(ac.name)} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Effectif :</b> {len(annual_results.active_rows)}<br/>"
        f"<b>Scolarité :</b> {_safe(enr.schooling_status or '—')}<br/>"
        f"<b>Classe redoublée :</b> {_safe(enr.repeated_class_detail or 'Néant')}",
        styles["cell"],
    )
    id_tbl = Table([[id_left, id_right]], colWidths=[usable_width * 0.54, usable_width * 0.46])
    id_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#374151")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F9FAFB")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    flow.append(id_tbl)
    flow.append(Spacer(1, 3 * mm))

    # Tableau annuel par discipline à travers toutes les périodes
    periods = annual_results.periods
    header = [
        Paragraph("<b>Matières</b>", styles["cell_bold"]),
        Paragraph("<b>Coef.</b>", styles["cell_bold_center"]),
    ]
    for p in periods:
        header.append(Paragraph(f"<b>{_safe(p.short_code)}</b>", styles["cell_bold_center"]))
    header.extend(
        [
            Paragraph("<b>Moy. Annuelle</b>", styles["cell_bold_center"]),
            Paragraph("<b>Appréciation</b>", styles["cell_bold_center"]),
        ]
    )

    rows = [header]
    for subj in annual_results.subjects:
        s_sum = student_row.subject_summaries[subj.id]
        line = [
            Paragraph(_safe(subj.name), styles["cell"]),
            Paragraph(format_compact_decimal_fr(subj.coefficient), styles["cell_center"]),
        ]
        for p in periods:
            line.append(Paragraph(_safe(s_sum.period_displays_on_ref.get(p.id, "—")), styles["cell_center"]))
        line.extend(
            [
                Paragraph(f"<b>{_safe(s_sum.display_annual_subject_average)}</b>", styles["cell_bold_center"]),
                Paragraph(_safe(s_sum.appreciation), styles["cell_center"]),
            ]
        )
        rows.append(line)

    # Lignes récapitulatives des moyennes et rangs périodiques
    recap_avg = [
        Paragraph("<b>MOYENNE PÉRIODIQUE</b>", styles["cell_bold"]),
        Paragraph("", styles["cell_center"]),
    ]
    recap_rank = [
        Paragraph("<b>RANG PÉRIODIQUE</b>", styles["cell_bold"]),
        Paragraph("", styles["cell_center"]),
    ]
    for p in periods:
        recap_avg.append(
            Paragraph(f"<b>{_safe(student_row.period_displays.get(p.id, '—'))}</b>", styles["cell_bold_center"])
        )
        recap_rank.append(
            Paragraph(_safe(student_row.period_ranks.get(p.id, "—")), styles["cell_center"])
        )
    recap_avg.extend(
        [
            Paragraph(f"<b>{_safe(student_row.display_annual_average)}</b>", styles["cell_bold_center"]),
            Paragraph(f"<b>{_safe(student_row.appreciation)}</b>", styles["cell_bold_center"]),
        ]
    )
    recap_rank.extend(
        [
            Paragraph(f"<b>{_safe(student_row.rank_label)}</b>", styles["cell_bold_center"]),
            Paragraph("", styles["cell_center"]),
        ]
    )
    rows.append(recap_avg)
    rows.append(recap_rank)

    p_count = max(1, len(periods))
    fixed_mat = usable_width * 0.30
    fixed_cf = usable_width * 0.08
    fixed_ann = usable_width * 0.15
    fixed_app = usable_width * 0.19
    per_p_w = (usable_width - (fixed_mat + fixed_cf + fixed_ann + fixed_app)) / p_count
    col_w = [fixed_mat, fixed_cf] + ([per_p_w] * len(periods)) + [fixed_ann, fixed_app]

    ann_tbl = Table(rows, colWidths=col_w, repeatRows=1)
    ann_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
                ("BACKGROUND", (0, -2), (-1, -1), colors.HexColor("#F3F4F6")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    flow.append(ann_tbl)
    flow.append(Spacer(1, 3 * mm))

    gen_scale_str = format_compact_decimal_fr(annual_results.general_scale)
    mode_label = (
        "Moyenne pondérée des périodes"
        if annual_results.annual_mode == ANNUAL_WEIGHTED
        else "Moyenne arithmétique des périodes"
    )
    decision_str = student_row.annual_decision_mention
    decision_line = (
        f"<b>DÉCISION DE FIN D'ANNÉE :</b> {_safe(decision_str)}"
        if decision_str
        else "<b>DÉCISION DE FIN D'ANNÉE :</b> "
    )

    syn_left = Paragraph(
        f"<font size=10><b>MOYENNE ANNUELLE : {_safe(student_row.display_annual_average)} / {gen_scale_str}</b></font><br/>"
        f"<b>RANG ANNUEL :</b> {_safe(student_row.rank_label)} sur {len(annual_results.ranked_rows)} classés<br/>"
        f"<b>APPRÉCIATION ANNUELLE :</b> {_safe(student_row.appreciation or '—')}<br/>"
        f"{decision_line}",
        styles["cell"],
    )
    syn_right = Paragraph(
        f"<b>Méthode :</b> {mode_label}<br/>"
        f"Moyenne annuelle classe : {format_decimal_fr(annual_results.class_annual_average, annual_results.decimal_places, annual_results.rounding_mode)} / {gen_scale_str}<br/>"
        f"Plus forte moyenne : {format_decimal_fr(annual_results.max_annual_average, annual_results.decimal_places, annual_results.rounding_mode)} / {gen_scale_str}<br/>"
        f"Plus faible moyenne : {format_decimal_fr(annual_results.min_annual_average, annual_results.decimal_places, annual_results.rounding_mode)} / {gen_scale_str}",
        styles["cell"],
    )
    syn_tbl = Table([[syn_left, syn_right]], colWidths=[usable_width * 0.56, usable_width * 0.44])
    syn_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#1F2937")),
                ("LINEBEFORE", (1, 0), (1, 0), 0.5, colors.HexColor("#4B5563")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F4F6")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flow.append(syn_tbl)
    annual_conduct = []
    if _is_post_primary_or_secondary_class(ac):
        for period in annual_results.periods:
            conduct_policy = ConductPeriodPolicy.query.filter_by(period_id=period.id).first()
            if conduct_policy:
                conduct = conduct_score(enr.id, period.id)
                annual_conduct.append(
                    f"{_safe(period.short_code or period.name)} : "
                    f"{format_compact_decimal_fr(conduct['score'])}/{format_compact_decimal_fr(conduct_policy.maximum_score)} "
                    f"(−{format_compact_decimal_fr(conduct['penalties'])}, +{format_compact_decimal_fr(conduct['bonuses'])})"
                )
    if annual_conduct:
        flow.append(Spacer(1, 2 * mm))
        flow.append(Paragraph("<b>BILAN ANNUEL DE CONDUITE :</b> " + " · ".join(annual_conduct), styles["cell"]))
    flow.append(Spacer(1, 3 * mm))

    t_obs = _safe(student_row.teacher_observation or "....................................................................................................")
    d_obs = _safe(student_row.director_observation or "....................................................................................................")
    if _is_post_primary_or_secondary_class(ac):
        analysis, recommendations = analyze_student_annual_work(annual_results, student_row)
        obs_left = Paragraph(
            f"<b>Analyse du travail de l’élève :</b><br/>{_safe(analysis)}<br/><br/>"
            f"<b>Recommandations pédagogiques :</b><br/>{_safe(recommendations)}<br/><br/>"
            "<font size='7' color='#4B5563'>Analyse locale fondée sur les résultats enregistrés; recommandations à valider par l’équipe pédagogique.</font>",
            styles["cell"],
        )
        cycle_signatory = _cycle_signatory_for_bulletin(settings, ac)
        obs_right = Paragraph(
            f"<b>{_safe(_bulletin_print_place_date(settings))}</b><br/><br/>"
            f"<b>{_safe(cycle_signatory['title'])}</b><br/><br/><br/><br/><br/><br/>"
            f"<b>{_safe(cycle_signatory['name'])}</b>",
            styles["cell"],
        )
    else:
        obs_left = Paragraph(
            f"<b>Appréciation et signature du Titulaire :</b><br/>{t_obs}<br/><br/><br/><br/><br/>"
            f"<b>{_safe(class_titular_display(ac, fallback='Titulaire non renseigné'))}</b>",
            styles["cell"],
        )
        obs_right = Paragraph(
            f"<b>Décision, visa et cachet de la Direction :</b><br/>{d_obs}<br/><br/>"
            f"<b>{_safe(ac.director_title)}</b><br/><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
            styles["cell"],
        )
    obs_tbl = Table([[obs_left, obs_right]], colWidths=[usable_width * 0.50, usable_width * 0.50])
    obs_tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flow.append(obs_tbl)
    return flow

def generate_annual_bulletins_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    annual_results: AnnualClassResults,
    enrollment_ids: Sequence[int] | None = None,
    *,
    printed_by: str | None = None,
) -> bytes:
    """Produit des bulletins annuels A4 signés, chacun avec un QR sur chaque page."""
    if enrollment_ids:
        wanted = set(enrollment_ids)
        selected_rows = [
            r
            for r in (annual_results.active_rows + annual_results.inactive_rows)
            if r.enrollment.id in wanted
        ]
    else:
        selected_rows = list(annual_results.active_rows)
    title = f"Bulletins annuels - {annual_results.academic_class.name}"
    return _generate_signed_bulletin_batch(
        settings,
        paths,
        selected_rows,
        title=title,
        document_type="annual",
        empty_message="Aucun élève sélectionné pour l'édition du bulletin annuel.",
        build_flowables=lambda row, styles, width: _build_single_annual_bulletin_flowables(
            settings, paths, annual_results, row, styles, width
        ),
        printed_by=printed_by,
    )
