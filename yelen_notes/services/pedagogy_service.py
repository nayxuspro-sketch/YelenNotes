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
    enrollment_id: int | None = None


@dataclass(frozen=True)
class ScenarioSubjectResult:
    subject_name: str
    below_threshold_cases: int
    threshold_reached_cases: int
    still_below_cases: int


@dataclass(frozen=True)
class RemediationScenario:
    expected_gain_points: Decimal
    threshold_percent: Decimal
    below_threshold_cases: int
    below_threshold_students: int
    threshold_reached_cases: int
    threshold_reached_students: int
    still_below_cases: int
    still_below_students: int
    subjects: tuple[ScenarioSubjectResult, ...]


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
                    enrollment_id=row.enrollment.id,
                )
            )

    return sorted(signals, key=lambda item: (item.roll_number, item.subject_name.casefold()))


def simulate_remediation_scenario(
    current: PeriodClassResults,
    *,
    expected_gain_points: Decimal,
    subject_ids: set[int] | None = None,
) -> RemediationScenario:
    """Simule un gain hypothétique sur les notes numériques sous le seuil, sans modifier les données.

    Chaque situation sous 50 % est calculée indépendamment. Le gain est ajouté en points de
    pourcentage et plafonné à 100 %. Il s'agit d'un scénario arithmétique choisi par l'utilisateur,
    jamais d'une prévision de l'effet réel d'une remédiation.
    """
    gain = Decimal(expected_gain_points)
    if not gain.is_finite() or gain < 0 or gain > Decimal("50"):
        raise ValueError("Le gain hypothétique doit être compris entre 0 et 50 points.")

    counts_by_subject: dict[int, dict[str, int]] = {
        subject.id: {"below": 0, "reached": 0, "remaining": 0}
        for subject in current.subjects
        if subject_ids is None or subject.id in subject_ids
    }
    below_students: set[int] = set()
    reached_students: set[int] = set()
    remaining_students: set[int] = set()
    below_cases = 0
    reached_cases = 0
    remaining_cases = 0

    for row in current.active_rows:
        for subject in current.subjects:
            if subject_ids is not None and subject.id not in subject_ids:
                continue
            cell = row.subject_cells.get(subject.id)
            reference_scale = Decimal(str(subject.reference_scale or 0))
            if (
                cell is None
                or cell.status != "NUMERIQUE"
                or cell.on_subject_scale is None
                or reference_scale <= 0
            ):
                continue
            score_percent = (cell.on_subject_scale * Decimal("100")) / reference_scale
            if score_percent >= LOW_SCORE_THRESHOLD_PERCENT:
                continue

            below_cases += 1
            below_students.add(row.enrollment.id)
            counts = counts_by_subject[subject.id]
            counts["below"] += 1
            if min(Decimal("100"), score_percent + gain) >= LOW_SCORE_THRESHOLD_PERCENT:
                reached_cases += 1
                reached_students.add(row.enrollment.id)
                counts["reached"] += 1
            else:
                remaining_cases += 1
                remaining_students.add(row.enrollment.id)
                counts["remaining"] += 1

    subject_results = tuple(
        ScenarioSubjectResult(
            subject_name=subject.name,
            below_threshold_cases=counts_by_subject[subject.id]["below"],
            threshold_reached_cases=counts_by_subject[subject.id]["reached"],
            still_below_cases=counts_by_subject[subject.id]["remaining"],
        )
        for subject in current.subjects
        if subject.id in counts_by_subject
    )
    return RemediationScenario(
        expected_gain_points=gain,
        threshold_percent=LOW_SCORE_THRESHOLD_PERCENT,
        below_threshold_cases=below_cases,
        below_threshold_students=len(below_students),
        threshold_reached_cases=reached_cases,
        threshold_reached_students=len(reached_students),
        still_below_cases=remaining_cases,
        still_below_students=len(remaining_students),
        subjects=subject_results,
    )
