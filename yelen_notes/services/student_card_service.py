"""Stockage durable et génération hors ligne des photos/cartes d'élèves."""
from __future__ import annotations

from io import BytesIO
import math
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from yelen_notes.services.numbered_pdf_canvas import NumberedCanvas

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_STAMP_BYTES = 4 * 1024 * 1024
PHOTO_SIZE = (600, 760)


class PhotoValidationError(ValueError):
    pass


def photo_path(paths, student_id: int) -> Path:
    return Path(paths.documents_dir) / "student_photos" / f"{int(student_id)}.jpg"


def stamp_path(paths, class_id: int) -> Path:
    return Path(paths.documents_dir) / "student_card_stamps" / f"{int(class_id)}.png"


def store_official_stamp(paths, class_id: int, uploaded) -> Path:
    raw = uploaded.stream.read(MAX_STAMP_BYTES + 1)
    if not raw or len(raw) > MAX_STAMP_BYTES:
        raise PhotoValidationError("Le cachet scanné doit peser au maximum 4 Mo.")
    try:
        image = Image.open(BytesIO(raw))
        if image.format not in ("JPEG", "PNG"):
            raise PhotoValidationError("Formats acceptés pour le cachet : JPG, JPEG et PNG.")
        if image.width < 1 or image.height < 1 or image.width * image.height > 20_000_000:
            raise PhotoValidationError("Les dimensions du cachet sont invalides ou trop importantes.")
        image.verify()
        image = Image.open(BytesIO(raw))
        image = ImageOps.exif_transpose(image).convert("RGBA")
        image.thumbnail((500, 500), Image.Resampling.LANCZOS)
    except PhotoValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise PhotoValidationError("Le fichier du cachet n'est pas une image JPG ou PNG valide.") from exc
    target = stamp_path(paths, class_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    image.save(tmp, format="PNG", optimize=True)
    tmp.replace(target)
    return target


def store_student_photo(paths, student_id: int, uploaded) -> Path:
    raw = uploaded.stream.read(MAX_PHOTO_BYTES + 1)
    if not raw or len(raw) > MAX_PHOTO_BYTES:
        raise PhotoValidationError("La photo doit peser au maximum 8 Mo.")
    try:
        image = Image.open(BytesIO(raw))
        if image.format not in ("JPEG", "PNG"):
            raise PhotoValidationError("Formats acceptés : JPG, JPEG et PNG uniquement.")
        if image.width < 1 or image.height < 1 or image.width * image.height > 30_000_000:
            raise PhotoValidationError("Les dimensions de l’image sont invalides ou trop importantes.")
        image.verify()
        image = Image.open(BytesIO(raw))
        image = ImageOps.exif_transpose(image).convert("RGB")
        # Remplissage centré au format portrait, sans étirer l'image.
        image = ImageOps.fit(image, PHOTO_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.42))
    except PhotoValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise PhotoValidationError("Le fichier n'est pas une image JPG ou PNG valide.") from exc
    target = photo_path(paths, student_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    image.save(tmp, format="JPEG", quality=88, optimize=True)
    tmp.replace(target)
    return target


def _draw_burkina_flag(pdf, x: float, y: float, width: float = 19, height: float = 12) -> None:
    """Dessine le drapeau burkinabè en vectoriel, dans un cartouche net et autonome."""
    pdf.saveState()
    pdf.setFillColor(white)
    pdf.roundRect(x - 1, y - 1, width + 2, height + 2, 2, fill=1, stroke=0)
    pdf.setFillColor(HexColor("#EF2B2D"))
    pdf.rect(x, y + height / 2, width, height / 2, fill=1, stroke=0)
    pdf.setFillColor(HexColor("#009E49"))
    pdf.rect(x, y, width, height / 2, fill=1, stroke=0)

    center_x, center_y = x + width / 2, y + height / 2
    outer_radius, inner_radius = height * 0.34, height * 0.15
    star = pdf.beginPath()
    for point in range(10):
        radius = outer_radius if point % 2 == 0 else inner_radius
        angle = math.pi / 2 + point * math.pi / 5
        px = center_x + math.cos(angle) * radius
        py = center_y + math.sin(angle) * radius
        if point == 0:
            star.moveTo(px, py)
        else:
            star.lineTo(px, py)
    star.close()
    pdf.setFillColor(HexColor("#FCD116"))
    pdf.drawPath(star, stroke=0, fill=1)
    pdf.restoreState()


def _draw_crop_marks(pdf, x: float, y: float, width: float, height: float, length: float = 5) -> None:
    """Trace de petites équerres à l'extérieur des quatre coins de découpe."""
    right, top = x + width, y + height
    pdf.setStrokeColor(HexColor("#71818c"))
    pdf.setLineWidth(0.45)
    marks = (
        (x - length, top + 1, x - 1, top + 1),
        (x - 1, top + 1, x - 1, top + length + 1),
        (right + 1, top + 1, right + length, top + 1),
        (right + 1, top + 1, right + 1, top + length + 1),
        (x - length, y - 1, x - 1, y - 1),
        (x - 1, y - length - 1, x - 1, y - 1),
        (right + 1, y - 1, right + length, y - 1),
        (right + 1, y - length - 1, right + 1, y - 1),
    )
    for x1, y1, x2, y2 in marks:
        pdf.line(x1, y1, x2, y2)


def make_student_cards_pdf(enrollments, paths, establishment, establishment_settings=None) -> bytes:
    """Génère des cartes homogènes en grille 2x5, sans case fictive."""
    output = BytesIO()
    page_w, page_h = A4
    margin_x, margin_y, gap_x, gap_y = 22, 20, 8, 7
    card_w = (page_w - 2 * margin_x - gap_x) / 2
    card_h = (page_h - 2 * margin_y - 4 * gap_y) / 5
    pdf = NumberedCanvas(output, pagesize=A4, pageCompression=1)
    pdf.setTitle("Cartes d'identité scolaires")
    for index, enrollment in enumerate(enrollments):
        slot = index % 10
        if index and slot == 0:
            pdf.showPage()
        col, row = slot % 2, slot // 2
        x = margin_x + col * (card_w + gap_x)
        y = page_h - margin_y - card_h - row * (card_h + gap_y)
        pdf.setFillColor(white)
        pdf.roundRect(x, y, card_w, card_h, 6, fill=1, stroke=0)
        pdf.setStrokeColor(HexColor("#1c5274"))
        pdf.setLineWidth(1.1)
        pdf.roundRect(x, y, card_w, card_h, 6, fill=0, stroke=1)
        pdf.setFillColor(HexColor("#123d58"))
        pdf.roundRect(x + 1, y + card_h - 31, card_w - 2, 30, 5, fill=1, stroke=0)
        pdf.rect(x + 1, y + card_h - 31, card_w - 2, 5, fill=1, stroke=0)
        pdf.setFillColor(white)
        logo_file = None
        if establishment_settings and establishment_settings.logo_filename:
            candidate = Path(paths.logos_dir) / establishment_settings.logo_filename
            if candidate.is_file():
                logo_file = candidate
        text_left = x + 31 if logo_file else x + 5
        flag_x, flag_y = x + card_w - 26, y + card_h - 23
        _draw_burkina_flag(pdf, flag_x, flag_y)
        text_right = flag_x - 5
        header_width = text_right - text_left
        header_center = (text_left + text_right) / 2
        if logo_file:
            pdf.drawImage(ImageReader(str(logo_file)), x + 7, y + card_h - 26, 20, 20,
                          preserveAspectRatio=True, anchor="c", mask="auto")
        school = (getattr(establishment, "name", None) or "ÉTABLISSEMENT SCOLAIRE").upper()[:45]
        school_font_size = 9
        while school_font_size > 6 and stringWidth(school, "Helvetica-Bold", school_font_size) > header_width:
            school_font_size -= 0.5
        pdf.setFont("Helvetica-Bold", school_font_size)
        pdf.drawCentredString(header_center, y + card_h - 19, school)
        school_phone = getattr(establishment, "phone", None)
        if school_phone:
            phone_text = f"Tél. : {school_phone[:45]}"
            phone_font_size = 7
            while phone_font_size > 5.5 and stringWidth(phone_text, "Helvetica-Bold", phone_font_size) > header_width:
                phone_font_size -= 0.5
            pdf.setFont("Helvetica-Bold", phone_font_size)
            pdf.drawCentredString(header_center, y + card_h - 27, phone_text)

        # Portrait en haut de la carte, sous l'identité de l'établissement.
        px, py, pw, ph = x + 10, y + card_h - 111, 52, 64
        photo = photo_path(paths, enrollment.student_id)
        if photo.is_file():
            pdf.drawImage(ImageReader(str(photo)), px, py, pw, ph,
                          preserveAspectRatio=True, anchor="c", mask="auto")
        else:
            pdf.setFillColor(HexColor("#e9eff3"))
            pdf.roundRect(px, py, pw, ph, 3, fill=1, stroke=0)
            pdf.setFillColor(HexColor("#526878"))
            pdf.setFont("Helvetica", 6)
            pdf.drawCentredString(px + pw / 2, py + ph / 2, "PHOTO")
        contact_name = (getattr(enrollment.student, "emergency_contact_name", None) or "")
        contact_phone = (getattr(enrollment.student, "emergency_contact_phone", None) or "")
        # Footer distinct under the portrait, separated from the identity fields above.
        contact_w = card_w - 122
        pdf.setFillColor(HexColor("#f1f5f7"))
        pdf.roundRect(x + 6, y + 7, contact_w, 31, 3, fill=1, stroke=0)
        pdf.setFillColor(HexColor("#17394d"))
        pdf.setFont("Helvetica-Bold", 6.7)
        pdf.drawString(x + 11, y + 26, f"À prévenir : {contact_name[:27] or '—'}")
        pdf.setFont("Helvetica-Bold", 7.5)
        pdf.drawString(x + 11, y + 14, f"Tél. : {contact_phone[:27] or '—'}")

        tx = px + pw + 9
        school_year = enrollment.academic_class.school_year.label or ""
        pdf.setFillColor(HexColor("#123d58"))
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(tx, y + card_h - 47, f"Année scolaire {school_year}"[:36])
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(tx, y + card_h - 64, (enrollment.student.last_name or "")[:31].upper())
        pdf.setFont("Helvetica", 8.5)
        pdf.drawString(tx, y + card_h - 77, (enrollment.student.first_names or "")[:34])
        pdf.setFont("Helvetica-Bold", 7.5)
        pdf.drawString(tx, y + card_h - 90, f"Mle : {(enrollment.student.unique_code or '')[:27]}")
        pdf.setFont("Helvetica", 7)
        pdf.drawString(tx, y + card_h - 103, f"Classe : {enrollment.academic_class.name[:25]}")
        born = enrollment.student.birth_date.strftime("%d/%m/%Y") if enrollment.student.birth_date else ""
        pdf.drawString(tx, y + card_h - 115, f"Né(e) le : {born}")

        # Directeur de l’établissement, cachet, puis nom du directeur en bas à droite.
        class_id = getattr(enrollment.academic_class, "id", None)
        stamp_image = stamp_path(paths, class_id) if class_id is not None else None
        signer_x = x + card_w - 107
        school_year_record = enrollment.academic_class.school_year
        signer_title = (
            getattr(school_year_record, "default_director_title", None)
            or getattr(enrollment.academic_class, "director_title", None)
            or "Le Directeur"
        )
        signer_name = (
            getattr(school_year_record, "default_director_name", None)
            or getattr(enrollment.academic_class, "director_name", None)
            or ""
        )
        # Le titre et le nom partagent le même axe horizontal de centrage.
        visible_name = signer_name.strip()[:32]
        name_size = 8.5
        name_right = x + card_w - 8
        max_name_width = name_right - signer_x
        while visible_name and name_size > 6.5 and stringWidth(visible_name, "Helvetica-Bold", name_size) > max_name_width:
            name_size -= 0.5
        name_center = (
            name_right - stringWidth(visible_name, "Helvetica-Bold", name_size) / 2
            if visible_name
            else (signer_x + name_right) / 2
        )
        title_text = signer_title.strip()[:35]
        title_size = 5.5
        while title_text and title_size > 4.5 and stringWidth(title_text, "Helvetica", title_size) > max_name_width:
            title_size -= 0.25

        pdf.setFillColor(HexColor("#17394d"))
        pdf.setFont("Helvetica", title_size)
        pdf.drawCentredString(name_center, y + 44, title_text)
        if stamp_image and stamp_image.is_file():
            pdf.drawImage(ImageReader(str(stamp_image)), name_center - 9.5, y + 22, 19, 19,
                          preserveAspectRatio=True, anchor="c", mask="auto")
        pdf.setFont("Helvetica-Bold", name_size)
        pdf.drawRightString(name_right, y + 9, visible_name)

        # Équerres de coupe sur les quatre coins extérieurs de chaque carte.
        _draw_crop_marks(pdf, x, y, card_w, card_h)
    pdf.save()
    return output.getvalue()
