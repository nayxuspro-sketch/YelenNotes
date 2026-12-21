"""Génération PDF — Registres scolaires et financiers."""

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

def generate_school_life_register_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    school_year_label: str,
    class_name: str,
    is_primary_class: bool,
    titulaire_name: str | None,
    date_start: date,
    date_end: date,
    records: Sequence[Any],
    signatory_title: str,
    signatory_last_name: str,
    signatory_first_names: str,
) -> bytes:
    """Génère le registre vie scolaire d'une classe sur une période donnée."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)
    margin = 12 * mm
    usable_width = landscape(A4)[0] - 2 * margin
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=margin,
        rightMargin=margin,
        topMargin=12 * mm,
        bottomMargin=53 * mm,
        title=f"Registre vie scolaire - {class_name}",
        author=settings.school_name or APP_NAME,
    )
    story = _build_official_header(
        settings, paths, school_year_label, styles, usable_width
    )
    title_style = ParagraphStyle(
        "SchoolLifeRegisterTitle",
        parent=styles["doc_title"],
        fontSize=16,
        leading=20,
        spaceBefore=5 * mm,
        spaceAfter=2 * mm,
    )
    detail_style = ParagraphStyle(
        "SchoolLifeRegisterDetail",
        parent=styles["subtitle"],
        fontSize=9,
        leading=13,
        spaceAfter=4 * mm,
    )
    cell_style = ParagraphStyle(
        "SchoolLifeRegisterCell",
        parent=styles["cell"],
        fontSize=7.5,
        leading=9,
    )
    cell_center_style = ParagraphStyle(
        "SchoolLifeRegisterCellCenter",
        parent=cell_style,
        alignment=1,
    )
    header_style = ParagraphStyle(
        "SchoolLifeRegisterHeader",
        parent=styles["cell_bold_center"],
        fontSize=7,
        leading=8,
        textColor=colors.white,
    )

    story.append(Paragraph("REGISTRE DE VIE SCOLAIRE", title_style))
    titulaire_detail = (
        f" &nbsp;·&nbsp; Titulaire : <b>{_safe(titulaire_name or '—')}</b>"
        if is_primary_class
        else ""
    )
    story.append(Paragraph(
        f"Classe : <b>{_safe(class_name)}</b>{titulaire_detail}<br/>"
        f"Période : du <b>{date_start.strftime('%d/%m/%Y')}</b> "
        f"au <b>{date_end.strftime('%d/%m/%Y')}</b> &nbsp;·&nbsp; "
        f"Événements enregistrés : <b>{len(records)}</b>",
        detail_style,
    ))

    rows = [[
        Paragraph("DATE", header_style),
        Paragraph("N°", header_style),
        Paragraph("ÉLÈVE", header_style),
        Paragraph("MATIÈRE", header_style),
        Paragraph("ENSEIGNANT / TITULAIRE" if is_primary_class else "ENSEIGNANT", header_style),
        Paragraph("HORAIRE", header_style),
        Paragraph("ÉVÉNEMENT", header_style),
        Paragraph("JUSTIFICATION", header_style),
        Paragraph("MOTIF / OBSERVATION", header_style),
    ]]
    for record in records:
        enrollment = record.enrollment
        subject_name = record.subject.name if record.subject else "—"
        if record.subject:
            teacher_name = (
                record.subject.teacher.full_name
                if record.subject.teacher
                else "Enseignant non affecté"
            )
        elif is_primary_class:
            teacher_name = titulaire_name or "—"
        else:
            teacher_name = "—"
        hours = (
            f"{record.start_time.strftime('%H:%M')} – {record.end_time.strftime('%H:%M')}"
            if record.start_time and record.end_time
            else "—"
        )
        rows.append([
            Paragraph(record.event_date.strftime("%d/%m/%Y"), cell_center_style),
            Paragraph(_safe(enrollment.roll_number or "—"), cell_center_style),
            Paragraph(_safe(enrollment.student.full_name), cell_style),
            Paragraph(_safe(subject_name), cell_style),
            Paragraph(_safe(teacher_name), cell_style),
            Paragraph(_safe(hours), cell_center_style),
            Paragraph(_safe(record.event_type), cell_center_style),
            Paragraph("Justifié" if record.justified else "Non justifié", cell_center_style),
            Paragraph(_safe(record.notes or "—"), cell_style),
        ])
    if len(rows) == 1:
        rows.append([
            Paragraph("Aucun événement enregistré sur cette période.", cell_style),
            "", "", "", "", "", "", "", "",
        ])

    widths = [19 * mm, 10 * mm, 38 * mm, 32 * mm, 39 * mm, 23 * mm, 25 * mm, 29 * mm, usable_width - 215 * mm]
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#20354A")),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#AAB4BF")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("SPAN", (0, 1), (-1, 1)) if len(rows) == 2 and not records else ("ALIGN", (0, 1), (-1, -1), "LEFT"),
    ]))
    story.append(table)

    signatory_full_name = f"{signatory_last_name} {signatory_first_names}".strip()
    footer_place_style = ParagraphStyle(
        "SchoolLifeSignatoryPlace",
        fontName=font_reg,
        fontSize=7.5,
        leading=9,
        alignment=1,
    )
    footer_title_style = ParagraphStyle(
        "SchoolLifeSignatoryTitle",
        fontName=font_reg,
        fontSize=7.5,
        leading=9,
        alignment=1,
    )
    footer_name_style = ParagraphStyle(
        "SchoolLifeSignatoryName",
        fontName=font_bold,
        fontSize=8.5,
        leading=10,
        alignment=1,
    )
    print_date = date.today().strftime("%d/%m/%Y")
    locality = (settings.locality or "").strip()
    place_text = (
        f"Fait à {_safe(locality)}, le {print_date}"
        if locality
        else f"Édité le {print_date}"
    )
    footer_place = Paragraph(place_text, footer_place_style)
    footer_title = Paragraph(_safe(signatory_title), footer_title_style)
    footer_name = Paragraph(_safe(signatory_full_name), footer_name_style)

    def draw_signatory_footer(canvas, _document):
        footer_width = 90 * mm
        footer_x = landscape(A4)[0] - margin - footer_width
        canvas.saveState()
        footer_place.wrap(footer_width, 10 * mm)
        footer_place.drawOn(canvas, footer_x, 42 * mm)
        footer_title.wrap(footer_width, 10 * mm)
        footer_title.drawOn(canvas, footer_x, 34 * mm)
        canvas.setStrokeColor(colors.HexColor("#536676"))
        canvas.setLineWidth(0.5)
        canvas.line(footer_x + 12 * mm, 17 * mm, footer_x + footer_width - 12 * mm, 17 * mm)
        footer_name.wrap(footer_width, 12 * mm)
        footer_name.drawOn(canvas, footer_x, 7 * mm)
        canvas.restoreState()

    doc.build(
        story,
        onFirstPage=draw_signatory_footer,
        onLaterPages=draw_signatory_footer,
        canvasmaker=NumberedCanvas,
    )
    return buffer.getvalue()

def generate_debtor_register_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    school_year_label: str,
    class_sections: Sequence[dict[str, Any]],
    debtor_count: int,
    outstanding_total,
) -> bytes:
    """Génère la fiche des redevables en PDF paysage, paginée et lisible."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    styles = _build_styles(font_reg, font_bold)
    usable_width = landscape(A4)[0] - 20 * mm
    margin = 10 * mm
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=margin,
        rightMargin=margin,
        topMargin=10 * mm,
        bottomMargin=15 * mm,
        title=f"Fiche des redevables - {school_year_label}",
        author=settings.school_name or APP_NAME,
    )
    story: list = _build_official_header(settings, paths, school_year_label, styles, usable_width)
    title_style = ParagraphStyle(
        "DebtorRegisterTitle", parent=styles["doc_title"], fontSize=17, leading=21,
        textColor=colors.HexColor("#15283D"), spaceBefore=5 * mm, spaceAfter=2 * mm,
    )
    subtitle_style = ParagraphStyle(
        "DebtorRegisterSubtitle", parent=styles["subtitle"], fontSize=9.5, leading=12,
        textColor=colors.HexColor("#374151"), spaceAfter=5 * mm,
    )
    class_style = ParagraphStyle(
        "DebtorRegisterClass", parent=styles["cell_bold"], fontSize=12, leading=15,
        textColor=colors.white,
    )
    category_style = ParagraphStyle(
        "DebtorRegisterCategory", parent=styles["cell_bold"], fontSize=10.5, leading=13,
        textColor=colors.HexColor("#172B43"), spaceBefore=4 * mm, spaceAfter=2 * mm,
        keepWithNext=True,
    )
    summary_label_style = ParagraphStyle(
        "DebtorRegisterSummaryLabel", parent=styles["cell_bold_center"], fontSize=8.5, leading=12,
        textColor=colors.HexColor("#405064"),
    )
    summary_value_style = ParagraphStyle(
        "DebtorRegisterSummaryValue", parent=styles["cell_bold_center"], fontSize=16, leading=21,
        textColor=colors.HexColor("#15283D"),
    )
    head_style = ParagraphStyle(
        "DebtorRegisterTableHeader", parent=styles["cell_bold_center"], fontSize=8.5, leading=10,
        textColor=colors.white,
    )
    right_style = ParagraphStyle(
        "DebtorRegisterRight", parent=styles["cell"], fontSize=8.5, leading=11, alignment=2,
    )
    bold_right_style = ParagraphStyle(
        "DebtorRegisterBoldRight", parent=right_style, fontName=font_bold,
    )

    def money(value) -> str:
        return format(value, ",.2f").replace(",", "\u202f").replace(".", ",")

    story.append(Paragraph("FICHE DES REDEVABLES", title_style))
    story.append(Paragraph(
        f"Année scolaire : <b>{_safe(school_year_label)}</b> &nbsp;·&nbsp; "
        "Liste des élèves présentant un solde restant dû, regroupés par classe et catégorie.",
        subtitle_style,
    ))
    summary = Table(
        [
            [
                Paragraph("ÉLÈVES REDEVABLES", summary_label_style),
                Paragraph("SOLDE TOTAL À RECOUVRER", summary_label_style),
            ],
            [
                Paragraph(str(debtor_count), summary_value_style),
                Paragraph(f"{money(outstanding_total)} FCFA", summary_value_style),
            ],
        ],
        colWidths=[usable_width * 0.5, usable_width * 0.5],
        rowHeights=[9 * mm, 13 * mm],
    )
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF2F6")),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#9AA7B4")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C5CDD5")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
    ]))
    story.extend([summary, Spacer(1, 4 * mm)])

    widths = [usable_width * ratio for ratio in (0.06, 0.23, 0.25, 0.15, 0.15, 0.16)]
    for section in class_sections:
        class_name = _safe(section["academic_class"].name)
        level = _safe(section["academic_class"].level_label)
        label = f"CLASSE : {class_name}" + (f" — {level}" if level else "")
        class_bar = Table([[Paragraph(label, class_style)]], colWidths=[usable_width])
        class_bar.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#263B53")),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.extend([Spacer(1, 3 * mm), class_bar])
        for group in section["categories"]:
            category_label = _safe(group["category"].name)
            if group["category"].is_schooling:
                category_label += " — Catégorie de scolarité"
            story.append(Paragraph(
                f"{category_label} &nbsp;·&nbsp; "
                f"<font color='#475569'>Solde de la catégorie : <b>{money(group['remaining'])} FCFA</b></font>",
                category_style,
            ))
            header = [
                Paragraph("N°", head_style),
                Paragraph("ÉLÈVE REDEVABLE", head_style),
                Paragraph("RUBRIQUE(S)", head_style),
                Paragraph("MONTANT DÛ<br/>(FCFA)", head_style),
                Paragraph("DÉJÀ PAYÉ<br/>(FCFA)", head_style),
                Paragraph("RESTE DÛ<br/>(FCFA)", head_style),
            ]
            data = [header]
            for row in group["rows"]:
                enrollment = row["enrollment"]
                student = enrollment.student
                student_label = (
                    f"<b>{_safe(student.full_name)}</b><br/>"
                    f"<font size=7 color='#526171'>Code : {_safe(student.unique_code)}</font>"
                )
                fee_names = ", ".join(row.get("fee_names", []))
                data.append([
                    Paragraph(str(enrollment.roll_number), styles["cell_center"]),
                    Paragraph(student_label, styles["cell"]),
                    Paragraph(_safe(fee_names), styles["cell"]),
                    Paragraph(money(row["due"]), right_style),
                    Paragraph(money(row["paid"]), right_style),
                    Paragraph(money(row["remaining"]), bold_right_style),
                ])
            data.append([
                Paragraph("TOTAL DE LA CATÉGORIE", styles["cell_bold"]), "", "",
                Paragraph(money(group["due"]), bold_right_style),
                Paragraph(money(group["paid"]), bold_right_style),
                Paragraph(money(group["remaining"]), bold_right_style),
            ])
            table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334B65")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#AAB4BF")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("BACKGROUND", (0, 1), (-1, -2), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F4F7FA")]),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E6EBF0")),
                ("SPAN", (0, -1), (2, -1)),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#536273")),
            ]))
            story.extend([table, Spacer(1, 2 * mm)])

    if not class_sections:
        story.append(Paragraph("Aucun solde impayé pour cette année scolaire.", styles["cell_center"]))

    doc.build(
        story,
        onFirstPage=_footer_canvas_callback,
        onLaterPages=_footer_canvas_callback,
        canvasmaker=NumberedCanvas,
    )
    return buffer.getvalue()
