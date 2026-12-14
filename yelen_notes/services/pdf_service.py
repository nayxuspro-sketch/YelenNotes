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

    left_sig = Paragraph(
        f"<b>Le / La Titulaire de la classe</b><br/><br/><br/><br/>{_safe(titulaire_name)}",
        styles["cell_center"],
    )
    right_sig = Paragraph(
        f"{place_line}<br/><b>{_safe(director_title)}</b><br/><br/><br/>{_safe(director_name)}",
        styles["cell_center"],
    )
    sig_tbl = Table([[left_sig, right_sig]], colWidths=[usable_width * 0.5, usable_width * 0.5])
    sig_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return sig_tbl


def _footer_canvas_callback(canvas, doc):
    canvas.saveState()
    canvas.setFont(FONT_REGULAR if _FONTS_REGISTERED else "Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#4B5563"))
    canvas.drawString(12 * mm, 4 * mm, f"{APP_NAME} — Édition du {datetime.now().strftime('%d/%m/%Y %H:%M')}")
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


def generate_school_enrollment_certificate_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    *,
    school_year_label: str,
    student_name: str,
    student_code: str,
    student_sex: str,
    birth_date: date,
    class_name: str,
    issue_date: date,
    signatory_name: str,
    signatory_title: str,
    printed_by: str,
    birth_place: str | None = None,
    father_name: str | None = None,
    mother_name: str | None = None,
) -> bytes:
    """Génère un certificat de scolarité A5 au style institutionnel."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    buffer = io.BytesIO()
    page_width, page_height = A5
    pdf = NumberedCanvas(buffer, pagesize=A5, pageCompression=1)
    pdf.setTitle(f"Certificat de scolarité - {student_name} - {school_year_label}")
    pdf.setAuthor(settings.school_name or APP_NAME)

    primary = colors.HexColor("#174C45")
    accent = colors.HexColor("#B58A45")
    ink = colors.HexColor("#24323A")
    muted = colors.HexColor("#687780")
    pale = colors.HexColor("#F2F6F4")
    line = colors.HexColor("#D7E0DC")

    left = 13 * mm
    right = page_width - left
    usable_width = right - left
    center_x = (left + right) / 2
    right_column_center = center_x + usable_width / 4

    # Cadre discret et filet latéral pour donner une finition de document officiel.
    pdf.setStrokeColor(colors.HexColor("#C8D3CE"))
    pdf.setLineWidth(0.6)
    pdf.roundRect(5.5 * mm, 5.5 * mm, page_width - 11 * mm, page_height - 11 * mm, 3 * mm, stroke=1, fill=0)
    pdf.setFillColor(accent)
    pdf.roundRect(8 * mm, 8 * mm, 1.2 * mm, page_height - 16 * mm, 0.6 * mm, stroke=0, fill=1)

    school_name = settings.school_name or "Établissement scolaire"
    header_top = page_height - 12 * mm
    logo = _make_logo_flowable(settings, paths, max_mm=18)
    if logo != "":
        logo.drawOn(pdf, left + 2 * mm, header_top - 20 * mm)

    header_text_left = left + (23 * mm if logo != "" else 3 * mm)
    header_text_width = right - header_text_left - 2 * mm
    school_style = ParagraphStyle(
        "EnrollmentCertificateSchool", fontName=font_bold, fontSize=11, leading=13,
        alignment=1, textColor=primary,
    )
    school_para = Paragraph(_safe(school_name.upper()), school_style)
    _, school_height = school_para.wrap(header_text_width, 16 * mm)
    school_para.drawOn(pdf, header_text_left, header_top - school_height)

    motto = (getattr(settings, "establishment_motto", "") or "").strip()
    header_cursor = header_top - school_height - 3 * mm
    if motto:
        motto_style = ParagraphStyle(
            "EnrollmentCertificateMotto", fontName=font_reg, fontSize=8, leading=9,
            alignment=1, textColor=muted,
        )
        motto_para = Paragraph(_safe(motto.upper()), motto_style)
        _, motto_height = motto_para.wrap(header_text_width, 8 * mm)
        motto_para.drawOn(pdf, header_text_left, header_cursor - motto_height)
        header_cursor -= motto_height + 1.5 * mm
    if settings.phone:
        pdf.setFont(font_reg, 7.5)
        pdf.setFillColor(muted)
        pdf.drawCentredString(header_text_left + header_text_width / 2, header_cursor - 2 * mm, f"Tél. : {settings.phone}")

    header_rule_y = page_height - 42 * mm
    pdf.setStrokeColor(line)
    pdf.setLineWidth(0.7)
    pdf.line(left + 2 * mm, header_rule_y, right - 2 * mm, header_rule_y)
    pdf.setStrokeColor(accent)
    pdf.setLineWidth(1.6)
    pdf.line(center_x - 12 * mm, header_rule_y, center_x + 12 * mm, header_rule_y)

    title_y = header_rule_y - 12 * mm
    pdf.setFillColor(primary)
    pdf.setFont(font_bold, 15)
    pdf.drawCentredString(center_x, title_y, "CERTIFICAT DE SCOLARITÉ")

    year_box_width = 64 * mm
    year_box_height = 7 * mm
    year_box_y = title_y - 13 * mm
    pdf.setFillColor(pale)
    pdf.roundRect(center_x - year_box_width / 2, year_box_y, year_box_width, year_box_height, 3.5 * mm, stroke=0, fill=1)
    pdf.setFillColor(primary)
    pdf.setFont(font_bold, 8)
    pdf.drawCentredString(center_x, year_box_y + 2.3 * mm, f"ANNÉE SCOLAIRE  {school_year_label}")

    feminine = (student_sex or "").upper() == "F"
    enrolled_word = "inscrite" if feminine else "inscrit"
    born_word = "née" if feminine else "né"
    pronoun = "elle" if feminine else "il"
    gender_label = "féminin" if feminine else "masculin"
    intro = Paragraph(
        f"Je soussigné(e) <b>{_safe(signatory_name)}</b>, {_safe(signatory_title)} de "
        f"<b>{_safe(school_name)}</b>, certifie que :",
        ParagraphStyle(
            "EnrollmentCertificateIntro", fontName=font_reg, fontSize=8.5, leading=11,
            alignment=1, textColor=ink,
        ),
    )
    _, intro_height = intro.wrap(usable_width - 8 * mm, 18 * mm)
    intro_top = year_box_y - 5 * mm
    intro.drawOn(pdf, left + 4 * mm, intro_top - intro_height)

    student_style = ParagraphStyle(
        "EnrollmentCertificateStudentName", fontName=font_bold, fontSize=14, leading=17,
        alignment=1, textColor=primary,
    )
    student_para = Paragraph(_safe(student_name), student_style)
    _, student_height = student_para.wrap(usable_width - 16 * mm, 18 * mm)
    name_box_height = max(12 * mm, student_height + 4 * mm)
    name_box_top = intro_top - intro_height - 4 * mm
    name_box_y = name_box_top - name_box_height
    pdf.setFillColor(colors.HexColor("#F7F9F8"))
    pdf.setStrokeColor(line)
    pdf.setLineWidth(0.6)
    pdf.roundRect(left + 4 * mm, name_box_y, usable_width - 8 * mm, name_box_height, 2 * mm, stroke=1, fill=1)
    student_para.drawOn(pdf, left + 8 * mm, name_box_y + (name_box_height - student_height) / 2)

    statement = Paragraph(
        f"{born_word.capitalize()} le <b>{birth_date.strftime('%d/%m/%Y')}</b>, de sexe {gender_label}, "
        f"{pronoun} est régulièrement {enrolled_word} en classe de <b>{_safe(class_name)}</b> "
        f"pour l'année scolaire <b>{_safe(school_year_label)}</b>.",
        ParagraphStyle(
            "EnrollmentCertificateStatement", fontName=font_reg, fontSize=9.2, leading=12,
            alignment=1, textColor=ink,
        ),
    )
    _, statement_height = statement.wrap(usable_width - 8 * mm, 20 * mm)
    statement_top = name_box_y - 4 * mm
    statement.drawOn(pdf, left + 4 * mm, statement_top - statement_height)

    def detail_cell(label: str, value: str) -> Paragraph:
        markup = (
            f'<font size="6.5" color="#687780">{_safe(label.upper())}</font><br/>'
            f'<font name="{font_bold}" size="8.2" color="#24323A">{_safe(value)}</font>'
        )
        return Paragraph(
            markup,
            ParagraphStyle(
                "EnrollmentCertificateDetailCell", fontName=font_reg, fontSize=8,
                leading=10, alignment=0,
            ),
        )

    gender_label = "Féminin" if feminine else "Masculin"
    second_row_label = "Lieu de naissance" if (birth_place or "").strip() else "Sexe"
    second_row_value = (birth_place or "").strip() or gender_label
    detail_rows = [
        [detail_cell("Matricule", student_code), detail_cell("Classe", class_name)],
        [detail_cell("Date de naissance", birth_date.strftime("%d/%m/%Y")), detail_cell(second_row_label, second_row_value)],
    ]
    if (father_name or "").strip() or (mother_name or "").strip():
        detail_rows.append(
            [
                detail_cell("Nom du père", (father_name or "").strip() or "—"),
                detail_cell("Nom de la mère", (mother_name or "").strip() or "—"),
            ]
        )
    detail_table = Table(detail_rows, colWidths=[usable_width / 2, usable_width / 2], hAlign="LEFT")
    detail_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pale),
                ("BOX", (0, 0), (-1, -1), 0.6, line),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.white),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    _, detail_height = detail_table.wrap(usable_width, 45 * mm)
    detail_top = statement_top - statement_height - 5 * mm
    detail_table.drawOn(pdf, left, detail_top - detail_height)

    closing = Paragraph(
        "En foi de quoi, le présent certificat lui est délivré pour servir et valoir ce que de droit.",
        ParagraphStyle(
            "EnrollmentCertificateClosing", fontName=font_reg, fontSize=8.2, leading=10,
            alignment=1, textColor=muted,
        ),
    )
    _, closing_height = closing.wrap(usable_width - 8 * mm, 15 * mm)
    closing_top = detail_top - detail_height - 5 * mm
    closing.drawOn(pdf, left + 4 * mm, closing_top - closing_height)

    locality = (settings.locality or "").strip()
    place = f"Fait à {locality}, le {issue_date.strftime('%d/%m/%Y')}" if locality else f"Fait le {issue_date.strftime('%d/%m/%Y')}"
    signature_y = 14 * mm
    signature_center = right_column_center
    pdf.setFillColor(ink)
    pdf.setFont(font_reg, 8)
    pdf.drawCentredString(signature_center, 44 * mm, place)
    pdf.setStrokeColor(line)
    pdf.setLineWidth(0.6)
    pdf.line(signature_center - 24 * mm, 34 * mm, signature_center + 24 * mm, 34 * mm)
    pdf.setFillColor(muted)
    pdf.setFont(font_reg, 7.5)
    pdf.drawCentredString(signature_center, 29 * mm, signatory_title)
    pdf.setFillColor(primary)
    pdf.setFont(font_bold, 8.5)
    pdf.drawCentredString(signature_center, signature_y, signatory_name)

    qr_contents = (
        f"Matricule : {student_code}\n"
        f"Nom et prénom : {student_name}\n"
        f"Classe : {class_name}"
    )
    qr_buffer = io.BytesIO()
    qrcode.make(qr_contents).save(qr_buffer, format="PNG")
    qr_buffer.seek(0)
    qr_box_x = left + 3 * mm
    qr_box_y = 10 * mm
    qr_box_width = 27 * mm
    qr_box_height = 31 * mm
    pdf.setFillColor(colors.white)
    pdf.setStrokeColor(line)
    pdf.setLineWidth(0.6)
    pdf.roundRect(qr_box_x, qr_box_y, qr_box_width, qr_box_height, 1.5 * mm, stroke=1, fill=1)
    pdf.setFillColor(muted)
    pdf.setFont(font_bold, 5.8)
    pdf.drawCentredString(qr_box_x + qr_box_width / 2, qr_box_y + 26.5 * mm, "DOSSIER ÉLÈVE")
    qr_size = 20 * mm
    pdf.drawImage(
        ImageReader(qr_buffer), qr_box_x + (qr_box_width - qr_size) / 2,
        qr_box_y + 3 * mm, width=qr_size, height=qr_size, mask="auto",
    )
    pdf.setFillColor(muted)
    pdf.setFont(font_reg, 6.5)
    pdf.drawString(left + 32 * mm, 8 * mm, f"Édité par : {printed_by}")

    pdf.save()
    return buffer.getvalue()
def generate_non_debtor_certificate_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    *,
    school_year_label: str,
    student_name: str,
    student_code: str,
    class_name: str,
    issue_date: date,
    signatory_name: str,
    signatory_title: str,
) -> bytes:
    """Génère une attestation A4 uniquement après validation du solde de scolarité."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    buffer = io.BytesIO()
    page_width, page_height = A4
    pdf = NumberedCanvas(buffer, pagesize=A4, pageCompression=1)
    pdf.setTitle(f"Attestation de non-redevance - {student_name} - {school_year_label}")
    pdf.setAuthor(settings.school_name or APP_NAME)
    left = 40 * mm
    right = page_width - left
    usable_width = right - left

    # En-tête institutionnel inspiré du modèle fourni.
    header_bottom = page_height - 58 * mm
    header_height = 43 * mm
    pdf.setStrokeColor(colors.HexColor("#555555"))
    pdf.setLineWidth(0.8)
    pdf.roundRect(left, header_bottom, usable_width, header_height, 5 * mm, stroke=1, fill=0)

    logo_flow = _make_logo_flowable(settings, paths, max_mm=25)
    if logo_flow != "":
        logo_x = left + 6 * mm
        logo_y = header_bottom + 8 * mm
        logo_flow.drawWidth = min(logo_flow.drawWidth, 25 * mm)
        logo_flow.drawHeight = min(logo_flow.drawHeight, 25 * mm)
        logo_flow.drawOn(pdf, logo_x, logo_y)

    header_center_x = (left + right) / 2
    school_name = settings.school_name or "Établissement scolaire"
    school_style = ParagraphStyle(
        "NonDebtorSchoolName", fontName=font_bold, fontSize=15, leading=18,
        alignment=1, textColor=colors.black,
    )
    school_para = Paragraph(_safe(school_name.upper()), school_style)
    _, school_height = school_para.wrap(usable_width - 55 * mm, 24 * mm)
    school_para.drawOn(pdf, left + 42 * mm, header_bottom + header_height - school_height - 4 * mm)

    motto = (settings.motto or "").strip()
    motto_style = ParagraphStyle(
        "NonDebtorMotto", fontName=font_reg, fontSize=11, leading=14, alignment=1,
    )
    if motto:
        motto_para = Paragraph(_safe(motto.upper()), motto_style)
        _, motto_height = motto_para.wrap(usable_width - 55 * mm, 12 * mm)
        motto_para.drawOn(pdf, left + 42 * mm, header_bottom + 15 * mm)

    contact = " · ".join(part for part in (f"Tél. : {settings.phone}" if settings.phone else "", settings.email or "") if part)
    if contact:
        pdf.setFont(font_bold, 10)
        pdf.drawCentredString(header_center_x + (15 * mm if logo_flow != "" else 0), header_bottom + 7 * mm, contact)

    title_y = header_bottom - 18 * mm
    pdf.setStrokeColor(colors.HexColor("#555555"))
    pdf.roundRect(left, title_y, usable_width, 14 * mm, 5 * mm, stroke=1, fill=0)
    pdf.setFont(font_bold, 16)
    pdf.drawCentredString(header_center_x, title_y + 4.5 * mm, "ATTESTATION DE NON-REDEVANCE")

    year_style = ParagraphStyle(
        "NonDebtorYear", fontName=font_bold, fontSize=13, leading=16, alignment=1,
    )
    year_para = Paragraph(f"Année scolaire : {_safe(school_year_label)}", year_style)
    _, year_height = year_para.wrap(usable_width, 12 * mm)
    year_y = title_y - 11 * mm
    year_para.drawOn(pdf, left, year_y - year_height)

    body_style = ParagraphStyle(
        "NonDebtorBody", fontName=font_reg, fontSize=13, leading=19, alignment=4,
        textColor=colors.black,
    )
    body_text = (
        "Je soussigné(e) <b>" + _safe(signatory_name) + "</b>, " + _safe(signatory_title)
        + " de l'établissement <b>" + _safe(school_name) + "</b>, atteste que l'élève "
        + "<b>" + _safe(student_name) + "</b>, matricule <b>" + _safe(student_code)
        + "</b>, en classe de <b>" + _safe(class_name)
        + "</b>, n'est redevable d'aucun frais de scolarité envers l'établissement au titre de l'année scolaire "
        + "<b>" + _safe(school_year_label) + "</b>."
    )
    body = Paragraph(body_text, body_style)
    body_top = year_y - year_height - 11 * mm
    _, body_height = body.wrap(usable_width, 95 * mm)
    body.drawOn(pdf, left, body_top - body_height)

    closing = Paragraph(
        "En foi de quoi, la présente attestation lui est délivrée pour servir et valoir ce que de droit.",
        body_style,
    )
    _, closing_height = closing.wrap(usable_width, 24 * mm)
    closing_y = body_top - body_height - 8 * mm
    closing.drawOn(pdf, left, closing_y - closing_height)

    locality = (settings.locality or "").strip()
    place = f"Fait à {locality}, le {issue_date.strftime('%d/%m/%Y')}" if locality else f"Fait le {issue_date.strftime('%d/%m/%Y')}"
    pdf.setFont(font_reg, 11)
    pdf.drawCentredString(header_center_x, closing_y - closing_height - 17 * mm, place)

    signature_y = 95 * mm
    pdf.setStrokeColor(colors.HexColor("#555555"))
    pdf.line(header_center_x - 35 * mm, signature_y + 5 * mm, header_center_x + 35 * mm, signature_y + 5 * mm)
    pdf.setFont(font_reg, 11)
    pdf.drawCentredString(header_center_x, signature_y, signatory_title)
    pdf.setFont(font_bold, 11)
    pdf.drawCentredString(header_center_x, signature_y - 17 * mm, signatory_name)

    qr = qrcode.make(student_code)
    qr_buffer = io.BytesIO()
    qr.save(qr_buffer, format="PNG")
    qr_buffer.seek(0)
    qr_size = 23 * mm
    pdf.drawImage(ImageReader(qr_buffer), right - qr_size, 25 * mm, width=qr_size, height=qr_size, mask="auto")

    pdf.save()
    return buffer.getvalue()


def generate_payment_reminders_pdf(
    settings: EstablishmentSettings,
    paths: RuntimePaths,
    school_year_label: str,
    category_name: str,
    reminders: Sequence[dict[str, Any]],
    issue_date,
    due_date,
    signatory_name: str,
) -> bytes:
    """Crée des coupons de relance individuels, trois par feuille A5, découpables."""
    font_reg, font_bold = ensure_pdf_fonts(paths.fonts_dir)
    buffer = io.BytesIO()
    page_width, page_height = A5
    pdf = NumberedCanvas(buffer, pagesize=A5, pageCompression=1)
    pdf.setTitle(f"Relances de paiement - {category_name} - {school_year_label}")
    pdf.setAuthor(settings.school_name or APP_NAME)

    margin = 28
    content_x = margin
    content_width = page_width - 2 * margin
    slot_height = (page_height - 2 * margin) / 3
    issue_label = issue_date.strftime("%d/%m/%Y")
    due_phrase = f"au plus tard le <b>{due_date.strftime('%d/%m/%Y')}</b>" if due_date else "dans les meilleurs délais"
    body_style = ParagraphStyle(
        "PaymentReminderBody", fontName=font_reg, fontSize=9.5, leading=13.5,
        textColor=colors.HexColor("#171717"), alignment=4,
    )
    balance_style = ParagraphStyle(
        "PaymentReminderBalance", fontName=font_bold, fontSize=10.5, leading=13,
        textColor=colors.black,
    )
    header_style = ParagraphStyle(
        "PaymentReminderHeader", fontName=font_bold, fontSize=8, leading=10,
        textColor=colors.black, alignment=1,
    )

    def format_amount(amount) -> str:
        rendered = format(Decimal(str(amount)).quantize(Decimal("0.01")), ",.2f")
        rendered = rendered.replace(",", "\u202f").replace(".", ",")
        return rendered[:-3] if rendered.endswith(",00") else rendered

    def draw_scissors(y: float) -> None:
        pdf.saveState()
        pdf.setStrokeColor(colors.HexColor("#333333"))
        pdf.setLineWidth(0.6)
        pdf.setDash(2, 2)
        pdf.line(content_x, y, page_width - margin, y)
        pdf.setDash()
        center_x = page_width / 2
        pdf.setFillColor(colors.white)
        pdf.circle(center_x, y, 6, stroke=0, fill=1)
        pdf.setLineWidth(0.8)
        pdf.circle(center_x - 2, y + 2, 1.6, stroke=1, fill=0)
        pdf.circle(center_x + 2, y - 2, 1.6, stroke=1, fill=0)
        pdf.line(center_x - 1, y + 1, center_x + 4, y + 5)
        pdf.line(center_x + 1, y - 1, center_x - 4, y - 5)
        pdf.restoreState()

    for index, item in enumerate(reminders):
        within_page = index % 3
        top = page_height - margin - within_page * slot_height
        bottom = top - slot_height
        header_y = top - 29
        pdf.setStrokeColor(colors.HexColor("#222222"))
        pdf.setLineWidth(0.8)
        pdf.rect(content_x, header_y, content_width, 18, stroke=1, fill=0)
        header = Paragraph(
            f"RAPPEL DE PAIEMENT EN DATE DU {issue_label} &nbsp;(MLE: {_safe(item['student_code'])})",
            header_style,
        )
        _, header_height = header.wrap(content_width - 12, 15)
        header.drawOn(pdf, content_x + 6, header_y + (18 - header_height) / 2)

        body = Paragraph(
            "Chers parents, nous vous rappelons de passer à l'établissement régler les frais "
            f"de <b>{_safe(category_name.upper())}</b> pour l'année scolaire "
            f"<b>{_safe(school_year_label)}</b> de votre enfant "
            f"<b>{_safe(item['student_name'])}</b> en classe de "
            f"<b>{_safe(item['class_name'])}</b>, {due_phrase}.",
            body_style,
        )
        body_top = header_y - 11
        body_bottom_limit = bottom + 59
        _, body_height = body.wrap(content_width, body_top - body_bottom_limit)
        if body_height > body_top - body_bottom_limit:
            # Names/categories can be long; tighten leading/font slightly, never shrink the whole page.
            compact_style = ParagraphStyle(
                "PaymentReminderBodyCompact", parent=body_style, fontSize=8.7, leading=11.5
            )
            body = Paragraph(body.text, compact_style)
            _, body_height = body.wrap(content_width, body_top - body_bottom_limit)
        body.drawOn(pdf, content_x, body_top - body_height)

        balance_y = body_top - body_height - 16
        balance = Paragraph(f"Reste à payer : {format_amount(item['remaining'])} FCFA.", balance_style)
        balance.wrap(content_width * 0.7, 14)
        balance.drawOn(pdf, content_x, balance_y)
        pdf.setFont(font_reg, 9)
        pdf.drawRightString(page_width - margin, balance_y + 1, "L'Intendant")
        pdf.setFont(font_bold, 9)
        pdf.drawRightString(page_width - margin, bottom + 34, (signatory_name or "").strip())
        pdf.drawCentredString(page_width / 2, bottom + 18, "MERCI DE VOTRE COLLABORATION !")

        if within_page < 2 and index < len(reminders) - 1:
            draw_scissors(bottom)
        if within_page == 2 or index == len(reminders) - 1:
            pdf.showPage()

    pdf.save()
    return buffer.getvalue()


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
        Paragraph("<b>N°</b>", styles["cell_bold_center"]),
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
    for row in results.active_rows:
        st = row.enrollment.student
        r_cells = [
            Paragraph(str(row.enrollment.roll_number), styles["cell_center"]),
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
                    ac.titulaire_name,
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
                    ac.titulaire_name,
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
            f"<b>{_safe(cycle_signatory['title'])}</b><br/><br/>"
            f"<b>{_safe(cycle_signatory['name'])}</b>",
            styles["cell"],
        )
    else:
        obs_left = Paragraph(
            f"<b>Observations et signature du Titulaire :</b><br/>{t_obs}<br/><br/><br/><br/><br/>"
            f"<b>{_safe(ac.titulaire_name)}</b>",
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
) -> bytes:
    """Construit chaque bulletin séparément, le signe page par page puis assemble le lot."""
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
            onFirstPage=_footer_canvas_callback,
            onLaterPages=_footer_canvas_callback,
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
                onFirstPage=_footer_canvas_callback,
                onLaterPages=_footer_canvas_callback,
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
            f"<b>{_safe(cycle_signatory['title'])}</b><br/><br/>"
            f"<b>{_safe(cycle_signatory['name'])}</b>",
            styles["cell"],
        )
    else:
        obs_left = Paragraph(
            f"<b>Appréciation et signature du Titulaire :</b><br/>{t_obs}<br/><br/><br/><br/><br/>"
            f"<b>{_safe(ac.titulaire_name)}</b>",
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
    )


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

    sig_titulaire = Paragraph(
        f"<b>Le / La Titulaire de la classe</b><br/><br/><br/><br/>{_safe(ac.titulaire_name)}",
        styles["cell_center"],
    )
    stamp_box = Paragraph(
        "<b>Cachet de l'établissement</b><br/><br/><br/><br/>&nbsp;",
        styles["cell_center"],
    )
    sig_director = Paragraph(
        f"{place_line}<br/><b>{_safe(ac.director_title)}</b><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
        styles["cell_center"],
    )
    footer_tbl = Table(
        [[sig_titulaire, stamp_box, sig_director]],
        colWidths=[usable_width * 0.35, usable_width * 0.28, usable_width * 0.37],
    )
    footer_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (1, 0), (1, 0), 0.7, colors.HexColor("#6B7280"), None, (3, 3)),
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

    sig_titulaire = Paragraph(
        f"<b>Le / La Titulaire de la classe</b><br/><br/><br/><br/>{_safe(ac.titulaire_name)}",
        styles["cell_center"],
    )
    stamp_box = Paragraph(
        "<b>Cachet de l'établissement</b><br/><br/><br/><br/>&nbsp;",
        styles["cell_center"],
    )
    sig_director = Paragraph(
        f"{place_line}<br/><b>{_safe(ac.director_title)}</b><br/><br/><br/><b>{_safe(ac.director_name)}</b>",
        styles["cell_center"],
    )
    footer_tbl = Table(
        [[sig_titulaire, stamp_box, sig_director]],
        colWidths=[usable_width * 0.35, usable_width * 0.28, usable_width * 0.37],
    )
    footer_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (1, 0), (1, 0), 0.7, colors.HexColor("#6B7280"), None, (3, 3)),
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

