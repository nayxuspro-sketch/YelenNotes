"""Fiches de suivi familial déterministes, lisibles et sans diagnostic automatisé."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import unicodedata

from yelen_notes.services.calculation_service import StudentPeriodComputed
from yelen_notes.services.pedagogy_service import DECLINE_THRESHOLD_POINTS, LOW_SCORE_THRESHOLD_PERCENT


@dataclass(frozen=True)
class FollowupFocus:
    subject_name: str
    reason: str
    home_activity: str


@dataclass(frozen=True)
class FamilyFollowup:
    progress_points: tuple[str, ...]
    focus_points: tuple[FollowupFocus, ...]
    next_steps: tuple[str, ...]
    evaluated_subject_count: int
    rules_note: str


def _normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _family_activity(subject_name: str) -> str:
    label = _normalized(subject_name)
    if any(word in label for word in ("math", "calcul", "geometr", "mesure")):
        return "Faire quelques calculs oraux avec des objets ou des situations de la vie quotidienne, sans pression."
    if any(word in label for word in ("franc", "lecture", "langue", "dict", "redaction")):
        return "Lire ensemble un court texte et demander à l’enfant de le raconter avec ses propres mots."
    return f"Revoir une courte activité de « {subject_name} » et laisser l’enfant expliquer sa démarche."


def build_family_followup(
    current: StudentPeriodComputed | None,
    previous: StudentPeriodComputed | None = None,
) -> FamilyFollowup:
    """Construit quelques repères à partir des notes numériques de deux périodes successives.

    Les absences, dispenses et notes non saisies ne déclenchent jamais de piste. Les deux seuils
    sont explicités dans la fiche; ils servent uniquement à attirer l'attention, pas à diagnostiquer.
    """
    if current is None:
        return FamilyFollowup(
            progress_points=(),
            focus_points=(),
            next_steps=("Demander à l’enseignant quelles activités simples peuvent accompagner l’enfant cette période.",),
            evaluated_subject_count=0,
            rules_note="Aucune note numérique disponible pour cette période; aucun repère automatique n’est produit.",
        )

    previous_cells = previous.subject_cells if previous is not None else {}
    progress_points: list[str] = []
    focus_points: list[FollowupFocus] = []
    evaluated_subject_count = 0

    for subject_id, cell in current.subject_cells.items():
        if cell.status != "NUMERIQUE" or cell.on_subject_scale is None:
            continue
        reference_scale = Decimal(str(cell.subject.reference_scale or 0))
        if reference_scale <= 0:
            continue
        evaluated_subject_count += 1
        current_percent = cell.on_subject_scale * Decimal("100") / reference_scale
        previous_cell = previous_cells.get(subject_id)
        previous_percent = None
        if (
            previous_cell is not None
            and previous_cell.status == "NUMERIQUE"
            and previous_cell.on_subject_scale is not None
        ):
            previous_percent = previous_cell.on_subject_scale * Decimal("100") / reference_scale

        subject_name = cell.subject.name
        if previous_percent is not None:
            change = current_percent - previous_percent
            if change > 0:
                progress_points.append(f"Progression observée en {subject_name} par rapport à la période précédente.")

        reasons = []
        if current_percent < LOW_SCORE_THRESHOLD_PERCENT:
            reasons.append("résultat inférieur à la moitié du barème de référence")
        if previous_percent is not None and current_percent - previous_percent <= -DECLINE_THRESHOLD_POINTS:
            reasons.append("baisse d’au moins 15 points par rapport à la période précédente")
        if reasons:
            focus_points.append(
                FollowupFocus(
                    subject_name=subject_name,
                    reason=" et ".join(reasons),
                    home_activity=_family_activity(subject_name),
                )
            )

    focus_points.sort(key=lambda item: item.subject_name.casefold())
    focus_points = focus_points[:3]
    progress_points = progress_points[:3]

    if focus_points:
        next_steps = tuple(item.home_activity for item in focus_points)
    elif evaluated_subject_count:
        next_steps = (
            "Encourager les efforts réguliers et demander à l’enfant de raconter ce qu’il a appris.",
            "Consulter le bulletin ou échanger avec l’enseignant pour choisir la prochaine étape.",
        )
    else:
        next_steps = ("Demander à l’enseignant quelles activités simples peuvent accompagner l’enfant cette période.",)

    return FamilyFollowup(
        progress_points=tuple(progress_points),
        focus_points=tuple(focus_points),
        next_steps=next_steps,
        evaluated_subject_count=evaluated_subject_count,
        rules_note=(
            "Les pistes sont de simples repères : elles apparaissent pour une note numérique sous 50 % du barème "
            "ou une baisse d’au moins 15 points entre deux périodes. Les absences, dispenses et notes non saisies "
            "ne déclenchent aucune piste. L’enseignant et la famille gardent leur jugement."
        ),
    )


def build_neutral_followup_sms(first_name: str) -> str:
    """Message court de disponibilité, sans note ni détail pédagogique, à copier par un adulte."""
    normalized_name = " ".join((first_name or "").split())
    safe_name = normalized_name.split(" ", 1)[0][:60] if normalized_name else "votre enfant"
    return f"Bonjour, la fiche de suivi de {safe_name} est disponible auprès de l’école. Contactez l’enseignant pour en parler."
