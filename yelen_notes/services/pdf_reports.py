"""Génération PDF — Relevés, classements et synthèses pédagogiques."""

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

from yelen_notes.models import ANNUAL_WEIGHTED, EstablishmentSettings
from yelen_notes.paths import RuntimePaths
from yelen_notes.services.class_titular_service import class_titular_display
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

def generate_period_releve_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    results: PeriodClassResults,
) -> bytes:
    """Génère le relevé de notes périodique d'une classe en PDF A4 (§10 CdC)."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)

    use_landscape = len(results.subjects) > 4
    page_size = landscape(A4) if use_landscape else A4
    margin = 10 * mm
    usable_width = page_size[0] - 2 * margin

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=14 * mm,
        title=f"Relevé de notes - {results.academic_class.name} - {results.period.name}",
    )

    story: list = []
    story.extend(
        _build_official_header(
            settings,
            paths,
            results.academic_class.school_year.label,
            styles,
            usable_width,
        )
    )

    ac = results.academic_class
    story.append(
        Paragraph(
            f"RELEVÉ DE NOTES — {_safe(ac.name)} — {_safe(results.period.name.upper())}",
            styles["doc_title"],
        )
    )
    stats_line = (
        f"Effectif actif : <b>{results.active_count}</b> (Filles : {results.girls_count} | Garçons : {results.boys_count}) — "
        f"Classés : <b>{results.ranked_count}</b> — "
        f"Moyenne de la classe : <b>{format_decimal_fr(results.class_average, results.decimal_places, results.rounding_mode)} "
        f"/{format_compact_decimal_fr(results.general_scale)}</b>"
    )
    story.append(Paragraph(stats_line, styles["subtitle"]))

    # Construction du tableau principal
    header_row = [
        Paragraph("<b>N°<br/>d’ordre</b>", styles["cell_bold_center"]),
        Paragraph("<b>Nom et Prénoms</b>", styles["cell_bold"]),
        Paragraph("<b>S</b>", styles["cell_bold_center"]),
    ]
    for subj in results.subjects:
        short = _safe((subj.short_label or subj.name)[:12])
        bar = format_compact_decimal_fr(subj.max_score)
        cf = format_compact_decimal_fr(subj.coefficient)
        header_row.append(
            Paragraph(f"<b>{short}</b><br/><font size=6.5>/{bar} (c.{cf})</font>", styles["cell_bold_center"])
        )
    header_row.extend(
        [
            Paragraph("<b>Pts</b>", styles["cell_bold_center"]),
            Paragraph(
                f"<b>Moy.<br/>/{format_compact_decimal_fr(results.general_scale)}</b>",
                styles["cell_bold_center"],
            ),
            Paragraph("<b>Rang</b>", styles["cell_bold_center"]),
            Paragraph("<b>Appréciation</b>", styles["cell_bold_center"]),
        ]
    )

    table_data = [header_row]
    for order_number, row in enumerate(results.active_rows, start=1):
        st = row.enrollment.student
        r_cells = [
            Paragraph(str(order_number), styles["cell_center"]),
            Paragraph(_safe(st.full_name), styles["cell"]),
            Paragraph(st.sex, styles["cell_center"]),
        ]
        for subj in results.subjects:
            c = row.subject_cells[subj.id]
            r_cells.append(Paragraph(_safe(c.display_raw), styles["cell_center"]))
        r_cells.extend(
            [
                Paragraph(
                    format_decimal_fr(row.total_weighted_points, results.decimal_places, results.rounding_mode)
                    if row.is_rankable
                    else "—",
                    styles["cell_center"],
                ),
                Paragraph(f"<b>{_safe(row.display_average)}</b>", styles["cell_bold_center"]),
                Paragraph(_safe(row.rank_label), styles["cell_center"]),
                Paragraph(
                    _safe(row.appreciation if row.is_rankable else row.unranked_reason),
                    styles["cell_center"],
                ),
            ]
        )
        table_data.append(r_cells)

    # Ligne des moyennes par matière
    if results.subjects and results.active_rows:
        avg_row = [
            Paragraph("", styles["cell_center"]),
            Paragraph("<b>Moyenne par matière (sur réf.)</b>", styles["cell_bold"]),
            Paragraph("", styles["cell_center"]),
        ]
        for subj in results.subjects:
            st_sub = results.subject_stats[subj.id]
            avg_row.append(
                Paragraph(
                    f"<b>{format_decimal_fr(st_sub.average_on_ref, results.decimal_places, results.rounding_mode)}</b>",
                    styles["cell_bold_center"],
                )
            )
        avg_row.extend(
            [
                Paragraph("", styles["cell_center"]),
                Paragraph(
                    f"<b>{format_decimal_fr(results.class_average, results.decimal_places, results.rounding_mode)}</b>",
                    styles["cell_bold_center"],
                ),
                Paragraph("", styles["cell_center"]),
                Paragraph("", styles["cell_center"]),
            ]
        )
        table_data.append(avg_row)

    # Calcul dynamique des largeurs de colonnes
    fixed_no = 9 * mm
    fixed_sex = 7 * mm
    fixed_pts = 15 * mm
    fixed_moy = 15 * mm
    fixed_rk = 15 * mm
    fixed_app = 26 * mm
    fixed_name = 46 * mm if use_landscape else 38 * mm
    remaining = usable_width - (
        fixed_no + fixed_name + fixed_sex + fixed_pts + fixed_moy + fixed_rk + fixed_app
    )
    subj_count = max(1, len(results.subjects))
    per_subj_w = max(11 * mm, remaining / subj_count)
    if per_subj_w * len(results.subjects) > remaining and len(results.subjects) > 0:
        per_subj_w = remaining / len(results.subjects)

    col_widths = (
        [fixed_no, fixed_name, fixed_sex]
        + [per_subj_w] * len(results.subjects)
        + [fixed_pts, fixed_moy, fixed_rk, fixed_app]
    )

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 5 * mm))
    story.append(
        KeepTogether(
            [
                _build_signature_block(
                    class_titular_display(ac),
                    ac.director_title,
                    ac.director_name,
                    settings.locality,
                    styles,
                    usable_width,
                )
            ]
        )
    )

    doc.build(
        story,
        onFirstPage=_footer_canvas_callback,
        onLaterPages=_footer_canvas_callback,
        canvasmaker=NumberedCanvas,
    )
    return buf.getvalue()

def generate_merit_ranking_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    results: PeriodClassResults | AnnualClassResults,
    is_annual: bool = False,
) -> bytes:
    """Génère le classement par ordre de mérite (périodique ou annuel) en PDF A4 (§11 CdC)."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)

    margin = 12 * mm
    usable_width = A4[0] - 2 * margin
    buf = io.BytesIO()

    ac = results.academic_class
    scope_title = (
        f"ANNÉE SCOLAIRE {ac.school_year.label}"
        if is_annual
        else results.period.name.upper()  # type: ignore[union-attr]
    )
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=15 * mm,
        title=f"Classement par ordre de mérite - {ac.name}",
    )

    story: list = []
    story.extend(
        _build_official_header(settings, paths, ac.school_year.label, styles, usable_width)
    )
    story.append(
        Paragraph(
            f"CLASSEMENT PAR ORDRE DE MÉRITE — {_safe(ac.name)} — {_safe(scope_title)}",
            styles["doc_title"],
        )
    )

    class_avg_val = results.class_annual_average if is_annual else results.class_average  # type: ignore[union-attr]
    story.append(
        Paragraph(
            f"Élèves classés : <b>{len(results.ranked_rows)}</b> sur {len(results.active_rows)} actifs — "
            f"Moyenne de la classe : <b>{format_decimal_fr(class_avg_val, results.decimal_places, results.rounding_mode)} "
            f"/{format_compact_decimal_fr(results.general_scale)}</b> — "
            f"Admis (≥ moyenne) : <b>{results.pass_count}</b> "
            f"({format_decimal_fr(results.pass_rate_percent, 1)} %)",
            styles["subtitle"],
        )
    )

    headers = [
        Paragraph("<b>N°</b>", styles["cell_bold_center"]),
        Paragraph("<b>Rang</b>", styles["cell_bold_center"]),
        Paragraph("<b>Nom</b>", styles["cell_bold"]),
        Paragraph("<b>Prénoms</b>", styles["cell_bold"]),
        Paragraph("<b>Sexe</b>", styles["cell_bold_center"]),
        Paragraph("<b>Total<br/>points</b>", styles["cell_bold_center"]),
        Paragraph(
            f"<b>Moyenne /{format_compact_decimal_fr(results.general_scale)}</b>",
            styles["cell_bold_center"],
        ),
        Paragraph("<b>Appréciation</b>", styles["cell_bold_center"]),
    ]
    data = [headers]
    for idx, row in enumerate(results.ranked_rows, start=1):
        st = row.enrollment.student
        avg_disp = row.display_annual_average if is_annual else row.display_average  # type: ignore[union-attr]
        data.append(
            [
                Paragraph(str(idx), styles["cell_center"]),
                Paragraph(f"<b>{_safe(row.rank_label)}</b>", styles["cell_bold_center"]),
                Paragraph(_safe(st.last_name), styles["cell"]),
                Paragraph(_safe(st.first_names), styles["cell"]),
                Paragraph(st.sex, styles["cell_center"]),
                Paragraph(
                    f"<b>{format_decimal_fr(row.total_weighted_points, results.decimal_places, results.rounding_mode)}</b>",
                    styles["cell_bold_center"],
                ),
                Paragraph(f"<b>{_safe(avg_disp)}</b>", styles["cell_bold_center"]),
                Paragraph(_safe(row.appreciation), styles["cell_center"]),
            ]
        )

    col_widths = [
        10 * mm,
        16 * mm,
        34 * mm,
        39 * mm,
        10 * mm,
        18 * mm,
        22 * mm,
        usable_width - (149 * mm),
    ]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#374151")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(tbl)

    if results.unranked_active_rows or results.inactive_rows:
        story.append(Spacer(1, 3 * mm))
        excl_parts = []
        if results.unranked_active_rows:
            excl_parts.append(
                f"Élèves actifs non classés ({len(results.unranked_active_rows)}) : "
                + ", ".join(
                    f"{r.enrollment.student.full_name} ({r.unranked_reason})"
                    for r in results.unranked_active_rows
                )
            )
        if results.inactive_rows:
            excl_parts.append(f"Élèves inactifs exclus du classement : {len(results.inactive_rows)}.")
        story.append(Paragraph(_safe(" | ".join(excl_parts)), styles["small"]))

    story.append(Spacer(1, 6 * mm))
    story.append(
        KeepTogether(
            [
                _build_signature_block(
                    class_titular_display(ac),
                    ac.director_title,
                    ac.director_name,
                    settings.locality,
                    styles,
                    usable_width,
                )
            ]
        )
    )

    doc.build(
        story,
        onFirstPage=_footer_canvas_callback,
        onLaterPages=_footer_canvas_callback,
        canvasmaker=NumberedCanvas,
    )
    return buf.getvalue()

def generate_synoptic_period_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    synoptic: SynopticPeriodReport,
    *,
    use_landscape: bool = True,
) -> bytes:
    """Génère le TABLEAU SYNOPTIQUE DES RÉSULTATS SCOLAIRES par période d'évaluation en PDF A4."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)

    page_size = landscape(A4) if use_landscape else A4
    margin = 11 * mm
    usable_width = page_size[0] - 2 * margin

    ac = synoptic.academic_class
    period = synoptic.period
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=10 * mm,
        bottomMargin=15 * mm,
        title=f"Tableau synoptique des résultats scolaires - {ac.name} - {period.name}",
    )

    story: list = []
    story.extend(_build_official_header(settings, paths, ac.school_year.label, styles, usable_width))
    story.append(Paragraph("TABLEAU SYNOPTIQUE DES RÉSULTATS SCOLAIRES", styles["doc_title"]))

    subj_scope_label = "Ensemble des disciplines évaluées"
    if synoptic.selected_subject_id is not None and synoptic.subject_rows:
        subj_scope_label = f"Discipline : {synoptic.subject_rows[0].subject.name}"

    story.append(
        Paragraph(
            f"<b>Classe :</b> {_safe(ac.name)} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Période d'évaluation :</b> {_safe(period.name)} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>{_safe(subj_scope_label)}</b><br/>"
            f"Effectif actif inscrit : <b>{synoptic.enrolled_boys}</b> Garçon(s) + "
            f"<b>{synoptic.enrolled_girls}</b> Fille(s) = <b>{synoptic.enrolled_total}</b> Élève(s)",
            styles["subtitle"],
        )
    )

    pass_rate_style = ParagraphStyle(
        "SynPassRate",
        parent=styles["cell_bold_center"],
        textColor=colors.HexColor("#065F46"),
    )
    pass_label_style = ParagraphStyle(
        "SynPassLabel",
        parent=styles["cell_bold"],
        textColor=colors.HexColor("#065F46"),
    )
    fail_rate_style = ParagraphStyle(
        "SynFailRate",
        parent=styles["cell_bold_center"],
        textColor=colors.HexColor("#991B1B"),
    )
    fail_label_style = ParagraphStyle(
        "SynFailLabel",
        parent=styles["cell_bold"],
        textColor=colors.HexColor("#991B1B"),
    )

    table_data: list[list] = [
        [
            Paragraph("<b>Discipline</b>", styles["cell_bold_center"]),
            Paragraph("<b>Indicateurs statistiques</b>", styles["cell_bold_center"]),
            Paragraph("<b>Garçons</b>", styles["cell_bold_center"]),
            Paragraph("<b>Filles</b>", styles["cell_bold_center"]),
            Paragraph("<b>Total</b>", styles["cell_bold_center"]),
        ]
    ]

    style_cmds: list = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#4B5563")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        # Séparation franche entre Garçons, Filles et Total
        ("LINEBEFORE", (2, 0), (2, -1), 0.9, colors.HexColor("#1F2937")),
        ("LINEBEFORE", (3, 0), (3, -1), 0.7, colors.HexColor("#374151")),
        ("LINEBEFORE", (4, 0), (4, -1), 0.9, colors.HexColor("#1F2937")),
    ]

    # Modifier la couleur du texte d'en-tête pour qu'il ressorte en blanc sur fond bleu officiel
    white_hdr = ParagraphStyle("SynHdrWhite", parent=styles["cell_bold_center"], textColor=colors.white)
    table_data[0] = [
        Paragraph("<b>Discipline</b>", white_hdr),
        Paragraph("<b>Indicateurs statistiques</b>", white_hdr),
        Paragraph("<b>Garçons</b>", white_hdr),
        Paragraph("<b>Filles</b>", white_hdr),
        Paragraph("<b>Total</b>", white_hdr),
    ]

    def _append_synoptic_block(
        disc_html: str,
        boys_b,
        girls_b,
        total_b,
        *,
        is_overall_summary: bool = False,
    ) -> None:
        r0 = len(table_data)
        table_data.append(
            [
                Paragraph(disc_html, styles["cell_bold_center"] if is_overall_summary else styles["cell_bold"]),
                Paragraph("Effectif ayant composé", styles["cell"]),
                Paragraph(str(boys_b.composed), styles["cell_center"]),
                Paragraph(str(girls_b.composed), styles["cell_center"]),
                Paragraph(f"<b>{total_b.composed}</b>", styles["cell_bold_center"]),
            ]
        )
        table_data.append(
            [
                "",
                Paragraph("Effectif ayant obtenu la moyenne", styles["cell"]),
                Paragraph(str(boys_b.passed), styles["cell_center"]),
                Paragraph(str(girls_b.passed), styles["cell_center"]),
                Paragraph(f"<b>{total_b.passed}</b>", styles["cell_bold_center"]),
            ]
        )
        table_data.append(
            [
                "",
                Paragraph("Effectif n'ayant pas obtenu la moyenne", styles["cell"]),
                Paragraph(str(boys_b.failed), styles["cell_center"]),
                Paragraph(str(girls_b.failed), styles["cell_center"]),
                Paragraph(f"<b>{total_b.failed}</b>", styles["cell_bold_center"]),
            ]
        )
        table_data.append(
            [
                "",
                Paragraph("<b>Taux de réussite (%)</b>", pass_label_style),
                Paragraph(f"<b>{_safe(boys_b.display_pass_rate)}</b>", pass_rate_style),
                Paragraph(f"<b>{_safe(girls_b.display_pass_rate)}</b>", pass_rate_style),
                Paragraph(f"<b>{_safe(total_b.display_pass_rate)}</b>", pass_rate_style),
            ]
        )
        table_data.append(
            [
                "",
                Paragraph("<b>Taux d'échec (%)</b>", fail_label_style),
                Paragraph(f"<b>{_safe(boys_b.display_fail_rate)}</b>", fail_rate_style),
                Paragraph(f"<b>{_safe(girls_b.display_fail_rate)}</b>", fail_rate_style),
                Paragraph(f"<b>{_safe(total_b.display_fail_rate)}</b>", fail_rate_style),
            ]
        )

        style_cmds.extend(
            [
                ("SPAN", (0, r0), (0, r0 + 4)),
                ("NOSPLIT", (0, r0), (-1, r0 + 4)),
                ("BACKGROUND", (0, r0), (0, r0 + 4), colors.HexColor("#EFF6FF" if is_overall_summary else "#F8FAFC")),
                ("BACKGROUND", (4, r0), (4, r0 + 2), colors.HexColor("#F3F4F6")),
                ("BACKGROUND", (1, r0 + 1), (3, r0 + 1), colors.HexColor("#FAFAFA")),
                ("BACKGROUND", (1, r0 + 3), (-1, r0 + 3), colors.HexColor("#ECFDF5")),
                ("BACKGROUND", (1, r0 + 4), (-1, r0 + 4), colors.HexColor("#FEF2F2")),
                ("LINEBELOW", (0, r0 + 4), (-1, r0 + 4), 1.2, colors.HexColor("#1F2937")),
            ]
        )
        if is_overall_summary:
            style_cmds.append(("LINEABOVE", (0, r0), (-1, r0), 1.5, colors.HexColor("#1E3A8A")))

    for s_row in synoptic.subject_rows:
        subj = s_row.subject
        disc_html = (
            f"<b>{_safe(subj.name)}</b><br/>"
            f"<font size='7' color='#4B5563'>"
            f"Barème /{format_compact_decimal_fr(subj.max_score)} — "
            f"Seuil : {format_compact_decimal_fr(s_row.pass_threshold_raw)}/{format_compact_decimal_fr(subj.max_score)}"
            f"</font>"
        )
        _append_synoptic_block(disc_html, s_row.boys, s_row.girls, s_row.total, is_overall_summary=False)

    if synoptic.selected_subject_id is None and synoptic.subject_rows:
        gen_scale_str = format_compact_decimal_fr(synoptic.period_results.general_scale)
        gen_thresh_str = format_compact_decimal_fr(synoptic.pass_threshold_general)
        summary_html = (
            f"<b>SYNTHÈSE GÉNÉRALE DE LA CLASSE</b><br/>"
            f"<font size='7' color='#1E3A8A'>"
            f"Moyenne périodique /{gen_scale_str} (Seuil : {gen_thresh_str}/{gen_scale_str})"
            f"</font>"
        )
        _append_synoptic_block(
            summary_html,
            synoptic.overall_boys,
            synoptic.overall_girls,
            synoptic.overall_total,
            is_overall_summary=True,
        )

    if not synoptic.subject_rows:
        table_data.append(
            [
                Paragraph("Aucune discipline configurée pour cette classe.", styles["cell_center"]),
                "",
                "",
                "",
                "",
            ]
        )
        style_cmds.append(("SPAN", (0, 1), (-1, 1)))

    col_disc = usable_width * 0.25
    col_ind = usable_width * 0.36
    col_num = (usable_width - col_disc - col_ind) / 3.0
    col_widths = [col_disc, col_ind, col_num, col_num, col_num]

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)

    # Pied de page officiel : date de génération, titulaire, cachet et signature du responsable
    story.append(Spacer(1, 6 * mm))
    now_str = datetime.now().strftime("%d/%m/%Y à %H:%M")
    today_str = datetime.now().strftime("%d/%m/%Y")
    place_line = (
        f"Fait à {_safe(settings.locality)}, le {today_str}"
        if settings.locality
        else f"Édité le {today_str}"
    )

    titular_display = class_titular_display(ac)
    sig_titulaire = Paragraph(
        f"<b>Le / La Titulaire(s) de la classe</b><br/><br/><br/><br/>{_safe(titular_display)}",
        styles["cell_center"],
    ) if titular_display else None
    stamp_box = Paragraph(
        "<b>Cachet de l'établissement</b><br/><br/><br/><br/>&nbsp;",
        styles["cell_center"],
    )
    sig_director = Paragraph(
        f"{place_line}<br/><b>{_safe(ac.director_title)}</b><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
        styles["cell_center"],
    )
    if sig_titulaire is not None:
        footer_tbl = Table(
            [[sig_titulaire, stamp_box, sig_director]],
            colWidths=[usable_width * 0.35, usable_width * 0.28, usable_width * 0.37],
        )
        stamp_col = 1
    else:
        footer_tbl = Table(
            [[stamp_box, sig_director]],
            colWidths=[usable_width * 0.4, usable_width * 0.6],
        )
        stamp_col = 0
    footer_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (stamp_col, 0), (stamp_col, 0), 0.7, colors.HexColor("#6B7280"), None, (3, 3)),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                Paragraph(f"<i>Fiche générée automatiquement le {now_str}.</i>", styles["small"]),
                Spacer(1, 2 * mm),
                footer_tbl,
            ]
        )
    )

    doc.build(
        story,
        onFirstPage=_footer_canvas_callback,
        onLaterPages=_footer_canvas_callback,
        canvasmaker=NumberedCanvas,
    )
    return buf.getvalue()

def generate_end_of_year_proposition_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    proposition: EndOfYearPropositionReport,
) -> bytes:
    """Génère la fiche « PROPOSITION DE FIN D'ANNÉE » en PDF A4 Paysage multi-pages."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)

    page_size = landscape(A4)
    margin = 10 * mm
    usable_width = page_size[0] - 2 * margin
    buf = io.BytesIO()

    ac = proposition.academic_class
    ann = proposition.annual_results
    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=14 * mm,
        title=f"Proposition de fin d'année - {ac.name} - {ac.school_year.label}",
    )

    story: list = []
    story.extend(
        _build_official_header(settings, paths, ac.school_year.label, styles, usable_width)
    )
    story.append(
        Paragraph(
            "PROPOSITION DE FIN D'ANNÉE",
            styles["doc_title"],
        )
    )

    gen_scale_str = format_compact_decimal_fr(ann.general_scale)
    thresh_str = format_decimal_fr(proposition.pass_threshold, 2, ann.rounding_mode)
    story.append(
        Paragraph(
            f"Classe : <b>{_safe(ac.name)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Effectif total de la classe : <b>{proposition.total_students}</b> "
            f"({proposition.girls_count} Filles / {proposition.boys_count} Garçons) &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Seuil de réussite : <b>{thresh_str} /{gen_scale_str}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Synthèse : <b>{proposition.passe_count}</b> Passe • "
            f"<b>{proposition.redouble_count}</b> Redouble • "
            f"<b>{proposition.undetermined_count}</b> Non déterminé",
            styles["subtitle"],
        )
    )

    header_cells = [
        Paragraph("<b>N° d'ordre</b>", styles["cell_bold_center"]),
        Paragraph("<b>Nom et prénom(s)</b>", styles["cell_bold"]),
        Paragraph("<b>Âge</b>", styles["cell_bold_center"]),
        Paragraph("<b>Sexe</b>", styles["cell_bold_center"]),
        Paragraph("<b>Scolarité</b>", styles["cell_bold_center"]),
        Paragraph("<b>Classe redoublée</b>", styles["cell_bold_center"]),
    ]
    for slot in proposition.period_slots:
        header_cells.append(Paragraph(f"<b>{_safe(slot.header_label)}</b>", styles["cell_bold_center"]))
    header_cells.extend(
        [
            Paragraph(
                f"<b>Moyenne générale annuelle /{gen_scale_str}</b>",
                styles["cell_bold_center"],
            ),
            Paragraph("<b>Rang annuel</b>", styles["cell_bold_center"]),
            Paragraph("<b>Proposition</b>", styles["cell_bold_center"]),
        ]
    )

    table_data: list[list] = [header_cells]
    style_cmds: list[tuple] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
        ("LINEBELOW", (0, 0), (-1, 0), 1.0, colors.HexColor("#111827")),
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#374151")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]

    prop_col_idx = 6 + len(proposition.period_slots) + 2
    rank_col_idx = prop_col_idx - 1
    avg_col_idx = prop_col_idx - 2

    for row in proposition.rows:
        r_idx = len(table_data)
        if row.auto_proposition == PROPOSITION_PASSE:
            prop_html = f"<font color='#065F46'><b>{_safe(row.auto_proposition)}</b></font>"
            style_cmds.append(("BACKGROUND", (prop_col_idx, r_idx), (prop_col_idx, r_idx), colors.HexColor("#ECFDF5")))
        elif row.auto_proposition == PROPOSITION_REDOUBLE:
            # La fiche officielle laisse la cellule vide pour une proposition de redoublement.
            prop_html = ""
        else:
            prop_html = f"<font color='#4B5563'><i>{_safe(row.auto_proposition)}</i></font>"
            style_cmds.append(("BACKGROUND", (prop_col_idx, r_idx), (prop_col_idx, r_idx), colors.HexColor("#F3F4F6")))

        style_cmds.append(("BACKGROUND", (avg_col_idx, r_idx), (rank_col_idx, r_idx), colors.HexColor("#F8FAFC")))

        cells = [
            Paragraph(str(row.order_number), styles["cell_center"]),
            Paragraph(f"<b>{_safe(row.full_name)}</b>", styles["cell"]),
            Paragraph(_safe(row.age_display), styles["cell_center"]),
            Paragraph(_safe(row.sex), styles["cell_center"]),
            Paragraph(_safe(row.schooling_display), styles["cell_center"]),
            Paragraph(_safe(row.repeated_current_class), styles["cell_center"]),
        ]
        for s_disp in row.slot_displays:
            cells.append(Paragraph(_safe(s_disp), styles["cell_center"]))
        cells.extend(
            [
                Paragraph(f"<b>{_safe(row.display_annual_average_2dec)}</b>", styles["cell_bold_center"]),
                Paragraph(f"<b>{_safe(row.display_rank)}</b>", styles["cell_bold_center"]),
                Paragraph(prop_html, styles["cell_center"]),
            ]
        )
        table_data.append(cells)

    if not proposition.rows:
        total_cols = 9 + len(proposition.period_slots)
        empty_row = [Paragraph("Aucun élève actif inscrit dans cette classe.", styles["cell_center"])] + [
            "" for _ in range(total_cols - 1)
        ]
        table_data.append(empty_row)
        style_cmds.append(("SPAN", (0, 1), (-1, 1)))

    n_slots = max(1, len(proposition.period_slots))
    per_slot_w = 19 * mm if n_slots <= 3 else max(14 * mm, (57 * mm) / n_slots)
    w_ord = 13 * mm
    w_age = 15 * mm
    w_sex = 11 * mm
    w_scol = 24 * mm
    w_red = 22 * mm
    w_ann = 25 * mm
    w_rk = 21 * mm
    w_prop = 26 * mm
    fixed_sum = w_ord + w_age + w_sex + w_scol + w_red + (per_slot_w * len(proposition.period_slots)) + w_ann + w_rk + w_prop
    w_name = max(44 * mm, usable_width - fixed_sum)

    col_widths = (
        [w_ord, w_name, w_age, w_sex, w_scol, w_red]
        + [per_slot_w] * len(proposition.period_slots)
        + [w_ann, w_rk, w_prop]
    )

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)

    story.append(Spacer(1, 5 * mm))
    now_str = datetime.now().strftime("%d/%m/%Y à %H:%M")
    today_str = datetime.now().strftime("%d/%m/%Y")
    place_line = (
        f"Fait à {_safe(settings.locality)}, le {today_str}"
        if settings.locality
        else f"Édité le {today_str}"
    )

    titular_display = class_titular_display(ac)
    sig_titulaire = Paragraph(
        f"<b>Le / La Titulaire(s) de la classe</b><br/><br/><br/><br/>{_safe(titular_display)}",
        styles["cell_center"],
    ) if titular_display else None
    stamp_box = Paragraph(
        "<b>Cachet de l'établissement</b><br/><br/><br/><br/>&nbsp;",
        styles["cell_center"],
    )
    sig_director = Paragraph(
        f"{place_line}<br/><b>{_safe(ac.director_title)}</b><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
        styles["cell_center"],
    )
    if sig_titulaire is not None:
        footer_tbl = Table(
            [[sig_titulaire, stamp_box, sig_director]],
            colWidths=[usable_width * 0.35, usable_width * 0.28, usable_width * 0.37],
        )
        stamp_col = 1
    else:
        footer_tbl = Table(
            [[stamp_box, sig_director]],
            colWidths=[usable_width * 0.4, usable_width * 0.6],
        )
        stamp_col = 0
    footer_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (stamp_col, 0), (stamp_col, 0), 0.7, colors.HexColor("#6B7280"), None, (3, 3)),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                Paragraph(
                    f"<i>Fiche de proposition générée le {now_str}. Les décisions définitives relèvent de l'autorité compétente de l'établissement.</i>",
                    styles["small"],
                ),
                Spacer(1, 2 * mm),
                footer_tbl,
            ]
        )
    )

    doc.build(
        story,
        onFirstPage=_footer_canvas_callback,
        onLaterPages=_footer_canvas_callback,
        canvasmaker=NumberedCanvas,
    )
    return buf.getvalue()
