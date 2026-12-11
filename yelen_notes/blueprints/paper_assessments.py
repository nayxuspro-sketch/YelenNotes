"""Grilles QCM papier, analyse photo locale et validation humaine des notes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
import secrets
from io import BytesIO

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    ClassEnrollment,
    EvaluationPeriod,
    Grade,
    PaperAssessment,
    PaperAssessmentSheet,
    Subject,
    STATUS_OUVERTE,
    utcnow_naive,
)
from yelen_notes.security import (
    get_accessible_grade_classes_query,
    get_current_establishment_id,
    permission_required,
    record_audit_log,
    user_can_edit_grades,
    user_can_view_grade_class,
    user_can_view_subject,
)
from yelen_notes.services.calculation_service import format_compact_decimal_fr
from yelen_notes.services.grade_service import (
    GradeConflictError,
    GradeValidationError,
    upsert_single_grade,
)
from yelen_notes.services.paper_assessment_service import (
    ANSWER_CHOICES,
    MAX_PHOTO_BYTES,
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    PaperAssessmentError,
    detect_marked_answers,
    render_answer_sheet_pdf,
    score_answers,
)

paper_assessments_bp = Blueprint("paper_assessments", __name__)
PERMISSION = "paper_assessments.manage"


def _json_list(raw: str | None, fallback: list | None = None) -> list:
    try:
        value = json.loads(raw or "")
        return value if isinstance(value, list) else (fallback or [])
    except (TypeError, json.JSONDecodeError):
        return fallback or []


def _active_class_options(year_id: int | None) -> list[AcademicClass]:
    if year_id is None:
        return []
    return get_accessible_grade_classes_query(current_user, year_id).all()


def _assert_scope(assessment: PaperAssessment, *, require_edit: bool = False) -> None:
    if not user_can_view_grade_class(current_user, assessment.class_id):
        abort(404)
    if not user_can_view_subject(current_user, assessment.subject):
        abort(403)
    if require_edit:
        allowed, reason = user_can_edit_grades(
            current_user, assessment.academic_class, assessment.period
        )
        if not allowed:
            abort(403, description=reason)


def _get_assessment_or_404(assessment_id: int) -> PaperAssessment:
    return PaperAssessment.query.filter_by(
        id=assessment_id,
        establishment_id=get_current_establishment_id(current_user),
    ).first_or_404()


def _ensure_sheets(assessment: PaperAssessment) -> list[PaperAssessmentSheet]:
    enrollments = ClassEnrollment.query.filter_by(
        class_id=assessment.class_id, is_active=True
    ).order_by(ClassEnrollment.roll_number, ClassEnrollment.id).all()
    existing = {
        sheet.enrollment_id: sheet
        for sheet in PaperAssessmentSheet.query.filter_by(assessment_id=assessment.id).all()
    }
    for enrollment in enrollments:
        if enrollment.id not in existing:
            sheet = PaperAssessmentSheet(
                assessment_id=assessment.id,
                enrollment_id=enrollment.id,
                token=secrets.token_hex(16),
            )
            db.session.add(sheet)
            existing[enrollment.id] = sheet
    db.session.flush()
    return [existing[enrollment.id] for enrollment in enrollments]


def _assessment_values(assessment: PaperAssessment, sheet: PaperAssessmentSheet) -> tuple[list, list, int, Decimal]:
    key = _json_list(assessment.answer_key_json)
    answers = _json_list(sheet.reviewed_answers_json, _json_list(sheet.detected_answers_json))
    answers = (answers + [None] * assessment.question_count)[:assessment.question_count]
    correct, score = _score_reviewed(assessment, key, answers)
    return key, answers, correct, score


@paper_assessments_bp.route("/notes/evaluations-photo")
@permission_required(PERMISSION, module="grades")
def home():
    year = get_selected_school_year()
    classes = _active_class_options(year.id if year else None)
    accessible_ids = [academic_class.id for academic_class in classes]
    selected_class_id = request.args.get("class_id", type=int)
    selected_class = next((item for item in classes if item.id == selected_class_id), None)
    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=year.id)
        .order_by(EvaluationPeriod.display_order)
        .all()
        if year
        else []
    )
    selected_period_id = request.args.get("period_id", type=int)
    selected_period = next((item for item in periods if item.id == selected_period_id), None)
    subjects = (
        Subject.query.filter_by(class_id=selected_class.id, is_active=True)
        .order_by(Subject.display_order, Subject.name)
        .all()
        if selected_class
        else []
    )
    subjects = [item for item in subjects if user_can_view_subject(current_user, item)]
    assessments = (
        PaperAssessment.query.filter(
            PaperAssessment.establishment_id == get_current_establishment_id(current_user),
            PaperAssessment.class_id.in_(accessible_ids),
        ).order_by(PaperAssessment.created_at.desc(), PaperAssessment.id.desc()).limit(100).all()
        if accessible_ids
        else []
    )
    return render_template(
        "grades/paper_assessments.html",
        year=year,
        classes=classes,
        periods=periods,
        subjects=subjects,
        selected_class=selected_class,
        selected_period=selected_period,
        selected_period_id=selected_period_id,
        assessments=assessments,
        choices=ANSWER_CHOICES,
        question_counts=range(MIN_QUESTIONS, MAX_QUESTIONS + 1),
    )


@paper_assessments_bp.route("/notes/evaluations-photo/creer", methods=["POST"])
@permission_required(PERMISSION, module="grades")
def create():
    year = get_selected_school_year()
    classes = _active_class_options(year.id if year else None)
    academic_class = next(
        (item for item in classes if item.id == request.form.get("class_id", type=int)),
        None,
    )
    period = db.session.get(EvaluationPeriod, request.form.get("period_id", type=int))
    subject = db.session.get(Subject, request.form.get("subject_id", type=int))
    if academic_class is None or period is None or subject is None:
        abort(404)
    if (
        academic_class.school_year_id != period.school_year_id
        or subject.class_id != academic_class.id
        or not subject.is_active
        or not user_can_view_subject(current_user, subject)
    ):
        abort(403)
    allowed, reason = user_can_edit_grades(current_user, academic_class, period)
    if not allowed:
        abort(403, description=reason)
    if period.status != STATUS_OUVERTE:
        flash("Choisissez une période ouverte à la saisie.", "danger")
        return redirect(url_for("paper_assessments.home", class_id=academic_class.id, period_id=period.id))

    try:
        title = " ".join((request.form.get("title") or "").split())
        if not title or len(title) > 120:
            raise PaperAssessmentError("Le titre est obligatoire et limité à 120 caractères.")
        question_count = request.form.get("question_count", type=int)
        if question_count is None or not MIN_QUESTIONS <= question_count <= MAX_QUESTIONS:
            raise PaperAssessmentError(f"Choisissez de {MIN_QUESTIONS} à {MAX_QUESTIONS} questions.")
        answer_key = [request.form.get(f"answer_{index}") for index in range(1, question_count + 1)]
        if any(answer not in ANSWER_CHOICES for answer in answer_key):
            raise PaperAssessmentError("Indiquez la bonne réponse pour chaque question.")
        enrollments = ClassEnrollment.query.filter_by(
            class_id=academic_class.id, is_active=True
        ).all()
        if not enrollments:
            raise PaperAssessmentError("Aucun élève actif n'est inscrit dans cette classe.")

        assessment = PaperAssessment(
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or 1,
            class_id=academic_class.id,
            period_id=period.id,
            subject_id=subject.id,
            title=title,
            question_count=question_count,
            answer_key_json=json.dumps(answer_key),
            created_by_id=current_user.id,
        )
        db.session.add(assessment)
        db.session.flush()
        for enrollment in enrollments:
            db.session.add(PaperAssessmentSheet(
                assessment_id=assessment.id,
                enrollment_id=enrollment.id,
                token=secrets.token_hex(16),
            ))
        db.session.flush()
        record_audit_log(
            "PAPER_ASSESSMENT_CREATE",
            f"Création de l'évaluation papier « {title} » ({question_count} questions)",
            module="grades",
            establishment_id=assessment.establishment_id,
            target_type="PaperAssessment",
            target_id=assessment.id,
            commit=True,
        )
        flash("Évaluation créée. Imprimez une grille pour chaque élève.", "success")
        return redirect(url_for("paper_assessments.detail", assessment_id=assessment.id))
    except PaperAssessmentError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    except IntegrityError:
        db.session.rollback()
        flash("Impossible d'enregistrer cette évaluation. Vérifiez les données puis réessayez.", "danger")
    return redirect(url_for("paper_assessments.home", class_id=academic_class.id, period_id=period.id))


@paper_assessments_bp.route("/notes/evaluations-photo/<int:assessment_id>")
@permission_required(PERMISSION, module="grades")
def detail(assessment_id: int):
    assessment = _get_assessment_or_404(assessment_id)
    _assert_scope(assessment)
    sheets = PaperAssessmentSheet.query.filter_by(assessment_id=assessment.id).join(
        ClassEnrollment
    ).order_by(ClassEnrollment.roll_number, ClassEnrollment.id).all()
    return render_template(
        "grades/paper_assessment_detail.html",
        assessment=assessment,
        sheets=sheets,
        can_edit=user_can_edit_grades(current_user, assessment.academic_class, assessment.period)[0],
    )


@paper_assessments_bp.route("/notes/evaluations-photo/<int:assessment_id>/grilles.pdf")
@permission_required(PERMISSION, module="grades")
def print_sheets(assessment_id: int):
    assessment = _get_assessment_or_404(assessment_id)
    _assert_scope(assessment, require_edit=assessment.status == "OPEN")
    sheets = _ensure_sheets(assessment)
    db.session.commit()
    try:
        content = render_answer_sheet_pdf(assessment, sheets)
    except PaperAssessmentError as exc:
        abort(400, description=str(exc))
    return send_file(
        BytesIO(content),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"grilles-{assessment.id}-{date.today().isoformat()}.pdf",
    )


@paper_assessments_bp.route("/notes/evaluations-photo/<int:assessment_id>/analyser", methods=["POST"])
@permission_required(PERMISSION, module="grades")
def analyze(assessment_id: int):
    assessment = _get_assessment_or_404(assessment_id)
    _assert_scope(assessment, require_edit=True)
    if assessment.status != "OPEN":
        abort(409, description="Cette évaluation est clôturée.")
    uploaded = request.files.get("photo")
    if uploaded is None or not uploaded.filename:
        flash("Choisissez une photo JPEG ou PNG de la feuille complète.", "danger")
        return redirect(url_for("paper_assessments.detail", assessment_id=assessment.id))
    if not uploaded.filename.casefold().endswith((".jpg", ".jpeg", ".png")):
        flash("Formats acceptés : photo JPEG ou PNG.", "danger")
        return redirect(url_for("paper_assessments.detail", assessment_id=assessment.id))
    content = uploaded.stream.read(MAX_PHOTO_BYTES + 1)
    try:
        result = detect_marked_answers(content, assessment.question_count)
        sheet = PaperAssessmentSheet.query.filter_by(
            assessment_id=assessment.id, token=result["token"]
        ).first()
        if sheet is None:
            raise PaperAssessmentError("Cette feuille ne correspond pas à l'évaluation sélectionnée.")
        if sheet.status == "CONFIRMED":
            raise PaperAssessmentError("La note de cette feuille est déjà confirmée. Corrigez-la dans la saisie des notes.")
        sheet.detected_answers_json = json.dumps(result["answers"])
        sheet.reviewed_answers_json = json.dumps(result["answers"])
        sheet.confidence_json = json.dumps(result["confidence"])
        sheet.status = "TO_REVIEW"
        sheet.scanned_at = utcnow_naive()
        db.session.flush()
        record_audit_log(
            "PAPER_ASSESSMENT_SCAN",
            f"Analyse photo de la copie de {sheet.enrollment.student.full_name} pour « {assessment.title} »",
            module="grades",
            establishment_id=assessment.establishment_id,
            target_type="PaperAssessmentSheet",
            target_id=sheet.id,
            commit=True,
        )
        return redirect(url_for(
            "paper_assessments.review", assessment_id=assessment.id, sheet_id=sheet.id
        ))
    except PaperAssessmentError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("paper_assessments.detail", assessment_id=assessment.id))


@paper_assessments_bp.route("/notes/evaluations-photo/<int:assessment_id>/copies/<int:sheet_id>", methods=["GET", "POST"])
@permission_required(PERMISSION, module="grades")
def review(assessment_id: int, sheet_id: int):
    assessment = _get_assessment_or_404(assessment_id)
    _assert_scope(assessment, require_edit=request.method == "POST")
    sheet = PaperAssessmentSheet.query.filter_by(
        id=sheet_id, assessment_id=assessment.id
    ).first_or_404()
    if sheet.status == "READY":
        abort(404)
    key = _json_list(assessment.answer_key_json)
    detected = _json_list(sheet.detected_answers_json)
    confidence = _json_list(sheet.confidence_json)
    values = _json_list(sheet.reviewed_answers_json, detected)
    values = (values + [None] * assessment.question_count)[:assessment.question_count]
    key, values, correct, score = _assessment_values(assessment, sheet)
    existing_grade = Grade.query.filter_by(
        enrollment_id=sheet.enrollment_id,
        period_id=assessment.period_id,
        subject_id=assessment.subject_id,
    ).first()

    if request.method == "POST":
        if assessment.status != "OPEN":
            abort(409, description="Cette évaluation est clôturée.")
        answers = [request.form.get(f"answer_{index}") or None for index in range(1, assessment.question_count + 1)]
        if any(answer not in (*ANSWER_CHOICES, None) for answer in answers):
            abort(400, description="Réponse de QCM invalide.")
        if existing_grade and request.form.get("replace_existing") != "1":
            flash("Une note existe déjà pour cette matière et cette période. Confirmez explicitement son remplacement.", "warning")
            values = answers
            correct, score = _score_reviewed(assessment, key, values)
            return render_template(
                "grades/paper_assessment_review.html",
                assessment=assessment, sheet=sheet, key=key, values=values,
                detected=detected, confidence=confidence, correct=correct, score=score,
                existing_grade=existing_grade, choices=ANSWER_CHOICES,
            )
        correct, score = _score_reviewed(assessment, key, answers)
        raw_value = format_compact_decimal_fr(score)
        try:
            _grade, _changed = upsert_single_grade(
                enrollment=sheet.enrollment,
                period=assessment.period,
                subject=assessment.subject,
                raw_input=raw_value,
                actor=current_user,
                expected_version=existing_grade.version if existing_grade else 0,
                force_overwrite=False,
                comment=f"Évaluation QCM vérifiée : {assessment.title}"[:255],
                commit=False,
            )
            sheet.reviewed_answers_json = json.dumps(answers)
            sheet.status = "CONFIRMED"
            sheet.confirmed_at = utcnow_naive()
            sheet.confirmed_by_id = current_user.id
            db.session.flush()
            record_audit_log(
                "PAPER_ASSESSMENT_GRADE_CONFIRM",
                f"Note confirmée pour {sheet.enrollment.student.full_name} : {correct}/{assessment.question_count}, {raw_value}/{format_compact_decimal_fr(assessment.subject.max_score)}",
                module="grades",
                establishment_id=assessment.establishment_id,
                target_type="PaperAssessmentSheet",
                target_id=sheet.id,
                commit=True,
            )
        except (GradeConflictError, GradeValidationError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            values = answers
            correct, score = _score_reviewed(assessment, key, values)
            return render_template(
                "grades/paper_assessment_review.html",
                assessment=assessment, sheet=sheet, key=key, values=values,
                detected=detected, confidence=confidence, correct=correct, score=score,
                existing_grade=existing_grade, choices=ANSWER_CHOICES,
            )
        flash(
            f"Note vérifiée et enregistrée : {correct}/{assessment.question_count}, "
            f"soit {raw_value}/{format_compact_decimal_fr(assessment.subject.max_score)}.",
            "success",
        )
        return redirect(url_for("paper_assessments.detail", assessment_id=assessment.id))

    return render_template(
        "grades/paper_assessment_review.html",
        assessment=assessment,
        sheet=sheet,
        key=key,
        values=values,
        detected=detected,
        confidence=confidence,
        correct=correct,
        score=score,
        existing_grade=existing_grade,
        choices=ANSWER_CHOICES,
    )


def _score_reviewed(assessment: PaperAssessment, answer_key: list, answers: list) -> tuple[int, Decimal]:
    correct, _score = score_answers(answer_key, answers, assessment.subject.max_score)
    minimum = Decimal(str(assessment.subject.min_score))
    maximum = Decimal(str(assessment.subject.max_score))
    result = minimum + (maximum - minimum) * Decimal(correct) / Decimal(len(answer_key))
    return correct, result.quantize(Decimal("0.001"))
