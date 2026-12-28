"""Génération des états imprimables PDF A4 et A5 via ReportLab (§10, §11, §12 CdC).

Conçu pour une lisibilité optimale à l'impression noir et blanc comme couleur,
100 % hors ligne grâce aux polices TrueType DejaVuSans embarquées localement.
"""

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

FONT_REGULAR = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
_FONTS_REGISTERED = False


def ensure_pdf_fonts(fonts_dir: Path) -> tuple[str, str]:
    """Enregistre les polices locales DejaVuSans une seule fois pour ReportLab."""
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return FONT_REGULAR, FONT_BOLD

    reg_path = fonts_dir / "DejaVuSans.ttf"
    bold_path = fonts_dir / "DejaVuSans-Bold.ttf"
    if reg_path.is_file() and bold_path.is_file():
        pdfmetrics.registerFont(TTFont(FONT_REGULAR, str(reg_path)))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold_path)))
        _FONTS_REGISTERED = True
        return FONT_REGULAR, FONT_BOLD

    return "Helvetica", "Helvetica-Bold"

def _build_styles(font_reg: str, font_bold: str) -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "header_left": ParagraphStyle(
            "HeaderLeft",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=8.5,
            leading=11,
            alignment=1,
        ),
        "header_right": ParagraphStyle(
            "HeaderRight",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=8.5,
            leading=11,
            alignment=1,
        ),
        "doc_title": ParagraphStyle(
            "DocTitle",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=12,
            leading=15,
            alignment=1,
            spaceBefore=2 * mm,
            spaceAfter=2 * mm,
        ),
        "subtitle": ParagraphStyle(
            "DocSubTitle",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=9,
            leading=12,
            alignment=1,
            spaceAfter=3 * mm,
        ),
        "demo_banner": ParagraphStyle(
            "DemoBanner",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=8,
            leading=10,
            alignment=1,
            textColor=colors.HexColor("#7F1D1D"),
            spaceAfter=2 * mm,
        ),
        "cell": ParagraphStyle(
            "Cell",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=8,
            leading=10,
        ),
        "cell_center": ParagraphStyle(
            "CellCenter",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=8,
            leading=10,
            alignment=1,
        ),
        "cell_bold": ParagraphStyle(
            "CellBold",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=8,
            leading=10,
        ),
        "cell_bold_center": ParagraphStyle(
            "CellBoldCenter",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=8,
            leading=10,
            alignment=1,
        ),
        "small": ParagraphStyle(
            "Small",
            parent=base["Normal"],
            fontName=font_reg,
            fontSize=7.5,
            leading=9.5,
        ),
    }

def _safe(text: str | None) -> str:
    return escape(str(text or ""))

def _make_logo_flowable(settings: EstablishmentSettings, paths: RuntimePaths, max_mm: float = 18.0):
    if not settings.logo_filename:
        return ""
    logo_path = paths.logos_dir / settings.logo_filename
    if not logo_path.is_file():
        return ""
    try:
        img = RLImage(str(logo_path))
        box = max_mm * mm
        iw, ih = float(img.imageWidth), float(img.imageHeight)
        if iw > 0 and ih > 0:
            ratio = min(box / iw, box / ih)
            img.drawWidth = iw * ratio
            img.drawHeight = ih * ratio
        return img
    except Exception:
        return ""

def _build_official_header(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    school_year_label: str,
    styles: dict[str, ParagraphStyle],
    usable_width: float,
) -> list:
    elements: list = []
    if paths.is_demo_mode:
        elements.append(
            Paragraph(
                "DOCUMENT DE DÉMONSTRATION — DONNÉES SCOLAIRES FICTIVES (NE PAS UTILISER OFFICIELLEMENT)",
                styles["demo_banner"],
            )
        )

    country_txt = _safe((settings.country or "Burkina Faso").upper())
    motto_txt = _safe(settings.motto or "")
    ceb_txt = _safe(settings.ceb)

    left_lines = [f"<b>{country_txt}</b>", "———"]
    if motto_txt:
        left_lines.append(f"<i>{motto_txt}</i>")
    if ceb_txt:
        left_lines.append(f"CEB : {ceb_txt}")
    left_p = Paragraph("<br/>".join(left_lines), styles["header_left"])

    school_txt = _safe(settings.school_name or "Établissement non renseigné")
    right_lines = [f"<b>{school_txt}</b>"]
    loc_parts = [p for p in (settings.locality, settings.address) if p]
    if loc_parts:
        right_lines.append(_safe(" — ".join(loc_parts)))
    if settings.phone:
        right_lines.append(f"Tél. : {_safe(settings.phone)}")
    right_lines.append(f"<b>Année scolaire : {_safe(school_year_label)}</b>")
    right_p = Paragraph("<br/>".join(right_lines), styles["header_right"])

    logo_flow = _make_logo_flowable(settings, paths)
    if logo_flow != "":
        col_widths = [usable_width * 0.41, usable_width * 0.16, usable_width * 0.43]
        header_tbl = Table([[left_p, logo_flow, right_p]], colWidths=col_widths)
    else:
        col_widths = [usable_width * 0.48, usable_width * 0.52]
        header_tbl = Table([[left_p, right_p]], colWidths=col_widths)

    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#1F2937")),
            ]
        )
    )
    elements.append(header_tbl)
    return elements

def _is_post_primary_or_secondary_class(academic_class) -> bool:
    cycle_name = (getattr(academic_class, "cycle_name", None) or "").casefold()
    if not cycle_name and getattr(academic_class, "educational_cycle", None):
        cycle_name = (academic_class.educational_cycle.name or "").casefold()
    return (
        "secondaire" in cycle_name
        or "secondary" in cycle_name
        or ("post" in cycle_name and ("primaire" in cycle_name or "primary" in cycle_name))
    )

def _bulletin_print_place_date(settings: EstablishmentSettings) -> str:
    today = datetime.now().strftime("%d/%m/%Y")
    locality = (settings.locality or "").strip()
    return f"Fait à {locality}, le {today}" if locality else f"Imprimé le {today}"

def _cycle_signatory_for_bulletin(settings: EstablishmentSettings, academic_class) -> dict[str, str]:
    cycle_name = academic_class.cycle_name or (
        academic_class.educational_cycle.name if academic_class.educational_cycle else ""
    )
    establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
    return cycle_director_for(settings, cycle_name, establishment_id) or {
        "title": "Responsable de cycle",
        "name": "",
    }

def _build_signature_block(
    titulaire_name: str,
    director_title: str,
    director_name: str,
    locality: str | None,
    styles: dict[str, ParagraphStyle],
    usable_width: float,
) -> Table:
    today_str = datetime.now().strftime("%d/%m/%Y")
    place_line = f"Fait à {_safe(locality)}, le {today_str}" if locality else f"Édité le {today_str}"

    right_sig = Paragraph(
        f"{place_line}<br/><b>{_safe(director_title)}</b><br/><br/><br/>{_safe(director_name)}",
        styles["cell_center"],
    )
    if titulaire_name:
        left_sig = Paragraph(
            f"<b>Le / La Titulaire(s) de la classe</b><br/><br/><br/><br/>{_safe(titulaire_name)}",
            styles["cell_center"],
        )
        signature_data = [[left_sig, right_sig]]
        signature_widths = [usable_width * 0.5, usable_width * 0.5]
    else:
        signature_data = [[right_sig]]
        signature_widths = [usable_width]
    sig_tbl = Table(signature_data, colWidths=signature_widths)
    sig_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return sig_tbl

def _footer_canvas_callback(canvas, doc, *, printed_by: str | None = None, printed_at: datetime | None = None):
    canvas.saveState()
    canvas.setFont(FONT_REGULAR if _FONTS_REGISTERED else "Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#4B5563"))
    issued_at = (printed_at or datetime.now()).strftime('%d/%m/%Y %H:%M')
    edition_line = f"{APP_NAME} — Édition du {issued_at}"
    if printed_by:
        edition_line += f" par {printed_by}"
    canvas.drawString(12 * mm, 4 * mm, edition_line)
    canvas.restoreState()

def _stamp_pdf_page_numbers(pdf_bytes: bytes, first_page_number: int, total_pages: int) -> bytes:
    """Appose la pagination du lot aux pages d'un bulletin, avant sa signature QR."""
    document = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for offset, page in enumerate(document):
            page.insert_textbox(
                fitz.Rect(
                    page.rect.width - 45 * mm,
                    page.rect.height - 8 * mm,
                    page.rect.width - 10 * mm,
                    page.rect.height - 1 * mm,
                ),
                f"{first_page_number + offset}/{total_pages}",
                fontname="helv",
                fontsize=7,
                color=(0.325, 0.4, 0.46),
                align=2,
                overlay=True,
            )
        return document.tobytes(garbage=4, deflate=True)
    finally:
        document.close()

__all__ = ['FONT_REGULAR', 'FONT_BOLD', 'ensure_pdf_fonts', '_build_styles', '_safe', '_make_logo_flowable', '_build_official_header', '_is_post_primary_or_secondary_class', '_bulletin_print_place_date', '_cycle_signatory_for_bulletin', '_build_signature_block', '_footer_canvas_callback', '_stamp_pdf_page_numbers']
