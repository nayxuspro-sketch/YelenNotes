from datetime import date
from io import BytesIO
import re
from types import SimpleNamespace

from PIL import Image
import fitz

from yelen_notes.services.student_card_service import (
    PhotoValidationError,
    _draw_crop_marks,
    make_student_cards_pdf,
    photo_path,
    stamp_path,
    store_official_stamp,
    store_student_photo,
)


def _fake_enrollment(index):
    student = SimpleNamespace(
        id=index,
        last_name=f"NOM{index}",
        first_names="Élève Test",
        unique_code=f"YN-{index}",
        birth_date=date(2015, 5, 12),
    )
    academic_class = SimpleNamespace(id=index, name="CE2 A", school_year=SimpleNamespace(label="2026-2027"))
    return SimpleNamespace(student=student, student_id=index, academic_class=academic_class, roll_number=index)


def test_photo_is_validated_normalized_and_durable(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents")
    image_data = BytesIO()
    Image.new("RGB", (120, 80), (200, 30, 50)).save(image_data, format="PNG")
    uploaded = SimpleNamespace(stream=BytesIO(image_data.getvalue()))

    saved = store_student_photo(paths, 42, uploaded)

    assert saved == photo_path(paths, 42)
    assert saved.is_file()
    with Image.open(saved) as result:
        assert result.format == "JPEG"
        assert result.size == (600, 760)


def test_official_stamp_is_stored_with_transparency(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents")
    stamp_data = BytesIO()
    Image.new("RGBA", (200, 120), (20, 30, 40, 100)).save(stamp_data, format="PNG")

    saved = store_official_stamp(paths, 9, SimpleNamespace(stream=BytesIO(stamp_data.getvalue())))

    assert saved == stamp_path(paths, 9)
    with Image.open(saved) as result:
        assert result.format == "PNG"
        assert result.mode == "RGBA"
        assert result.size == (200, 120)


def test_photo_rejects_non_image_payload(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents")
    uploaded = SimpleNamespace(stream=BytesIO(b"not really an image"))
    try:
        store_student_photo(paths, 7, uploaded)
    except PhotoValidationError as exc:
        assert "image JPG ou PNG" in str(exc)
    else:
        raise AssertionError("invalid image was accepted")


def test_crop_marks_draw_eight_corner_guides():
    class PDFSpy:
        def __init__(self):
            self.lines = []

        def setStrokeColor(self, color):
            pass

        def setLineWidth(self, width):
            pass

        def line(self, x1, y1, x2, y2):
            self.lines.append((x1, y1, x2, y2))

    spy = PDFSpy()
    _draw_crop_marks(spy, 20, 30, 100, 60)

    assert len(spy.lines) == 8
    assert all((x1 < 20 or x2 > 120 or y1 < 30 or y2 > 90) for x1, y1, x2, y2 in spy.lines)


def test_pdf_uses_ten_cards_max_per_page_without_fake_cards(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents")
    establishment = SimpleNamespace(name="École de test", locality="Ouagadougou")
    pdf = make_student_cards_pdf([_fake_enrollment(i) for i in range(1, 12)], paths, establishment)

    # 11 cartes entraînent 2 pages ; l'arbre /Pages est exclu par la frontière de mot.
    assert len(re.findall(rb"/Type /Page(?:\s|$)", pdf)) == 2
    document = fitz.open(stream=pdf, filetype="pdf")
    assert "1/2" in document[0].get_text()
    assert "2/2" in document[1].get_text()


def test_signatory_title_and_stamp_are_centered_on_signatory_name(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents")
    enrollment = _fake_enrollment(1)
    stamp_file = stamp_path(paths, enrollment.academic_class.id)
    stamp_file.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (80, 80), (10, 20, 30, 180)).save(stamp_file, format="PNG")
    enrollment.academic_class.director_title = "La Directrice de l’établissement"
    enrollment.academic_class.director_name = "Mme Aïssata OUÉDRAOGO"
    enrollment.academic_class.school_year.default_director_title = None
    enrollment.academic_class.school_year.default_director_name = None
    establishment = SimpleNamespace(name="École de test", locality="Ouagadougou")

    pdf = make_student_cards_pdf([enrollment], paths, establishment)
    page = fitz.open(stream=pdf, filetype="pdf")[0]
    spans = [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
    ]
    title_span = next(span for span in spans if span["text"] == "La Directrice de l’établissement")
    name_span = next(span for span in spans if span["text"] == "Mme Aïssata OUÉDRAOGO")
    title_center = (title_span["bbox"][0] + title_span["bbox"][2]) / 2
    name_center = (name_span["bbox"][0] + name_span["bbox"][2]) / 2
    stamp_info = next(
        info
        for info in page.get_image_info()
        if abs((info["bbox"][2] - info["bbox"][0]) - 19) < 0.1
        and abs((info["bbox"][3] - info["bbox"][1]) - 19) < 0.1
    )
    stamp_center = (stamp_info["bbox"][0] + stamp_info["bbox"][2]) / 2

    assert abs(title_center - name_center) <= 0.75
    assert abs(stamp_center - name_center) <= 0.75


def test_pdf_includes_configured_establishment_logo(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents", logos_dir=tmp_path / "logos")
    paths.logos_dir.mkdir()
    Image.new("RGB", (240, 120), (10, 80, 130)).save(paths.logos_dir / "school.png", format="PNG")
    establishment = SimpleNamespace(id=1, name="École test", phone="70 00 00 00")
    settings = SimpleNamespace(logo_filename="school.png")

    pdf = make_student_cards_pdf([_fake_enrollment(1)], paths, establishment, settings)

    assert pdf.startswith(b"%PDF-")
    assert len(re.findall(rb"/Type /Page(?:\s|$)", pdf)) == 1


def _authenticate(client, username, password):
    page = client.get("/connexion")
    match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    data = {"username": username, "password": password}
    if match:
        data["csrf_token"] = match.group(1).decode()
    assert client.post("/connexion", data=data).status_code == 302


def test_monoposte_license_denies_cards_module_with_professional_message(app, client):
    from yelen_notes.extensions import db
    from yelen_notes.models import User

    with app.app_context():
        admin = User.query.filter_by(username="admin").first()
        if admin is None:
            admin = User(username="admin", full_name="Administrateur", role="ADMIN", is_active=True)
            db.session.add(admin)
        admin.is_active = True
        admin.set_password("test-password")
        db.session.commit()
    _authenticate(client, "admin", "test-password")

    response = client.get("/cartes-identite/")

    assert response.status_code == 403
    assert "licence réseau" in response.get_data(as_text=True).lower()


def test_network_cards_photo_and_pdf_flow(client, app, configured_school, network_license):
    from yelen_notes.extensions import db
    from yelen_notes.models import AcademicClass, ClassEnrollment, EstablishmentSettings, Student, User

    with app.app_context():
        admin = db.session.get(User, configured_school["admin_id"])
        admin.set_password("test-password")
        admin.is_active = True
        cls = db.session.get(AcademicClass, configured_school["cm2_id"])
        settings = EstablishmentSettings.get_singleton()
        settings.logo_filename = "card-test-logo.png"
        Image.new("RGB", (180, 90), (10, 90, 140)).save(
            app.config["RUNTIME_PATHS"].logos_dir / settings.logo_filename, format="PNG"
        )
        student = Student(
            establishment_id=cls.establishment_id or 1,
            unique_code="CARD-TEST-1",
            last_name="KABORE",
            first_names="Awa",
            sex="F",
            birth_date=date(2015, 4, 3),
            emergency_contact_name="Awa KABORE",
            emergency_contact_phone="+226 70 11 22 33",
        )
        db.session.add(student)
        db.session.flush()
        enrollment = ClassEnrollment(student_id=student.id, class_id=cls.id, roll_number=1, is_active=True)
        db.session.add(enrollment)
        db.session.commit()
        year_id, class_id, student_id, enrollment_id = cls.school_year_id, cls.id, student.id, enrollment.id

    _authenticate(client, "admin", "test-password")
    listing = client.get(f"/cartes-identite/?year_id={year_id}&class_id={class_id}")
    assert listing.status_code == 200
    listing_html = listing.get_data(as_text=True)
    assert "KABORE Awa" in listing_html
    assert "Signature scannée du directeur" not in listing_html
    assert "Cachet officiel" in listing_html
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)"', listing_html).group(1)

    photo = BytesIO()
    Image.new("RGB", (90, 130), (40, 90, 130)).save(photo, format="JPEG")
    upload_response = client.post(
        f"/cartes-identite/photo/{student_id}",
        data={"csrf_token": csrf, "photo": (BytesIO(photo.getvalue()), "portrait.jpg")},
        content_type="multipart/form-data",
    )
    assert upload_response.status_code == 302
    with app.app_context():
        assert photo_path(app.config["RUNTIME_PATHS"], student_id).is_file()

    stamp_data = BytesIO()
    Image.new("RGBA", (180, 180), (120, 10, 10, 180)).save(stamp_data, format="PNG")
    stamp_response = client.post(
        f"/cartes-identite/cachet/{class_id}",
        data={"csrf_token": csrf, "stamp": (BytesIO(stamp_data.getvalue()), "cachet.png")},
        content_type="multipart/form-data",
    )
    assert stamp_response.status_code == 302
    with app.app_context():
        assert stamp_path(app.config["RUNTIME_PATHS"], class_id).is_file()

    pdf_response = client.post(
        "/cartes-identite/generer",
        data={"csrf_token": csrf, "year_id": str(year_id), "class_id": str(class_id), "enrollment_ids": str(enrollment_id)},
    )
    assert pdf_response.status_code == 200
    assert pdf_response.mimetype == "application/pdf"
    assert len(re.findall(rb"/Type /Page(?:\s|$)", pdf_response.data)) == 1


def test_pdf_places_burkina_flag_without_covering_school_header_text(tmp_path):
    paths = SimpleNamespace(documents_dir=tmp_path / "documents", logos_dir=tmp_path / "logos")
    paths.logos_dir.mkdir()
    Image.new("RGB", (240, 120), (10, 80, 130)).save(paths.logos_dir / "school.png", format="PNG")
    establishment = SimpleNamespace(name="École Publique de Tanghin", phone="70 12 34 56")
    settings = SimpleNamespace(logo_filename="school.png")

    document = fitz.open(stream=make_student_cards_pdf([_fake_enrollment(1)], paths, establishment, settings), filetype="pdf")
    page = document[0]
    spans = [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
    ]
    school_span = next(span for span in spans if span["text"] == "ÉCOLE PUBLIQUE DE TANGHIN")
    phone_span = next(span for span in spans if span["text"] == "Tél. : 70 12 34 56")
    card_width = (page.rect.width - 2 * 22 - 8) / 2
    flag_x = 22 + card_width - 26
    flag_rect = fitz.Rect(flag_x - 1, 30, flag_x + 20, 44)
    assert not fitz.Rect(school_span["bbox"]).intersects(flag_rect)
    assert not fitz.Rect(phone_span["bbox"]).intersects(flag_rect)

    fills = [drawing["fill"] for drawing in page.get_drawings() if drawing.get("fill")]
    expected_flag_colors = ((239 / 255, 43 / 255, 45 / 255), (0, 158 / 255, 73 / 255), (252 / 255, 209 / 255, 22 / 255))
    for expected in expected_flag_colors:
        assert any(all(abs(actual[index] - expected[index]) < 0.01 for index in range(3)) for actual in fills)
