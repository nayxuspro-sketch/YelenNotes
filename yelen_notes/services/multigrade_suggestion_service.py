"""Suggestions hebdomadaires multigrades explicables, locales et sans écriture de notes."""

from __future__ import annotations

from datetime import date, timedelta
import unicodedata

from yelen_notes.extensions import db
from yelen_notes.models import (
    CurriculumCoverageEntry,
    EvaluationPeriod,
    GRADE_NUMERIQUE,
    Grade,
)
from yelen_notes.services.calculation_service import compute_period_class_results
from yelen_notes.services.pedagogy_service import build_remediation_signals

WEEK_DAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi")


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (value or "").casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _class_label(academic_class) -> str:
    level = academic_class.level_label or academic_class.name
    return f"{level} · {academic_class.name}" if level != academic_class.name else level


def _activity_for(subject_name: str | None, topic: str | None, *, guided: bool) -> str:
    if topic and subject_name:
        prefix = "Avec l’enseignant, " if guided else "En autonomie, "
        return f"{prefix}reprendre « {topic} » en {subject_name} avec un exemple puis une courte tâche adaptée au niveau."
    if topic:
        prefix = "Avec l’enseignant, " if guided else "En autonomie, "
        return f"{prefix}explorer « {topic} » avec une consigne adaptée au niveau."
    if subject_name:
        prefix = "Atelier guidé" if guided else "Atelier autonome"
        return f"{prefix} en {subject_name} : partir d’une situation concrète, puis faire expliquer la démarche."
    return "Réinvestir une notion déjà travaillée; faire verbaliser la démarche et adapter la tâche au niveau."


def _daily_group_activity(summary: dict, day_index: int, *, guided: bool) -> str:
    subject = summary["focus_subject"]
    topic = summary["focus_topic"]
    target = f"« {topic} »" if topic else (subject or "une notion commune")
    if day_index == 0:
        return f"Faire émerger les idées autour de {target}; recueillir les acquis et les questions de chaque niveau."
    if day_index == 3:
        actor = "Avec l’enseignant, " if guided else "En autonomie, "
        return f"{actor}réinvestir {target} dans une situation concrète; varier les consignes selon le niveau."
    if day_index == 4:
        return f"Demander à l’élève d’expliquer {target}, puis proposer deux courtes questions orales non notées."
    return _activity_for(subject, topic, guided=guided)


def build_weekly_multigrade_suggestion(
    academic_classes: list,
    week_start: date,
    subject_ids_by_class: dict[int, set[int]],
) -> dict:
    """Crée un canevas semaine à partir des saisies pédagogiques accessibles.

    Seuls les thèmes enregistrés dans la couverture du programme et les signaux calculés à partir
    des notes numériques sont utilisés. Les résultats individuels ne sont jamais inclus dans la sortie.
    """
    if len(academic_classes) < 2:
        raise ValueError("Sélectionnez au moins deux classes.")
    if week_start.weekday() != 0:
        raise ValueError("La date de début doit être un lundi.")
    year_ids = {academic_class.school_year_id for academic_class in academic_classes}
    if len(year_ids) != 1:
        raise ValueError("Toutes les classes doivent appartenir à la même année scolaire.")

    academic_classes = sorted(academic_classes, key=lambda item: (item.level_label or item.name, item.id))
    class_ids = [item.id for item in academic_classes]
    enrollment_ids = [
        enrollment.id
        for academic_class in academic_classes
        for enrollment in academic_class.enrollments
    ]
    allowed_subject_ids = set().union(*subject_ids_by_class.values()) if subject_ids_by_class else set()
    period_ids_with_numeric_grades: set[int] = set()
    if enrollment_ids and allowed_subject_ids:
        period_ids_with_numeric_grades = {
            period_id
            for (period_id,) in db.session.query(Grade.period_id)
            .filter(
                Grade.enrollment_id.in_(enrollment_ids),
                Grade.subject_id.in_(allowed_subject_ids),
                Grade.status == GRADE_NUMERIQUE,
            )
            .distinct()
            .all()
        }

    periods = (
        EvaluationPeriod.query.filter_by(school_year_id=next(iter(year_ids)))
        .order_by(EvaluationPeriod.display_order, EvaluationPeriod.id)
        .all()
    )
    available_periods = [period for period in periods if period.id in period_ids_with_numeric_grades]
    current_period = available_periods[-1] if available_periods else None
    previous_period = None
    if current_period is not None:
        current_index = next(index for index, period in enumerate(periods) if period.id == current_period.id)
        if current_index > 0:
            previous_period = periods[current_index - 1]

    coverage_rows = (
        CurriculumCoverageEntry.query.filter(CurriculumCoverageEntry.class_id.in_(class_ids))
        .order_by(CurriculumCoverageEntry.subject_id, CurriculumCoverageEntry.topic)
        .all()
        if class_ids
        else []
    )
    coverage_by_class: dict[int, list[CurriculumCoverageEntry]] = {class_id: [] for class_id in class_ids}
    for entry in coverage_rows:
        if entry.subject_id in subject_ids_by_class.get(entry.class_id, set()):
            coverage_by_class[entry.class_id].append(entry)

    class_summaries = []
    common_topic_sets: list[dict[tuple[str, str], CurriculumCoverageEntry]] = []
    common_subject_sets: list[dict[str, str]] = []

    for academic_class in academic_classes:
        allowed_subject_ids = subject_ids_by_class.get(academic_class.id, set())
        subjects = [
            subject for subject in academic_class.subjects
            if subject.is_active and subject.id in allowed_subject_ids
        ]
        subject_by_id = {subject.id: subject for subject in subjects}
        signals = []
        numeric_cell_count = 0
        if current_period is not None:
            current_results = compute_period_class_results(academic_class, current_period)
            numeric_cell_count = sum(
                1
                for row in current_results.active_rows
                for subject_id, cell in row.subject_cells.items()
                if subject_id in allowed_subject_ids and cell.status == GRADE_NUMERIQUE
            )
            previous_results = (
                compute_period_class_results(academic_class, previous_period)
                if previous_period is not None
                else None
            )
            signals = build_remediation_signals(
                current_results,
                previous_results,
                subject_ids=allowed_subject_ids,
            )

        signal_counts: dict[int, int] = {}
        for signal in signals:
            subject_id = next(
                (subject.id for subject in subjects if subject.name == signal.subject_name),
                None,
            )
            if subject_id is not None:
                signal_counts[subject_id] = signal_counts.get(subject_id, 0) + 1

        ordered_focus_subjects = sorted(
            signal_counts,
            key=lambda subject_id: (-signal_counts[subject_id], subject_by_id[subject_id].display_order, subject_by_id[subject_id].name.casefold()),
        )
        coverage = coverage_by_class[academic_class.id]
        review_entries = [entry for entry in coverage if entry.status == "TO_REVIEW"]
        untaught_entries = [entry for entry in coverage if entry.status == "NOT_TAUGHT"]
        chosen_subject_id = ordered_focus_subjects[0] if ordered_focus_subjects else None
        chosen_topic_entry = next(
            (entry for entry in review_entries if entry.subject_id == chosen_subject_id),
            None,
        )
        if chosen_subject_id is None:
            chosen_topic_entry = review_entries[0] if review_entries else (untaught_entries[0] if untaught_entries else None)
            if chosen_topic_entry is not None:
                chosen_subject_id = chosen_topic_entry.subject_id

        chosen_subject = subject_by_id.get(chosen_subject_id) if chosen_subject_id else None
        chosen_topic = chosen_topic_entry.topic if chosen_topic_entry else None
        if ordered_focus_subjects:
            data_basis = (
                "Un ou plusieurs repères calculés à partir des évaluations numériques "
                "(sous 50 % du barème ou baisse d’au moins 15 points)."
            )
        elif current_period is None or numeric_cell_count == 0:
            data_basis = "Aucune note numérique disponible pour cette classe dans la période retenue; la piste repose uniquement sur les notions renseignées."
        else:
            data_basis = "Aucun signal aux seuils explicites dans les évaluations disponibles; les notes individuelles ne sont pas affichées."

        class_summaries.append(
            {
                "id": academic_class.id,
                "label": _class_label(academic_class),
                "focus_subject": chosen_subject.name if chosen_subject else None,
                "focus_topic": chosen_topic,
                "has_progress_signal": bool(signal_counts),
                "data_basis": data_basis,
                "activity": _activity_for(
                    chosen_subject.name if chosen_subject else None,
                    chosen_topic,
                    guided=False,
                ),
                "guided_activity": _activity_for(
                    chosen_subject.name if chosen_subject else None,
                    chosen_topic,
                    guided=True,
                ),
            }
        )

        common_subject_sets.append({_normalize(subject.name): subject.name for subject in subjects})
        class_topics: dict[tuple[str, str], CurriculumCoverageEntry] = {}
        for entry in coverage:
            if entry.status in {"TO_REVIEW", "NOT_TAUGHT"}:
                subject = subject_by_id.get(entry.subject_id)
                if subject:
                    class_topics[(_normalize(subject.name), _normalize(entry.topic))] = entry
        common_topic_sets.append(class_topics)

    common_topic = None
    if common_topic_sets and all(common_topic_sets):
        common_keys = set(common_topic_sets[0])
        for topic_set in common_topic_sets[1:]:
            common_keys.intersection_update(topic_set)
        if common_keys:
            chosen_common_key = sorted(common_keys, key=lambda key: (key[0], key[1]))[0]
            common_topic = common_topic_sets[0][chosen_common_key]
            shared_theme = f"{common_topic.subject.name} · {common_topic.topic}"
            shared_activity = (
                f"Lancer une situation commune autour de « {common_topic.topic} », puis faire formuler "
                "les idées et les questions avant le travail différencié."
            )
        else:
            shared_theme = "Mise en route commune"
            shared_activity = (
                "Présenter une situation concrète liée aux matières communes, recueillir les idées de chaque niveau, "
                "puis adapter les consignes. Aucune notion commune exacte n’est enregistrée pour ces classes."
            )
    else:
        shared_theme = "Mise en route commune"
        shared_activity = (
            "Présenter une situation concrète liée aux matières communes, recueillir les idées de chaque niveau, "
            "puis adapter les consignes. Aucune notion commune exacte n’est enregistrée pour ces classes."
        )

    if common_subject_sets and all(common_subject_sets):
        common_subject_keys = set(common_subject_sets[0])
        for subject_set in common_subject_sets[1:]:
            common_subject_keys.intersection_update(subject_set)
        if common_subject_keys:
            common_subject_names = [common_subject_sets[0][key] for key in sorted(common_subject_keys)]
            shared_theme = common_subject_names[0] if common_topic is None else shared_theme

    days = []
    for index, day_name in enumerate(WEEK_DAYS):
        focus_class = class_summaries[(index - 1) % len(class_summaries)] if index in (1, 2, 3) else None
        group_tasks = {}
        for summary in class_summaries:
            guided = bool(focus_class and summary["id"] == focus_class["id"])
            group_tasks[summary["id"]] = _daily_group_activity(summary, index, guided=guided)
        if index == 0:
            common = shared_activity
        elif index == 4:
            common = "Faire un court retour collectif : chaque niveau explique une démarche et choisit une question à poursuivre avec l’enseignant."
        else:
            common = f"Réactiver le thème « {shared_theme} », puis donner à chaque niveau sa tâche adaptée."
        days.append(
            {
                "name": day_name,
                "date": week_start + timedelta(days=index),
                "common_activity": common,
                "teacher_focus": focus_class["label"] if focus_class else None,
                "group_tasks": group_tasks,
            }
        )

    return {
        "week_start": week_start,
        "week_end": week_start + timedelta(days=len(WEEK_DAYS) - 1),
        "period": current_period,
        "previous_period": previous_period,
        "shared_theme": shared_theme,
        "shared_topic": common_topic.topic if common_topic else None,
        "shared_activity": shared_activity,
        "classes": class_summaries,
        "days": days,
        "rules_note": (
            "Les repères s’appuient sur les notes numériques disponibles : moins de 50 % du barème de référence "
            "ou baisse d’au moins 15 points entre deux périodes. Les absences, dispenses et notes non saisies "
            "sont écartées. Les notions communes viennent uniquement du suivi de couverture saisi par l’équipe. "
            "Cette proposition n’est pas une décision pédagogique : l’enseignant la vérifie, l’adapte et choisit "
            "ce qui sera réellement enseigné. Aucun nom ni score individuel n’est affiché et aucun plan n’est enregistré."
        ),
    }
