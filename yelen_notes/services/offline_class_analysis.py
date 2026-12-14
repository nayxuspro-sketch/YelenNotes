"""Explainable, fully local expert rules for class-period learning reviews.

No network calls, remote services, or generated claims are used: every insight is derived
from the already calculated class and subject statistics and can be reviewed by staff.
"""

from __future__ import annotations

from decimal import Decimal

from yelen_notes.models import ABSENCE_ZERO, GRADE_ABSENT, GRADE_NUMERIQUE
from yelen_notes.services.calculation_service import (
    AnnualClassResults,
    PeriodClassResults,
    StudentAnnualComputed,
    StudentPeriodComputed,
)


def _subject_review(results: PeriodClassResults) -> list[dict]:
    policy = results.policy
    absence_policy = policy.absence_policy if policy else ABSENCE_ZERO
    reviews = []
    for subject in results.subjects:
        stats = results.subject_stats[subject.id]
        threshold = (Decimal(str(subject.min_score)) + Decimal(str(subject.max_score))) / Decimal("2")
        scores: list[Decimal] = []
        for row in results.active_rows:
            cell = row.subject_cells[subject.id]
            if cell.status == GRADE_NUMERIQUE and cell.on_subject_scale is not None:
                scores.append(cell.on_subject_scale)
            elif cell.status == GRADE_ABSENT and absence_policy == ABSENCE_ZERO:
                scores.append(Decimal("0"))

        passed_count = sum(score >= threshold for score in scores)
        pass_rate = (
            (Decimal(passed_count) * Decimal("100") / Decimal(len(scores)))
            if scores
            else None
        )
        reviews.append(
            {
                "subject": subject,
                "stats": stats,
                "pass_count": passed_count,
                "pass_rate": pass_rate,
                "evaluated_count": len(scores),
                "threshold": threshold,
            }
        )
    return reviews


def analyze_class_period(
    results: PeriodClassResults,
    previous_results: PeriodClassResults | None = None,
) -> dict:
    """Return aggregate diagnostics and prioritized recommendations using local expert rules."""
    reviews = _subject_review(results)
    threshold = results.general_scale / Decimal("2")
    average = results.class_average
    pass_rate = results.pass_rate_percent
    coverage = results.completion_rate_percent
    ranked_count = results.ranked_count
    active_count = results.active_count

    low_subjects = [
        item for item in reviews
        if item["stats"].average_on_ref is not None
        and item["stats"].average_on_ref < item["threshold"]
    ]
    strong_subjects = [
        item for item in reviews
        if item["stats"].average_on_ref is not None
        and item["stats"].average_on_ref >= item["threshold"]
        and item["pass_rate"] is not None
        and item["pass_rate"] >= Decimal("75")
    ]
    incomplete = sum(item["stats"].missing_count for item in reviews)
    absent = sum(item["stats"].absent_count for item in reviews)

    if active_count == 0:
        status, overview = (
            "Données indisponibles",
            "Aucun élève actif ne permet d’établir un bilan pour cette classe et cette période.",
        )
    elif ranked_count == 0 or average is None:
        status, overview = (
            "Résultats provisoires",
            "Les notes disponibles ne permettent pas encore de calculer une moyenne de classe fiable.",
        )
    elif average >= threshold and (pass_rate is None or pass_rate >= Decimal("70")):
        status, overview = (
            "Dynamique favorable",
            "Les indicateurs disponibles sont globalement encourageants. Il reste utile de consolider les acquis et de suivre les élèves qui rencontrent des difficultés.",
        )
    elif average < threshold or (pass_rate is not None and pass_rate < Decimal("50")):
        status, overview = (
            "Vigilance pédagogique",
            "Les résultats signalent des difficultés à traiter de façon ciblée, en s’appuyant sur les matières les plus fragiles et le suivi régulier des élèves.",
        )
    else:
        status, overview = (
            "Résultats à consolider",
            "Les résultats se situent dans une zone intermédiaire : des actions courtes et régulières peuvent renforcer les acquis avant la prochaine évaluation.",
        )

    recommendations: list[str] = []
    if active_count == 0:
        recommendations.append("Vérifier les inscriptions actives et la période sélectionnée avant de tirer des conclusions pédagogiques.")
    elif incomplete:
        recommendations.append(
            f"Compléter les {incomplete} saisie(s) de note manquante(s) avant de considérer ce bilan comme définitif."
        )
    if average is not None and average < threshold:
        recommendations.append(
            "Prévoir des séances de remédiation courtes, avec exercices progressifs et vérification individuelle des notions fondamentales."
        )
    if low_subjects:
        names = ", ".join(item["subject"].name for item in low_subjects[:3])
        recommendations.append(
            f"Prioriser un diagnostic des notions non maîtrisées en {names}, puis programmer une évaluation formative après la remédiation."
        )
    if strong_subjects:
        names = ", ".join(item["subject"].name for item in strong_subjects[:2])
        recommendations.append(
            f"Capitaliser sur les approches efficaces observées en {names} et partager les activités qui soutiennent la participation des élèves."
        )
    if absent:
        recommendations.append(
            f"Examiner les {absent} absence(s) relevée(s) et organiser, si nécessaire, un rattrapage équitable des apprentissages manqués."
        )
    if previous_results and average is not None and previous_results.class_average is not None:
        delta = average - previous_results.class_average
        meaningful_change = results.general_scale * Decimal("0.03")
        if delta >= meaningful_change:
            recommendations.append("Maintenir les pratiques qui accompagnent la progression constatée et vérifier qu’elle concerne l’ensemble de la classe.")
        elif delta <= -meaningful_change:
            recommendations.append("Comparer les évaluations et les notions abordées avec la période précédente afin d’identifier rapidement l’origine du recul.")
    if not recommendations:
        recommendations.append("Poursuivre les évaluations formatives et consigner les observations utiles pour ajuster les prochaines séquences.")

    if average is None:
        comparison = None
    elif previous_results is None or previous_results.class_average is None:
        comparison = None
    else:
        comparison = average - previous_results.class_average

    return {
        "status": status,
        "overview": overview,
        "average": average,
        "general_scale": results.general_scale,
        "pass_rate": pass_rate,
        "coverage": coverage,
        "ranked_count": ranked_count,
        "active_count": active_count,
        "low_subjects": low_subjects,
        "strong_subjects": strong_subjects,
        "subjects": reviews,
        "missing_count": incomplete,
        "absent_count": absent,
        "comparison": comparison,
        "recommendations": recommendations[:5],
        "engine_label": "Moteur expert pédagogique local",
        "method_note": (
            "Analyse explicable fondée sur les moyennes, taux de réussite, complétude et écarts par matière. "
            "Le calcul s’effectue dans l’application, sans connexion Internet; les recommandations sont des pistes à valider par l’équipe pédagogique."
        ),
    }


def _student_review_text(
    scores: list[tuple[str, Decimal]],
    *,
    missing_count: int = 0,
    absent_count: int = 0,
) -> tuple[str, str]:
    """Summarize a student's normalized results using transparent local thresholds."""
    if not scores:
        analysis = "Les notes disponibles ne suffisent pas à analyser le travail de l’élève pour cette période."
        recommendations = "Compléter les évaluations manquantes et réexaminer les acquis lorsque des résultats seront disponibles."
    else:
        average_percent = sum((score for _, score in scores), Decimal("0")) / Decimal(len(scores))
        strong = [name for name, score in scores if score >= Decimal("75")]
        needs_support = [name for name, score in scores if score < Decimal("50")]
        details = [f"{len(scores)} matière(s) évaluée(s); moyenne descriptive normalisée : {average_percent:.0f} %."]
        if strong:
            details.append("Points d’appui : " + ", ".join(strong[:3]) + ".")
        if needs_support:
            details.append("À consolider : " + ", ".join(needs_support[:3]) + ".")
        elif not strong:
            details.append("Les résultats restent à consolider dans les matières évaluées.")
        analysis = " ".join(details)

        recommendations = []
        if needs_support:
            recommendations.append(
                "Reprendre une notion à la fois en " + ", ".join(needs_support[:2])
                + " avec un exemple guidé, des exercices progressifs et une vérification courte."
            )
        else:
            recommendations.append("Consolider les acquis et vérifier leur réutilisation dans de nouvelles tâches.")
        if strong:
            recommendations.append("Encourager la poursuite des efforts dans " + ", ".join(strong[:2]) + ".")
        if missing_count:
            recommendations.append(f"Compléter les {missing_count} résultat(s) manquant(s) avant un bilan définitif.")
        if absent_count:
            recommendations.append(f"Prévoir, si nécessaire, un rattrapage pour les {absent_count} absence(s) évaluative(s).")
        recommendations = " ".join(recommendations[:3])

    if missing_count and not scores:
        recommendations += f" {missing_count} résultat(s) restent à renseigner."
    if absent_count and not scores:
        recommendations += f" Vérifier le rattrapage des {absent_count} absence(s)."
    return analysis, recommendations


def analyze_student_period_work(
    results: PeriodClassResults,
    student_row: StudentPeriodComputed,
) -> tuple[str, str]:
    """Derive a student's period analysis and recommendations from the local grade matrix."""
    scores: list[tuple[str, Decimal]] = []
    for subject in results.subjects:
        cell = student_row.subject_cells.get(subject.id)
        reference_scale = Decimal(str(subject.reference_scale or 0))
        if cell is None or cell.status != GRADE_NUMERIQUE or cell.on_subject_scale is None or reference_scale <= 0:
            continue
        percent = (Decimal(str(cell.on_subject_scale)) * Decimal("100")) / reference_scale
        scores.append((subject.name, min(Decimal("100"), max(Decimal("0"), percent))))
    return _student_review_text(
        scores,
        missing_count=student_row.missing_count,
        absent_count=student_row.absent_count,
    )


def analyze_student_annual_work(
    results: AnnualClassResults,
    student_row: StudentAnnualComputed,
) -> tuple[str, str]:
    """Derive a student's annual analysis from the same local, normalized subject summaries."""
    scores: list[tuple[str, Decimal]] = []
    missing_count = 0
    for subject in results.subjects:
        summary = student_row.subject_summaries.get(subject.id)
        if summary is None:
            continue
        missing_count += sum(value is None for value in summary.period_values_on_ref.values())
        annual_score = summary.annual_subject_average
        reference_scale = Decimal(str(subject.reference_scale or 0))
        if annual_score is None or reference_scale <= 0:
            continue
        percent = (Decimal(str(annual_score)) * Decimal("100")) / reference_scale
        scores.append((subject.name, min(Decimal("100"), max(Decimal("0"), percent))))
    return _student_review_text(scores, missing_count=missing_count)
