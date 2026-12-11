"""Génération et lecture hors ligne de grilles QCM par repérage optique des cases."""

from __future__ import annotations

from io import BytesIO
import math
from typing import Any

from PIL import Image, ImageOps
import qrcode
from qrcode.constants import ERROR_CORRECT_M
from qrcode.util import MODE_8BIT_BYTE, QRData
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
import zxingcpp

ANSWER_CHOICES = ("A", "B", "C", "D")
MIN_QUESTIONS = 5
MAX_QUESTIONS = 30
MAX_PHOTO_BYTES = 12 * 1024 * 1024
MAX_PHOTO_PIXELS = 20_000_000
PAGE_WIDTH, PAGE_HEIGHT = A4
PAGE_WIDTH_MM = PAGE_WIDTH / mm
PAGE_HEIGHT_MM = PAGE_HEIGHT / mm
QR_MODULE_MM = 1.10
QR_LOCATIONS_MM = ((14.0, 72.0), (158.0, 72.0), (14.0, 199.0), (158.0, 199.0))
QR_PREFIX = "YELEN-OMR1:"
QUESTION_TOP_MM = 75.0
QUESTION_STEP_MM = 7.0
BUBBLE_X_MM = (80.0, 100.0, 120.0, 140.0)
BUBBLE_RADIUS_MM = 2.0


def _qr_matrix(token: str, marker_index: int = 0) -> list[list[bool]]:
    qr = qrcode.QRCode(version=4, error_correction=ERROR_CORRECT_M, box_size=1, border=0)
    qr.add_data(QRData(f"{QR_PREFIX}{token}:{marker_index}", mode=MODE_8BIT_BYTE), optimize=0)
    qr.make(fit=False)
    return qr.get_matrix()


QR_MODULE_COUNT = len(_qr_matrix("0" * 32))
QR_SIZE_MM = QR_MODULE_COUNT * QR_MODULE_MM


class PaperAssessmentError(ValueError):
    """Image, QR ou grille papier invalide ou insuffisamment lisible."""


def render_answer_sheet_pdf(assessment: Any, sheets: list[Any]) -> bytes:
    """Produit une page A4 par élève; le QR opaque sert au recalage géométrique."""
    if not sheets:
        raise PaperAssessmentError("Aucun élève actif ne possède de feuille à imprimer.")
    if not MIN_QUESTIONS <= assessment.question_count <= MAX_QUESTIONS:
        raise PaperAssessmentError("Nombre de questions invalide pour une feuille imprimable.")

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    pdf.setTitle(f"Grille de réponses - {assessment.title}")
    pdf.setAuthor("YelenNotes")
    key = assessment.subject
    for sheet in sheets:
        student = sheet.enrollment.student
        pdf.setFillColorRGB(0.08, 0.20, 0.29)
        pdf.setStrokeColorRGB(0.08, 0.20, 0.29)
        pdf.setLineWidth(1.1)
        pdf.roundRect(11 * mm, PAGE_HEIGHT - 48 * mm, 188 * mm, 37 * mm, 2 * mm, fill=0, stroke=1)
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(15 * mm, PAGE_HEIGHT - 16 * mm, "YELEN NOTES  |  GRILLE DE RÉPONSES")
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(15 * mm, PAGE_HEIGHT - 24 * mm, assessment.title[:75])
        pdf.setFont("Helvetica", 9)
        pdf.drawString(15 * mm, PAGE_HEIGHT - 31 * mm, f"Classe : {assessment.academic_class.name}     Matière : {key.name}")
        pdf.drawString(15 * mm, PAGE_HEIGHT - 37 * mm, f"Période : {assessment.period.name}     Année : {assessment.period.school_year.label}")
        student_name = student.full_name[:54]
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(15 * mm, PAGE_HEIGHT - 44 * mm, f"Élève : {student_name}")
        pdf.setFont("Helvetica", 8)
        pdf.drawRightString(158 * mm, PAGE_HEIGHT - 44 * mm, f"N° {sheet.enrollment.roll_number}")

        for marker_index, (qr_left, qr_top) in enumerate(QR_LOCATIONS_MM):
            matrix = _qr_matrix(sheet.token, marker_index)
            if len(matrix) != QR_MODULE_COUNT:
                raise PaperAssessmentError("Taille de QR inattendue; la grille ne peut pas être imprimée.")
            _draw_qr(pdf, matrix, qr_left, qr_top)
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(15 * mm, PAGE_HEIGHT - 57 * mm, "Noircissez une seule case par question. Utilisez un crayon foncé; évitez les coches.")
        pdf.setFont("Helvetica", 8)
        pdf.setFillColorRGB(0.25, 0.32, 0.37)
        pdf.drawString(45 * mm, PAGE_HEIGHT - 66 * mm, "QUESTION")
        for choice, x in zip(ANSWER_CHOICES, BUBBLE_X_MM):
            pdf.drawCentredString(x * mm, PAGE_HEIGHT - 66 * mm, choice)

        for index in range(assessment.question_count):
            top = QUESTION_TOP_MM + index * QUESTION_STEP_MM
            y = PAGE_HEIGHT - top * mm
            pdf.setStrokeColorRGB(0.82, 0.86, 0.88)
            pdf.setLineWidth(0.35)
            pdf.line(56 * mm, y - 3.2 * mm, 153 * mm, y - 3.2 * mm)
            pdf.setFillColorRGB(0.08, 0.20, 0.29)
            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawRightString(58 * mm, y - 1.0 * mm, f"{index + 1:02d}.")
            for x in BUBBLE_X_MM:
                pdf.setStrokeColorRGB(0.12, 0.20, 0.24)
                pdf.setLineWidth(0.8)
                pdf.circle(x * mm, y, BUBBLE_RADIUS_MM * mm, fill=0, stroke=1)
        pdf.setFont("Helvetica", 7)
        pdf.setFillColorRGB(0.35, 0.41, 0.45)
        pdf.drawString(15 * mm, 12 * mm, "Après correction, photographiez toute la feuille à plat et dans un bon éclairage.")
        pdf.drawRightString(195 * mm, 12 * mm, f"{assessment.academic_class.name} - {student.unique_code or sheet.enrollment.roll_number}")
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def _draw_qr(pdf: canvas.Canvas, matrix: list[list[bool]], left_mm: float, top_mm: float) -> None:
    module = QR_MODULE_MM * mm
    quiet = 4 * module
    x0 = left_mm * mm
    top = top_mm * mm
    total = len(matrix) * module
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(x0 - quiet, PAGE_HEIGHT - top - total - quiet, total + 2 * quiet, total + 2 * quiet, fill=1, stroke=0)
    pdf.setFillColorRGB(0, 0, 0)
    for row_index, row in enumerate(matrix):
        y = PAGE_HEIGHT - top - (row_index + 1) * module
        for col_index, is_dark in enumerate(row):
            if is_dark:
                pdf.rect(x0 + col_index * module, y, module, module, fill=1, stroke=0)


def _solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Résout un petit système dense (8x8) par élimination de Gauss avec pivot partiel."""
    size = len(vector)
    rows = [matrix[row][:] + [vector[row]] for row in range(size)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(rows[row][column]))
        if abs(rows[pivot][column]) < 1e-10:
            raise PaperAssessmentError("Le QR est trop déformé pour recaler la feuille.")
        rows[column], rows[pivot] = rows[pivot], rows[column]
        factor = rows[column][column]
        rows[column] = [value / factor for value in rows[column]]
        for row in range(size):
            if row == column:
                continue
            factor = rows[row][column]
            if factor:
                rows[row] = [left - factor * right for left, right in zip(rows[row], rows[column])]
    return [rows[row][-1] for row in range(size)]


def _homography(source_sheet_points: list[tuple[float, float]], image_points: list[tuple[float, float]]) -> tuple[float, ...]:
    """Ajuste une homographie aux quatre coins des QR répartis sur la feuille."""
    if len(source_sheet_points) != len(image_points) or len(source_sheet_points) < 8:
        raise PaperAssessmentError("Les repères de la feuille sont insuffisants pour le recalage.")
    normal = [[0.0] * 8 for _ in range(8)]
    projected = [0.0] * 8
    for (x, y), (u, v) in zip(source_sheet_points, image_points):
        for row, target in (
            ([x, y, 1, 0, 0, 0, -u * x, -u * y], u),
            ([0, 0, 0, x, y, 1, -v * x, -v * y], v),
        ):
            for left in range(8):
                projected[left] += row[left] * target
                for right in range(8):
                    normal[left][right] += row[left] * row[right]
    return tuple(_solve_linear_system(normal, projected))


def _project(transform: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f, g, h = transform
    denominator = g * x + h * y + 1
    if abs(denominator) < 1e-10:
        raise PaperAssessmentError("La perspective de la photo ne permet pas de lire la grille.")
    return (a * x + b * y + c) / denominator, (d * x + e * y + f) / denominator


def _point_xy(point: Any) -> tuple[float, float]:
    return float(point.x), float(point.y)


def _dark_fraction(image: Image.Image, transform: tuple[float, ...], center_x: float, center_y: float) -> float:
    """Echantillonne le centre d'une bulle, loin de son contour imprimé."""
    radius = 0.82
    values = []
    for yi in range(-4, 5):
        dy = yi * radius / 4
        for xi in range(-4, 5):
            dx = xi * radius / 4
            if dx * dx + dy * dy > radius * radius:
                continue
            px, py = _project(
                transform,
                (center_x + dx) / PAGE_WIDTH_MM,
                (center_y + dy) / PAGE_HEIGHT_MM,
            )
            ix, iy = int(round(px * image.width)), int(round(py * image.height))
            if ix < 0 or iy < 0 or ix >= image.width or iy >= image.height:
                raise PaperAssessmentError("La photo ne montre pas toute la zone des réponses.")
            values.append(image.getpixel((ix, iy)))
    return sum(value < 165 for value in values) / max(1, len(values))


def detect_marked_answers(image_bytes: bytes, question_count: int) -> dict[str, Any]:
    """Lit un QR de recalage puis préremplit les cases; réponses ambiguës restent vides."""
    if not image_bytes or len(image_bytes) > MAX_PHOTO_BYTES:
        raise PaperAssessmentError("La photo est vide ou dépasse la limite de 12 Mio.")
    if not MIN_QUESTIONS <= question_count <= MAX_QUESTIONS:
        raise PaperAssessmentError("Nombre de questions invalide.")
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            if opened.format not in {"JPEG", "PNG"}:
                raise PaperAssessmentError("Formats acceptés : photo JPEG ou PNG.")
            if opened.width * opened.height > MAX_PHOTO_PIXELS:
                raise PaperAssessmentError("La photo dépasse 20 mégapixels; réduisez sa résolution puis réessayez.")
            image = ImageOps.exif_transpose(opened).convert("L")
    except PaperAssessmentError:
        raise
    except Exception as exc:
        raise PaperAssessmentError("La photo est illisible ou endommagée.") from exc

    try:
        barcodes = zxingcpp.read_barcodes(
            image,
            formats=zxingcpp.BarcodeFormat.QRCode,
            try_rotate=True,
            try_downscale=False,
        )
    except Exception as exc:
        raise PaperAssessmentError("Impossible de lire le QR de la feuille.") from exc
    candidates = [barcode for barcode in barcodes if barcode.valid and barcode.text.startswith(QR_PREFIX)]
    markers: dict[int, tuple[str, Any]] = {}
    for barcode in candidates:
        payload = barcode.text.removeprefix(QR_PREFIX)
        try:
            token, marker_text = payload.rsplit(":", 1)
            marker_index = int(marker_text)
        except (ValueError, TypeError):
            continue
        if (
            len(token) == 32
            and all(char in "0123456789abcdef" for char in token)
            and marker_index in range(len(QR_LOCATIONS_MM))
        ):
            if marker_index in markers:
                raise PaperAssessmentError("Photographiez une seule feuille à la fois.")
            markers[marker_index] = (token, barcode)
    if len(markers) < 3:
        raise PaperAssessmentError("Au moins trois des quatre repères QR de la feuille doivent être visibles.")
    tokens = {item[0] for item in markers.values()}
    if len(tokens) != 1:
        raise PaperAssessmentError("La photo contient des repères provenant de plusieurs feuilles.")
    token = next(iter(tokens))

    canonical_points: list[tuple[float, float]] = []
    image_points: list[tuple[float, float]] = []
    marker_centers = []
    side_sizes = []
    for marker_index, (_marker_token, barcode) in markers.items():
        position = barcode.position
        observed = [
            _point_xy(position.top_left),
            _point_xy(position.top_right),
            _point_xy(position.bottom_right),
            _point_xy(position.bottom_left),
        ]
        side_pixels = (math.dist(observed[0], observed[1]) + math.dist(observed[3], observed[2])) / 2
        side_sizes.append(side_pixels)
        marker_centers.append(((observed[0][0] + observed[2][0]) / 2, (observed[0][1] + observed[2][1]) / 2))
        left, top = QR_LOCATIONS_MM[marker_index]
        canonical_mm = [
            (left, top),
            (left + QR_SIZE_MM, top),
            (left + QR_SIZE_MM, top + QR_SIZE_MM),
            (left, top + QR_SIZE_MM),
        ]
        canonical_points.extend((x / PAGE_WIDTH_MM, y / PAGE_HEIGHT_MM) for x, y in canonical_mm)
        image_points.extend((x / image.width, y / image.height) for x, y in observed)
    if min(side_sizes) / QR_SIZE_MM < 3.0:
        raise PaperAssessmentError("La photo est trop éloignée ou de résolution trop faible; rapprochez-vous de la feuille.")
    if max(point[0] for point in marker_centers) - min(point[0] for point in marker_centers) < image.width * 0.3:
        raise PaperAssessmentError("Les repères QR doivent être visibles des deux côtés de la feuille.")
    if max(point[1] for point in marker_centers) - min(point[1] for point in marker_centers) < image.height * 0.35:
        raise PaperAssessmentError("Les repères QR doivent être visibles en haut et en bas de la feuille.")
    transform = _homography(canonical_points, image_points)

    answers: list[str | None] = []
    confidence: list[list[float]] = []
    for question_index in range(question_count):
        y = QUESTION_TOP_MM + question_index * QUESTION_STEP_MM
        ratios = [_dark_fraction(image, transform, x, y) for x in BUBBLE_X_MM]
        marked = [index for index, ratio in enumerate(ratios) if ratio >= 0.25]
        answers.append(ANSWER_CHOICES[marked[0]] if len(marked) == 1 else None)
        confidence.append([round(value, 3) for value in ratios])
    return {"token": token, "answers": answers, "confidence": confidence}


def score_answers(answer_key: list[str], answers: list[str | None], maximum_score: Any) -> tuple[int, float]:
    """Calcule une note proportionnelle à l'échelle de la matière; les blancs valent zéro."""
    if len(answer_key) != len(answers) or not answer_key:
        raise PaperAssessmentError("Le corrigé et les réponses ne correspondent pas.")
    if any(answer not in ANSWER_CHOICES for answer in answer_key):
        raise PaperAssessmentError("Le corrigé contient une réponse invalide.")
    correct = sum(answer == expected for answer, expected in zip(answers, answer_key))
    return correct, float(maximum_score) * correct / len(answer_key)
