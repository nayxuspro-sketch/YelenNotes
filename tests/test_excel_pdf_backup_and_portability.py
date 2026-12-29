"""Tests Excel (doublons), PDF A4, sauvegardes/restaurations, hors-ligne sans CDN et portabilité."""

from __future__ import annotations

from datetime import date
import io
from pathlib import Path
import tempfile
import zipfile

import fitz
import pytest
from openpyxl import Workbook, load_workbook

from yelen_notes import create_app
from yelen_notes.extensions import db
from yelen_notes.models import (
    STATUS_CLOTUREE,
    STATUS_OUVERTE,
    AcademicClass,
    EstablishmentSettings,
    EvaluationPeriod,
    SchoolYear,
    Student,
    Subject,
    User,
)
from yelen_notes.paths import build_runtime_paths, is_network_unc_path
from yelen_notes.services.bulletin_signature_service import (
    export_bulletin_public_key,
    verify_bulletin_pdf,
)
from yelen_notes.services.backup_service import (
    BackupError,
    create_safe_backup,
    restore_from_backup_archive,
    run_sqlite_integrity_check,
    test_restore_archive_isolated as run_isolated_restore_test,
    verify_backup_archive,
)
from yelen_notes.services.calculation_service import (
    compute_annual_class_results,
    compute_period_class_results,
    format_decimal_fr,
)
from yelen_notes.services.demo_service import populate_demo_database
from yelen_notes.services.excel_service import (
    export_annual_ranking_to_excel,
    export_period_releve_to_excel,
    export_students_to_excel,
    generate_student_import_template,
    import_students_from_excel,
)
from yelen_notes.services.grade_service import upsert_single_grade
from yelen_notes.services.pdf_service import (
    generate_annual_bulletins_pdf,
    generate_merit_ranking_pdf,
    generate_period_releve_pdf,
    generate_periodic_bulletins_pdf,
)
from yelen_notes.services.student_service import promote_or_repeat_students


def test_excel_import_duplicate_detection_and_export(app, configured_school):
    """§7.1 CdC : Import Excel avec contrôle des doublons (internes et base) + export."""
    tpl = generate_student_import_template()
    assert len(tpl) > 2000

    wb = Workbook()
    ws = wb.active
    ws.append(["Numéro", "Nom", "Prénoms", "Sexe", "Date de naissance", "Scolarité", "Classe redoublée", "Statuts de l'inscription"])
    ws.append([1, "OUÉDRAOGO", "Aminata", "F", "14/05/2015", "Public", "", "PDI; Affecté"])
    ws.append([2, "ouédraogo", "Aminata", "F", "14/05/2015", "Public", "", "PDI"])  # Doublon interne au fichier
    ws.append([3, "KABORÉ", "Boureima", "M", "20/08/2014", "Public", "CE2 (2024-2025)", "PDI"])
    buf = io.BytesIO()
    wb.save(buf)
    raw_xlsx = buf.getvalue()

    with app.app_context():
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        res1 = import_students_from_excel(raw_xlsx, cm2)
        assert res1.imported_count == 2
        assert len(res1.skipped_duplicates) == 1
        assert len(res1.errors) == 0

        # Réimporter le même fichier détecte les 2 élèves déjà présents en base
        res2 = import_students_from_excel(raw_xlsx, cm2)
        assert res2.imported_count == 0
        assert len(res2.skipped_duplicates) >= 2

        missing_status_wb = Workbook()
        missing_status_ws = missing_status_wb.active
        missing_status_ws.append(["Nom", "Prénoms", "Sexe", "Date de naissance", "Statuts de l'inscription"])
        missing_status_ws.append(["TRAORÉ", "Élève", "F", "01/01/2015", ""])
        missing_status_buf = io.BytesIO()
        missing_status_wb.save(missing_status_buf)
        missing_status_result = import_students_from_excel(missing_status_buf.getvalue(), cm2)
        assert missing_status_result.imported_count == 0
        assert any("au moins un statut" in message for message in missing_status_result.errors)

        exported = export_students_to_excel(cm2)
        assert exported[:2] == b"PK"  # signature ZIP/XLSX valide
        from openpyxl import load_workbook

        wb_exp = load_workbook(io.BytesIO(exported))
        ws_exp = wb_exp.active
        assert ws_exp.cell(row=2, column=7).value == "Âge"
        assert str(ws_exp.cell(row=3, column=7).value).endswith(" ans")


def test_pdf_and_excel_reports_generation_and_multiyear_historization(app, configured_school):
    """§10, §11, §12 & §3.2 CdC : Génération PDF A4 (relevés, classements, bulletins) + historisation."""
    with app.app_context():
        paths = app.config["RUNTIME_PATHS"]
        settings = EstablishmentSettings.get_singleton()
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        t1 = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        t2 = db.session.get(EvaluationPeriod, configured_school["t2_id"])
        admin = db.session.get(User, configured_school["admin_id"])
        subjects = [
            db.session.get(Subject, configured_school["s_lec_id"]),
            db.session.get(Subject, configured_school["s_calc_id"]),
            db.session.get(Subject, configured_school["s_sport_id"]),
        ]

        wb = Workbook()
        ws = wb.active
        ws.append(["Nom", "Prénoms", "Sexe", "Date de naissance", "Statuts de l'inscription"])
        ws.append(["SAWADOGO", "Rasmata", "F", "10/03/2015", "PDI"])
        ws.append(["ZONGO", "Adama", "M", "22/07/2015", "PDI"])
        b = io.BytesIO()
        wb.save(b)
        import_students_from_excel(b.getvalue(), cm2)
        for enrollment, roll_number in zip(sorted(cm2.enrollments, key=lambda item: item.roll_number), (8, 14)):
            enrollment.roll_number = roll_number
        db.session.commit()

        for enr, t1_vals, t2_vals in zip(
            cm2.enrollments,
            [["8.5", "16", "9"], ["7", "14", "DISP"]],
            [["9", "17", "8.5"], ["7.5", "15", "DISP"]],
        ):
            for s, v in zip(subjects, t1_vals):
                upsert_single_grade(enrollment=enr, period=t1, subject=s, raw_input=v, actor=admin)
            for s, v in zip(subjects, t2_vals):
                upsert_single_grade(enrollment=enr, period=t2, subject=s, raw_input=v, actor=admin)

        p_res = compute_period_class_results(cm2, t1)
        ann_res = compute_annual_class_results(cm2)

        pdf_releve = generate_period_releve_pdf(settings, paths, p_res)
        pdf_rank_p = generate_merit_ranking_pdf(settings, paths, p_res, is_annual=False)
        pdf_rank_a = generate_merit_ranking_pdf(settings, paths, ann_res, is_annual=True)
        pdf_bul_p = generate_periodic_bulletins_pdf(settings, paths, p_res)
        pdf_bul_a = generate_annual_bulletins_pdf(settings, paths, ann_res)
        trusted_bulletin_key, _key_id = export_bulletin_public_key(paths)
        assert verify_bulletin_pdf(pdf_bul_p, trusted_public_key_pem=trusted_bulletin_key)["bulletin_count"] == 2
        assert verify_bulletin_pdf(pdf_bul_a, trusted_public_key_pem=trusted_bulletin_key)["bulletin_count"] == 2
        for bulletin_pdf in (pdf_bul_p, pdf_bul_a):
            numbered_bulletins = fitz.open(stream=bulletin_pdf, filetype="pdf")
            assert len(numbered_bulletins) == 2
            assert "1/2" in numbered_bulletins[0].get_text()
            assert "2/2" in numbered_bulletins[1].get_text()

        for doc_bytes in (pdf_releve, pdf_rank_p, pdf_rank_a, pdf_bul_p, pdf_bul_a):
            assert doc_bytes.startswith(b"%PDF-")
            assert len(doc_bytes) > 1500
        for ranking_pdf, ranking_rows in (
            (pdf_rank_p, p_res.ranked_rows),
            (pdf_rank_a, ann_res.ranked_rows),
        ):
            ranking_text = " ".join(
                " ".join(page.get_text().split())
                for page in fitz.open(stream=ranking_pdf, filetype="pdf")
            )
            assert "Total points" in ranking_text
            if ranking_rows:
                first_name = ranking_rows[0].enrollment.student.last_name
                expected_points = format_decimal_fr(
                    ranking_rows[0].total_weighted_points,
                    p_res.decimal_places,
                    p_res.rounding_mode,
                )
                assert first_name in ranking_text
                assert expected_points in ranking_text
                if len(ranking_rows) > 1:
                    second_name = ranking_rows[1].enrollment.student.last_name
                    assert ranking_text.index(first_name) < ranking_text.index(second_name)

        period_releve_book = load_workbook(io.BytesIO(export_period_releve_to_excel(settings, p_res)))
        period_releve_sheet = period_releve_book["Relevé de notes"]
        assert period_releve_sheet["A3"].value == "N° d’ordre"
        assert [period_releve_sheet.cell(row=row, column=1).value for row in (4, 5)] == [1, 2]
        period_rank_sheet = period_releve_book["Ordre de mérite"]
        period_headers = [cell.value for cell in period_rank_sheet[3]]
        assert period_headers.index("Total points") < next(
            idx for idx, value in enumerate(period_headers) if str(value).startswith("Moyenne /")
        )
        if p_res.ranked_rows:
            assert period_rank_sheet.cell(row=4, column=period_headers.index("Total points") + 1).value == format_decimal_fr(
                p_res.ranked_rows[0].total_weighted_points,
                p_res.decimal_places,
                p_res.rounding_mode,
            )

        annual_rank_book = load_workbook(io.BytesIO(export_annual_ranking_to_excel(settings, ann_res)))
        annual_rank_sheet = annual_rank_book.active
        annual_headers = [cell.value for cell in annual_rank_sheet[3]]
        assert annual_headers.index("Total points") < next(
            idx for idx, value in enumerate(annual_headers) if str(value).startswith("Moyenne annuelle /")
        )
        if ann_res.ranked_rows:
            assert annual_rank_sheet.cell(row=4, column=annual_headers.index("Total points") + 1).value == format_decimal_fr(
                ann_res.ranked_rows[0].total_weighted_points,
                ann_res.decimal_places,
                ann_res.rounding_mode,
            )
            assert annual_rank_sheet.cell(row=4, column=3).value == ann_res.ranked_rows[0].enrollment.student.last_name
        assert export_annual_ranking_to_excel(settings, ann_res)[:2] == b"PK"

        # Vérification du passage d'année, redoublement et conservation du directeur/titulaire historisés
        yr_old = cm2.school_year
        yr_old.status = STATUS_CLOTUREE
        yr_next = SchoolYear(
            label="2027-2028",
            age_reference_date=date(2027, 10, 1),
            status=STATUS_OUVERTE,
            default_director_name="Mme NOUVELLE Directrice",
            default_director_title="La Directrice",
        )
        db.session.add(yr_next)
        db.session.flush()
        cm2_next = AcademicClass(
            school_year_id=yr_next.id,
            name="CM2 A",
            director_name="Mme NOUVELLE Directrice",
            director_title="La Directrice",
            titulaire_name="M. NOUVEAU Titulaire",
        )
        db.session.add(cm2_next)
        db.session.flush()

        enr_list = list(cm2.enrollments)
        counts = promote_or_repeat_students(
            source_class=cm2,
            target_class=cm2_next,
            decisions_by_enrollment_id={
                enr_list[0].id: "SORTI",
                enr_list[1].id: "REDOUBLE",
            },
        )
        assert counts["enrolled"] == 1
        assert counts["marked_left"] == 1
        repeated_enr = cm2_next.enrollments[0]
        assert "CM2 A (2026-2027)" in (repeated_enr.repeated_class_detail or "")
        # L'ancienne classe conserve son ancien directeur !
        assert cm2.director_name == "M. OUÉDRAOGO Issiaka"
        assert cm2_next.director_name == "Mme NOUVELLE Directrice"


def test_sqlite_wal_backup_tamper_detection_restore_and_program_upgrade(tmp_path, monkeypatch):
    """§14, §19 tests n°10, 11, 12 CdC : WAL, sauvegarde à chaud, intégrité, restauration et mise à jour."""
    assert is_network_unc_path(r"\\SERVEUR-ECOLE\Partage\Yelen") is True
    assert is_network_unc_path(str(tmp_path)) is False

    data_dir = tmp_path / "school_data"
    paths = build_runtime_paths(data_dir_override=data_dir)
    app1 = create_app(runtime_paths=paths)

    with app1.app_context():
        # Vérifier que le mode WAL est bien actif sur le fichier SQLite
        mode = db.session.execute(db.text("PRAGMA journal_mode;")).scalar()
        assert str(mode).lower() == "wal"

        st = Student(
            unique_code="ELV-2026-0001",
            last_name="TAPSOBA",
            first_names="Salfo",
            sex="M",
            birth_date=date(2015, 5, 1),
        )
        db.session.add(st)
        db.session.commit()
        paths.logos_dir.mkdir(parents=True, exist_ok=True)
        logo_path = paths.logos_dir / "logo_etablissement.png"
        logo_path.write_bytes(b"test-logo-before-backup")

        archive_path = create_safe_backup(
            paths,
            app_version="1.0.0",
            trigger_type="MANUAL",
            created_by="admin",
            notes="Avant modification",
        )
        assert archive_path.is_file()
        ver = verify_backup_archive(archive_path)
        assert ver.is_valid is True

        # Le test de récupération s'exécute dans un sandbox et ne modifie ni la base active ni les fichiers.
        active_db_before_test = paths.db_path.read_bytes()
        isolated_test = run_isolated_restore_test(archive_path)
        assert isolated_test.is_valid is True
        assert isolated_test.operation == "isolated_restore"
        assert "isolée réussie" in isolated_test.message
        assert Student.query.count() == 1
        assert paths.db_path.read_bytes() == active_db_before_test
        assert logo_path.read_bytes() == b"test-logo-before-backup"

        # Un ZIP qui ajoute un chemin de sortie de l'arborescence est rejeté avant restauration.
        traversal_archive = tmp_path / "backup_traversal.zip"
        with zipfile.ZipFile(archive_path, "r") as source, zipfile.ZipFile(
            traversal_archive, "w", compression=zipfile.ZIP_DEFLATED
        ) as malicious:
            for member in source.infolist():
                malicious.writestr(member.filename, source.read(member.filename))
            malicious.writestr("../restore_escape.txt", b"must not be extracted")
        traversal_verification = verify_backup_archive(traversal_archive)
        assert traversal_verification.is_valid is False
        pre_restore_files = sorted(paths.backups_dir.glob("yelen_notes_backup_pre_restore_*.zip"))
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
        rejected_drill = run_isolated_restore_test(traversal_archive)
        assert rejected_drill.is_valid is False
        assert list(tmp_path.glob("yelen_restore_drill_*")) == []
        escape_target = tmp_path / "restore_escape.txt"
        with pytest.raises(BackupError, match="Restauration annulée"):
            restore_from_backup_archive(traversal_archive, paths, app_version="1.0.0", restored_by="admin")
        assert not escape_target.exists()
        assert sorted(paths.backups_dir.glob("yelen_notes_backup_pre_restore_*.zip")) == pre_restore_files

        windows_traversal_archive = tmp_path / "backup_windows_traversal.zip"
        with zipfile.ZipFile(archive_path, "r") as source, zipfile.ZipFile(
            windows_traversal_archive, "w", compression=zipfile.ZIP_DEFLATED
        ) as malicious:
            for member in source.infolist():
                malicious.writestr(member.filename, source.read(member.filename))
            malicious.writestr(r"logos/..\\restore_escape.txt", b"must not escape logos")
        assert verify_backup_archive(windows_traversal_archive).is_valid is False

        # Altération de données après la sauvegarde
        db.session.add(
            Student(
                unique_code="ELV-2026-0002",
                last_name="INTRUS",
                first_names="Test",
                sex="M",
                birth_date=date(2015, 6, 1),
            )
        )
        db.session.commit()
        assert Student.query.count() == 2
        logo_path.write_bytes(b"test-logo-after-backup")

        # Restauration de la sauvegarde -> retour exact à 1 élève + intégrité OK
        restore_from_backup_archive(archive_path, paths, app_version="1.0.0", restored_by="admin")
        assert Student.query.count() == 1
        assert logo_path.read_bytes() == b"test-logo-before-backup"
        assert Student.query.first().last_name == "TAPSOBA"

        ok, msg = run_sqlite_integrity_check(paths.db_path)
        assert ok is True and msg == "ok"

        # Vérifier la détection d'une archive corrompue / altérée
        corrupted_zip = tmp_path / "corrupted.zip"
        with zipfile.ZipFile(corrupted_zip, "w") as zf:
            zf.writestr("database/ecole.db", b"not-a-valid-sqlite-db")
            zf.writestr("manifest.json", '{"db_sha256": "deadbeef"}')
        bad_ver = verify_backup_archive(corrupted_zip)
        assert bad_ver.is_valid is False

        db.session.remove()
        db.engine.dispose()

    # Simulation d'une mise à jour du programme (nouvelle instance sur le même data_dir indépendant)
    app2 = create_app(runtime_paths=paths)
    with app2.app_context():
        assert Student.query.count() == 1
        db.session.remove()
        db.engine.dispose()

    # Vérification de la base de démonstration séparée (`ecole_demo.db`)
    demo_paths = build_runtime_paths(data_dir_override=data_dir, is_demo_mode=True)
    assert demo_paths.db_path.name == "ecole_demo.db"
    assert demo_paths.db_path != paths.db_path
    demo_app = create_app(runtime_paths=demo_paths)
    with demo_app.app_context():
        info = populate_demo_database(demo_paths)
        assert info["status"] == "created"
        assert Student.query.count() >= 7
        db.session.remove()
        db.engine.dispose()


def test_offline_assets_have_zero_external_cdn_links():
    """§15 & §19 test n°2 CdC : Aucune dépendance CDN, police distante ou URL externe dans les templates/CSS."""
    root = Path(__file__).resolve().parent.parent
    templates_dir = root / "resources" / "templates"
    static_dir = root / "resources" / "static"

    assert (static_dir / "bootstrap" / "bootstrap.min.css").is_file()
    assert (static_dir / "bootstrap" / "bootstrap.bundle.min.js").is_file()
    assert (static_dir / "fonts" / "DejaVuSans.ttf").is_file()
    assert (static_dir / "fonts" / "DejaVuSans-Bold.ttf").is_file()

    forbidden_markers = (
        "https://",
        "http://cdn",
        "jsdelivr",
        "unpkg.com",
        "cdnjs",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
    )
    for html_file in templates_dir.rglob("*.html"):
        content = html_file.read_text(encoding="utf-8").lower()
        for marker in forbidden_markers:
            assert marker not in content, f"Lien distant interdit '{marker}' trouvé dans {html_file}"


def test_annual_bulletin_decision_mention_and_blank_below_average(app, client, configured_school):
    """Bulletin de fin d'année : afficher « Passe en classe supérieure » si MOYENNE ANNUELLE >= la moyenne,
    et laisser un vide en face de DÉCISION DE FIN D'ANNÉE si MOYENNE ANNUELLE < la moyenne."""
    from tests.conftest import extract_csrf_token
    from yelen_notes.services.pdf_service import (
        _build_single_annual_bulletin_flowables,
        _build_styles,
        ensure_pdf_fonts,
    )
    from yelen_notes.services.student_service import create_and_enroll_student

    with app.app_context():
        paths = app.config["RUNTIME_PATHS"]
        settings = EstablishmentSettings.get_singleton()
        cm2 = db.session.get(AcademicClass, configured_school["cm2_id"])
        t1 = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        t2 = db.session.get(EvaluationPeriod, configured_school["t2_id"])
        admin = db.session.get(User, configured_school["admin_id"])
        subjects = [
            db.session.get(Subject, configured_school["s_lec_id"]),   # /10 coef 1
            db.session.get(Subject, configured_school["s_calc_id"]),  # /20 ramené sur /10 coef 2
            db.session.get(Subject, configured_school["s_sport_id"]), # /10 coef 1
        ]

        # Élève 1 : exactement la moyenne (5,00 / 10)
        enr_exact = create_and_enroll_student(
            academic_class=cm2, last_name="OUÉDRAOGO", first_names="Aïcha", sex="F", birth_date=date(2015, 2, 10)
        )
        # Élève 2 : au-dessus de la moyenne (7,50 / 10)
        enr_above = create_and_enroll_student(
            academic_class=cm2, last_name="SAWADOGO", first_names="Issa", sex="M", birth_date=date(2015, 5, 14)
        )
        # Élève 3 : en dessous de la moyenne (4,00 / 10), même si annual_decision contenait une autre valeur
        enr_below = create_and_enroll_student(
            academic_class=cm2, last_name="TRAORÉ", first_names="Salif", sex="M", birth_date=date(2015, 9, 20)
        )
        enr_below.annual_decision = "Redouble"
        db.session.commit()

        for p in (t1, t2):
            for s, v in zip(subjects, ["5", "10", "5"]):
                upsert_single_grade(enrollment=enr_exact, period=p, subject=s, raw_input=v, actor=admin)
            for s, v in zip(subjects, ["7.5", "15", "7.5"]):
                upsert_single_grade(enrollment=enr_above, period=p, subject=s, raw_input=v, actor=admin)
            for s, v in zip(subjects, ["4", "8", "4"]):
                upsert_single_grade(enrollment=enr_below, period=p, subject=s, raw_input=v, actor=admin)

        ann_res = compute_annual_class_results(cm2)
        row_exact = ann_res.all_rows_by_enrollment[enr_exact.id]
        row_above = ann_res.all_rows_by_enrollment[enr_above.id]
        row_below = ann_res.all_rows_by_enrollment[enr_below.id]

        assert str(row_exact.rounded_annual_average) == "5.00"
        assert row_exact.annual_decision_mention == "Passe en classe supérieure"
        assert str(row_above.rounded_annual_average) == "7.50"
        assert row_above.annual_decision_mention == "Passe en classe supérieure"
        assert str(row_below.rounded_annual_average) == "4.00"
        assert row_below.annual_decision_mention == ""

        # Vérification exacte du bloc PDF du Bulletin de fin d'année
        f_reg, f_bold = ensure_pdf_fonts(paths.fonts_dir)
        styles = _build_styles(f_reg, f_bold)

        flow_exact = _build_single_annual_bulletin_flowables(settings, paths, ann_res, row_exact, styles, 500.0)
        syn_text_exact = " ".join(
            getattr(cell, "text", "")
            for f in flow_exact
            if hasattr(f, "_cellvalues")
            for r in f._cellvalues
            for cell in r
        )
        assert "<b>DÉCISION DE FIN D'ANNÉE :</b> Passe en classe supérieure" in syn_text_exact
        assert "À délibérer" not in syn_text_exact

        flow_below = _build_single_annual_bulletin_flowables(settings, paths, ann_res, row_below, styles, 500.0)
        syn_text_below = " ".join(
            getattr(cell, "text", "")
            for f in flow_below
            if hasattr(f, "_cellvalues")
            for r in f._cellvalues
            for cell in r
        )
        assert "<b>DÉCISION DE FIN D'ANNÉE :</b> " in syn_text_below
        assert "Passe en classe supérieure" not in syn_text_below
        assert "À délibérer" not in syn_text_below
        assert "Redouble" not in syn_text_below

        pdf_exact = generate_annual_bulletins_pdf(settings, paths, ann_res, enrollment_ids=[enr_exact.id])
        pdf_below = generate_annual_bulletins_pdf(settings, paths, ann_res, enrollment_ids=[enr_below.id])
        assert pdf_exact.startswith(b"%PDF-") and len(pdf_exact) > 1500
        assert pdf_below.startswith(b"%PDF-") and len(pdf_below) > 1500

        cm2_id = cm2.id
        exact_id = enr_exact.id
        below_id = enr_below.id

    # Vérification de l'aperçu HTML officiel du Bulletin annuel
    login_page = client.get("/connexion", follow_redirects=True)
    tok = extract_csrf_token(login_page.data)
    client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": tok},
        follow_redirects=True,
    )

    html_exact = client.get(
        f"/resultats/bulletins?class_id={cm2_id}&scope=ANNUEL&preview_id={exact_id}"
    ).data.decode("utf-8")
    assert "<strong>DÉCISION DE FIN D'ANNÉE :</strong> Passe en classe supérieure" in html_exact

    html_below = client.get(
        f"/resultats/bulletins?class_id={cm2_id}&scope=ANNUEL&preview_id={below_id}"
    ).data.decode("utf-8")
    assert "<strong>DÉCISION DE FIN D'ANNÉE :</strong>" in html_below
    assert "Passe en classe supérieure" not in html_below
    assert "À délibérer" not in html_below

