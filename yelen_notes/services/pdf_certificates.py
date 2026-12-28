"""Génération PDF — Certificats scolaires et avis de paiement."""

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
    _stamp_pdf_page_numbers,
)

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
    edition_line = f"{APP_NAME} — Édition du {datetime.now().strftime('%d/%m/%Y %H:%M')} par {printed_by}"
    footer_font_size = 7.2
    while pdfmetrics.stringWidth(edition_line, font_reg, footer_font_size) > usable_width and footer_font_size > 5.5:
        footer_font_size -= 0.25
    pdf.setFillColor(muted)
    pdf.setFont(font_reg, footer_font_size)
    pdf.drawCentredString(center_x, 4 * mm, edition_line)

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
