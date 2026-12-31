"""Effectifs d'élèves par statut, classe, genre et année scolaire."""

from __future__ import annotations

import io
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func

from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    EnrollmentStudentStatus,
    Student,
    StudentStatus,
)


HEADER_FILL = PatternFill("solid", fgColor="174A7E")
TOTAL_FILL = PatternFill("solid", fgColor="E8F2EF")
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="172B4D")
BODY_FONT = Font(name="Calibri", size=10, color="172B4D")
THIN = Side(style="thin", color="C7D3DF")
CELL_BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def build_student_status_report(school_year, classes: list[AcademicClass]) -> dict:
    """Construit les effectifs actifs sans élargir le périmètre des classes fourni par la route."""
    establishment_id = school_year.establishment_id or 1
    class_ids = [academic_class.id for academic_class in classes]
    statuses = StudentStatus.query.filter_by(establishment_id=establishment_id).order_by(
        StudentStatus.display_order, StudentStatus.id
    ).all()

    by_status_and_class: dict[tuple[int, int], dict[str, int]] = defaultdict(
        lambda: {"F": 0, "M": 0, "total": 0}
    )
    used_status_ids: set[int] = set()
    unique_by_class: dict[int, dict[str, int]] = defaultdict(
        lambda: {"F": 0, "M": 0, "total": 0}
    )
    if class_ids:
        grouped_counts = (
            db.session.query(
                ClassEnrollment.class_id,
                EnrollmentStudentStatus.status_id,
                Student.sex,
                func.count(ClassEnrollment.id),
            )
            .join(Student, Student.id == ClassEnrollment.student_id)
            .join(
                EnrollmentStudentStatus,
                EnrollmentStudentStatus.enrollment_id == ClassEnrollment.id,
            )
            .join(StudentStatus, StudentStatus.id == EnrollmentStudentStatus.status_id)
            .filter(
                ClassEnrollment.school_year_id == school_year.id,
                ClassEnrollment.class_id.in_(class_ids),
                ClassEnrollment.is_active.is_(True),
                StudentStatus.establishment_id == establishment_id,
            )
            .group_by(ClassEnrollment.class_id, EnrollmentStudentStatus.status_id, Student.sex)
            .all()
        )
        for class_id, status_id, sex, count in grouped_counts:
            row = by_status_and_class[(class_id, status_id)]
            row[sex] += count
            row["total"] += count
            used_status_ids.add(status_id)

        grouped_unique = (
            db.session.query(ClassEnrollment.class_id, Student.sex, func.count(ClassEnrollment.id))
            .join(Student, Student.id == ClassEnrollment.student_id)
            .filter(
                ClassEnrollment.school_year_id == school_year.id,
                ClassEnrollment.class_id.in_(class_ids),
                ClassEnrollment.is_active.is_(True),
            )
            .group_by(ClassEnrollment.class_id, Student.sex)
            .all()
        )
        for class_id, sex, count in grouped_unique:
            unique_by_class[class_id][sex] = count
            unique_by_class[class_id]["total"] += count

    # Keep active catalogue entries visible even at zero; retain inactive statuses only
    # when they are present in this year's historical enrollment data.
    statuses = [status for status in statuses if status.is_active or status.id in used_status_ids]
    year_counts = {status.id: {"F": 0, "M": 0, "total": 0} for status in statuses}
    class_sections = []
    unique_year_total = {"F": 0, "M": 0, "total": 0}

    for academic_class in classes:
        unique_counts = dict(unique_by_class[academic_class.id])
        for sex in ("F", "M"):
            unique_year_total[sex] += unique_counts[sex]
        unique_year_total["total"] += unique_counts["total"]

        status_rows = []
        for status in statuses:
            counts = dict(by_status_and_class[(academic_class.id, status.id)])
            for sex in ("F", "M"):
                year_counts[status.id][sex] += counts[sex]
            year_counts[status.id]["total"] += counts["total"]
            status_rows.append({"status": status, **counts})

        class_sections.append({
            "academic_class": academic_class,
            "rows": status_rows,
            "unique_counts": unique_counts,
        })

    year_rows = [
        {"status": status, **year_counts[status.id]}
        for status in statuses
    ]
    return {
        "school_year": school_year,
        "classes": classes,
        "statuses": statuses,
        "class_sections": class_sections,
        "year_rows": year_rows,
        "unique_year_total": unique_year_total,
        "active_enrollments_only": True,
    }


def export_student_status_report_to_excel(report: dict, school_name: str = "") -> bytes:
    """Exporte le détail par classe et la synthèse annuelle par statut en .xlsx."""
    workbook = Workbook()
    detail = workbook.active
    detail.title = "Par classe"
    detail.sheet_view.showGridLines = False
    detail.merge_cells("A1:E1")
    detail["A1"] = "ÉTAT PAR STATUT D'ÉLÈVE"
    detail["A1"].font = Font(name="Calibri", size=15, bold=True, color="174A7E")
    detail["A1"].alignment = Alignment(horizontal="center")
    detail.merge_cells("A2:E2")
    detail["A2"] = f"{school_name} — Année scolaire {report['school_year'].label}".strip(" —")
    detail["A2"].font = Font(name="Calibri", size=11, bold=True, color="465B70")
    detail["A2"].alignment = Alignment(horizontal="center")
    detail.merge_cells("A3:E3")
    detail["A3"] = "Inscriptions actives uniquement. Un élève peut apparaître sous plusieurs statuts; les totaux par statut se chevauchent alors."
    detail["A3"].font = Font(name="Calibri", size=9, italic=True, color="607086")
    detail["A3"].alignment = Alignment(wrap_text=True)

    headers = ["Classe", "Statut de l'élève", "Filles", "Garçons", "Total du statut"]
    for col, value in enumerate(headers, start=1):
        cell = detail.cell(row=5, column=col, value=value)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER

    current_row = 6
    for section in report["class_sections"]:
        for item in section["rows"]:
            values = [
                section["academic_class"].name,
                item["status"].label + (" (inactif)" if not item["status"].is_active else ""),
                item["F"], item["M"], item["total"],
            ]
            for col, value in enumerate(values, start=1):
                cell = detail.cell(row=current_row, column=col, value=value)
                cell.font = BODY_FONT
                cell.border = CELL_BORDER
                cell.alignment = Alignment(horizontal="left" if col <= 2 else "center")
            current_row += 1
        values = [
            section["academic_class"].name,
            "EFFECTIF UNIQUE DE LA CLASSE",
            section["unique_counts"]["F"],
            section["unique_counts"]["M"],
            section["unique_counts"]["total"],
        ]
        for col, value in enumerate(values, start=1):
            cell = detail.cell(row=current_row, column=col, value=value)
            cell.fill = TOTAL_FILL
            cell.font = BOLD_FONT
            cell.border = CELL_BORDER
            cell.alignment = Alignment(horizontal="left" if col <= 2 else "center")
        current_row += 1

    detail.freeze_panes = "A6"
    detail.auto_filter.ref = f"A5:E{max(5, current_row - 1)}"
    detail.row_dimensions[3].height = 30
    for index, width in enumerate((22, 32, 14, 14, 18), start=1):
        detail.column_dimensions[get_column_letter(index)].width = width

    summary = workbook.create_sheet("Total année")
    summary.sheet_view.showGridLines = False
    summary.merge_cells("A1:D1")
    summary["A1"] = "SYNTHÈSE ANNUELLE PAR STATUT"
    summary["A1"].font = Font(name="Calibri", size=15, bold=True, color="174A7E")
    summary["A1"].alignment = Alignment(horizontal="center")
    summary.merge_cells("A2:D2")
    summary["A2"] = f"{school_name} — Année scolaire {report['school_year'].label}".strip(" —")
    summary["A2"].font = Font(name="Calibri", size=11, bold=True, color="465B70")
    summary["A2"].alignment = Alignment(horizontal="center")
    summary.merge_cells("A3:D3")
    summary["A3"] = "Les totaux par statut peuvent se chevaucher lorsqu'un élève a plusieurs statuts."
    summary["A3"].font = Font(name="Calibri", size=9, italic=True, color="607086")
    summary["A3"].alignment = Alignment(wrap_text=True)
    for col, value in enumerate(("Statut de l'élève", "Filles", "Garçons", "Total du statut"), start=1):
        cell = summary.cell(row=5, column=col, value=value)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        cell.border = CELL_BORDER
    row_number = 6
    for item in report["year_rows"]:
        values = [
            item["status"].label + (" (inactif)" if not item["status"].is_active else ""),
            item["F"], item["M"], item["total"],
        ]
        for col, value in enumerate(values, start=1):
            cell = summary.cell(row=row_number, column=col, value=value)
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            cell.alignment = Alignment(horizontal="left" if col == 1 else "center")
        row_number += 1
    values = [
        "EFFECTIF UNIQUE DE L'ANNÉE",
        report["unique_year_total"]["F"],
        report["unique_year_total"]["M"],
        report["unique_year_total"]["total"],
    ]
    for col, value in enumerate(values, start=1):
        cell = summary.cell(row=row_number, column=col, value=value)
        cell.fill = TOTAL_FILL
        cell.font = BOLD_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="left" if col == 1 else "center")
    summary.freeze_panes = "A6"
    for index, width in enumerate((34, 15, 15, 20), start=1):
        summary.column_dimensions[get_column_letter(index)].width = width

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
