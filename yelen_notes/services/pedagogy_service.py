"""Repères pédagogiques déterministes à partir des résultats déjà calculés."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import unicodedata

from yelen_notes.services.calculation_service import PeriodClassResults


LOW_SCORE_THRESHOLD_PERCENT = Decimal("50")
DECLINE_THRESHOLD_POINTS = Decimal("15")


@dataclass(frozen=True)
class SubjectProgress:
    subject_name: str
    current_average_percent: Decimal | None
    previous_average_percent: Decimal | None
    change_points: Decimal | None
    evaluated_count: int
    previous_evaluated_count: int


@dataclass(frozen=True)
class RemediationSignal:
    student_name: str
    roll_number: int
    subject_name: str
    current_score: Decimal
    reference_scale: Decimal
    score_percent: Decimal
    previous_score: Decimal | None
    change_points: Decimal | None
    reason: str
    suggestion: str


def _normalize_label(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _suggestion_for_subject(subject_name: str) -> str:
    """Retourne une piste générale, jamais une prescription ni un diagnostic."""
    label = _normalize_label(subject_name)
    if any(word in label for word in ("math", "calcul", "geometr", "mesure")):
        return "Reprendre une notion à la fois avec un exemple guidé, puis proposer 3 exercices courts et progressifs."
    if any(word in label for word in ("franc", "lecture", "langue", "dict", "redaction")):
        return "Faire lire ou relire un court texte, vérifier la compréhension, puis travailler une difficulté ciblée avec l’élève."
    return "Revoir une notion précise avec l’élève, faire un exemple accompagné, puis proposer 3 exercices courts."


def build_subject_progress(
    current: PeriodClassResults,
    previous: PeriodClassResults | None = None,
    subject_ids: set[int] | None = None,
) -> list[SubjectProgress]:
    """Calcule les moyennes de classe par matière sur les seules notes numériques saisies."""
    previous_rows = previous.all_rows_by_enrollment if previous else {}
    progress: list[SubjectProgress] = []

    for subject in current.subjects:
        if subject_ids is not None and subject.id not in subject_ids:
            continue
        reference_scale = Decimal(str(subject.reference_scale or 0))
        if reference_scale <= 0:
            continue
        current_values: list[Decimal] = []
        previous_values: list[Decimal] = []
        for row in current.active_rows:
            cell = row.subject_cells.get(subject.id)
            if cell is not None and cell.status == "NUMERIQUE" and cell.on_subject_scale is not None:
                current_values.append((cell.on_subject_scale * Decimal("100")) / reference_scale)
            old_row = previous_rows.get(row.enrollment.id)
            old_cell = old_row.subject_cells.get(subject.id) if old_row else None
            if old_cell is not None and old_cell.status == "NUMERIQUE" and old_cell.on_subject_scale is not None:
                previous_values.append((old_cell.on_subject_scale * Decimal("100")) / reference_scale)

        current_average = (
            sum(current_values, Decimal("0")) / Decimal(len(current_values)) if current_values else None
        )
        previous_average = (
            sum(previous_values, Decimal("0")) / Decimal(len(previous_values)) if previous_values else None
        )
        progress.append(
            SubjectProgress(
                subject_name=subject.name,
                current_average_percent=current_average,
                previous_average_percent=previous_average,
                change_points=(current_average - previous_average)
                if current_average is not None and previous_average is not None
                else None,
                evaluated_count=len(current_values),
                previous_evaluated_count=len(previous_values),
            )
        )
    return progress


def build_remediation_signals(
    current: PeriodClassResults,
    previous: PeriodClassResults | None = None,
    subject_ids: set[int] | None = None,
) -> list[RemediationSignal]:
    """Signale les notes numériques basses ou les baisses marquées, sans interpréter les données manquantes.

    Les notes sont normalisées sur 100 % du barème de référence de chaque matière. Les absences,
    dispenses et notes non saisies ne déclenchent aucun signal. Une baisse compare uniquement deux
    notes numériques de la même matière pour la même inscription.
    """
    signals: list[RemediationSignal] = []
    previous_rows = previous.all_rows_by_enrollment if previous else {}

    for row in current.active_rows:
        old_row = previous_rows.get(row.enrollment.id)
        for subject in current.subjects:
            if subject_ids is not None and subject.id not in subject_ids:
                continue
            cell = row.subject_cells.get(subject.id)
            if cell is None or cell.status != "NUMERIQUE" or cell.on_subject_scale is None:
                continue

            reference_scale = Decimal(str(subject.reference_scale or 0))
            if reference_scale <= 0:
                continue
            current_percent = (cell.on_subject_scale * Decimal("100")) / reference_scale

            previous_score: Decimal | None = None
            change_points: Decimal | None = None
            old_cell = old_row.subject_cells.get(subject.id) if old_row else None
            if (
                old_cell is not None
                and old_cell.status == "NUMERIQUE"
                and old_cell.on_subject_scale is not None
            ):
                previous_score = old_cell.on_subject_scale
                previous_percent = (previous_score * Decimal("100")) / reference_scale
                change_points = current_percent - previous_percent

            reasons: list[str] = []
            if current_percent < LOW_SCORE_THRESHOLD_PERCENT:
                reasons.append("Résultat inférieur à la moitié du barème")
            if change_points is not None and change_points <= -DECLINE_THRESHOLD_POINTS:
                reasons.append(f"Baisse de {abs(change_points):.0f} points de pourcentage depuis la période précédente")
            if not reasons:
                continue

            signals.append(
                RemediationSignal(
                    student_name=row.enrollment.student.full_name,
                    roll_number=row.enrollment.roll_number,
                    subject_name=subject.name,
                    current_score=cell.on_subject_scale,
                    reference_scale=reference_scale,
                    score_percent=current_percent,
                    previous_score=previous_score,
                    change_points=change_points,
                    reason=" ; ".join(reasons),
                    suggestion=_suggestion_for_subject(subject.name),
                )
            )

    return sorted(signals, key=lambda item: (item.roll_number, item.subject_name.casefold()))
