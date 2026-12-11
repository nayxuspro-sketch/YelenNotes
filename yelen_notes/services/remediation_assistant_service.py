"""Pistes de remédiation déterministes, locales et vérifiables par l'enseignant."""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata
from typing import Iterable

from yelen_notes.models import PedagogicalResource
from yelen_notes.services.pedagogy_service import (
    DECLINE_THRESHOLD_POINTS,
    LOW_SCORE_THRESHOLD_PERCENT,
    RemediationSignal,
)


@dataclass(frozen=True)
class RemediationRule:
    code: str
    label: str
    explanation: str


@dataclass(frozen=True)
class RemediationPlan:
    rules: tuple[RemediationRule, ...]
    steps: tuple[str, ...]


@dataclass(frozen=True)
class ResourceMatch:
    resource: PedagogicalResource
    reason: str


def normalize_tag(value: str | None) -> str:
    """Normalisation minimale pour comparer des étiquettes, sans modèle probabiliste."""
    decomposed = unicodedata.normalize("NFKD", value or "")
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.casefold().replace("_", " ").replace("-", " ").split())


def build_remediation_plan(signal: RemediationSignal) -> RemediationPlan:
    """Explique les seuils déclencheurs et fournit des étapes génériques, non diagnostiques."""
    rules: list[RemediationRule] = []
    if signal.score_percent < LOW_SCORE_THRESHOLD_PERCENT:
        rules.append(RemediationRule(
            code="LOW_SCORE",
            label="Résultat inférieur à 50 %",
            explanation=(
                f"{signal.score_percent:.0f} % est inférieur au seuil de "
                f"{LOW_SCORE_THRESHOLD_PERCENT:.0f} % du barème de référence."
            ),
        ))
    if (
        signal.change_points is not None
        and signal.change_points <= -DECLINE_THRESHOLD_POINTS
    ):
        rules.append(RemediationRule(
            code="DECLINE",
            label="Baisse d'au moins 15 points",
            explanation=(
                f"La variation est de {signal.change_points:+.0f} points de pourcentage "
                f"par rapport à la période précédente (seuil : -{DECLINE_THRESHOLD_POINTS:.0f})."
            ),
        ))

    subject = normalize_tag(signal.subject_name)
    if any(word in subject for word in ("math", "calcul", "geometr", "mesure")):
        steps = (
            "Demander à l'élève d'expliquer sa démarche sur un exemple court.",
            "Reprendre un exemple guidé, puis proposer trois exercices progressifs.",
            "Vérifier la même compétence avec une question brève lors de la prochaine séance.",
        )
    elif any(word in subject for word in ("franc", "lecture", "langue", "dict", "redaction")):
        steps = (
            "Faire lire ou écouter un court texte et demander à l'élève de reformuler l'idée principale.",
            "Travailler une seule difficulté repérée avec un exemple accompagné.",
            "Vérifier la compréhension avec une nouvelle question courte.",
        )
    else:
        steps = (
            "Vérifier la notion avec une question courte ou un exemple oral; ne pas déduire une cause de la note seule.",
            "Montrer une démarche, puis faire réaliser trois tâches courtes et graduées.",
            "Observer à nouveau la compétence lors d'une activité ultérieure.",
        )
    return RemediationPlan(tuple(rules), steps)


def match_library_resources(
    resources: Iterable[PedagogicalResource],
    *,
    level_labels: Iterable[str | None],
    subject_name: str,
    review_topics: Iterable[str] = (),
    limit: int = 3,
) -> list[ResourceMatch]:
    """Retient des ressources du même établissement déjà filtrées, niveau et matière exacts.

    Une notion explicitement marquée « à reprendre » est prioritaire si son étiquette correspond
    exactement après normalisation. À défaut, les ressources sans notion déclarée sont proposées
    comme ressources générales à examiner par l'enseignant; les autres notions ne sont pas extrapolées.
    """
    normalized_levels = {normalize_tag(label) for label in level_labels if normalize_tag(label)}
    normalized_subject = normalize_tag(subject_name)
    if not normalized_levels or not normalized_subject or limit <= 0:
        return []
    topics = {normalize_tag(topic) for topic in review_topics if normalize_tag(topic)}
    candidates = [
        resource for resource in resources
        if normalize_tag(resource.educational_level) in normalized_levels
        and normalize_tag(resource.subject) == normalized_subject
    ]
    ranked: list[tuple[int, str, PedagogicalResource, str]] = []
    for resource in candidates:
        notion = normalize_tag(resource.notion)
        if notion and topics and notion in topics:
            ranked.append((0, normalize_tag(resource.title), resource, "Notion marquée « à reprendre » et étiquettes matière/niveau concordantes."))
        elif not notion:
            ranked.append((1, normalize_tag(resource.title), resource, "Ressource générale de la même matière et du même niveau; notion à vérifier."))
        elif not topics:
            ranked.append((2, normalize_tag(resource.title), resource, "Même matière et même niveau; vérifier que la notion convient à l'objectif."))
    ranked.sort(key=lambda item: (item[0], item[1], item[2].id or 0))
    return [ResourceMatch(resource=item[2], reason=item[3]) for item in ranked[:limit]]
