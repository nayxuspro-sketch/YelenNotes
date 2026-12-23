"""Planification journalière hors ligne de classes multigrades et rotations."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import combinations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from yelen_notes.blueprints.dashboard import get_selected_school_year
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    MultigradeGroupActivity,
    MultigradePlan,
    MultigradePlanClass,
    MultigradePlanSession,
    SchoolYear,
)
from yelen_notes.security import (
    get_accessible_classes_query,
    get_accessible_years_query,
    has_permission,
    permission_required,
    record_audit_log,
    user_can_access_establishment,
    user_can_manage_class_subjects,
    user_can_view_class,
    user_can_view_grade_class,
    user_can_view_subject,
)
from yelen_notes.services.multigrade_suggestion_service import build_weekly_multigrade_suggestion

multigrade_bp = Blueprint("multigrade", __name__)


def _plan_classes(plan: MultigradePlan) -> list[AcademicClass]:
    return [link.academic_class for link in plan.class_links]


def _can_manage_classes(classes: list[AcademicClass]) -> bool:
    if not classes:
        return False
    return has_permission(current_user, "classes.create") or all(
        user_can_manage_class_subjects(current_user, cls) for cls in classes
    )


def _parse_time(value: str, label: str) -> str:
    value = (value or "").strip()
    try:
        parsed = datetime.strptime(value, "%H:%M").time()
    except ValueError as exc:
        raise ValueError(f"L'heure « {label} » doit être au format HH:MM.") from exc
    if parsed.strftime("%H:%M") != value:
        raise ValueError(f"L'heure « {label} » doit être au format HH:MM.")
    return value


def _accessible_years():
    return get_accessible_years_query(current_user).order_by(
        SchoolYear.start_date.desc(), SchoolYear.id.desc()
    ).all()


def _select_year(years: list[SchoolYear], requested_id: int | None) -> SchoolYear | None:
    if requested_id:
        found = next((year for year in years if year.id == requested_id), None)
        if found:
            return found
    selected = get_selected_school_year()
    return selected if selected in years else (years[0] if years else None)


@multigrade_bp.route("/planificateur-multigrade", methods=["GET", "POST"])
@permission_required("classes.view", module="classes")
def planner_home():
    years = _accessible_years()
    selected_year = _select_year(years, request.values.get("year_id", type=int))
    if selected_year and not user_can_access_establishment(current_user, selected_year.establishment_id):
        abort(403)

    scoped_classes = (
        get_accessible_classes_query(current_user, selected_year.id).all()
        if selected_year else []
    )
    plan_classes_available = [
        cls for cls in scoped_classes
        if cls.is_active and (
            has_permission(current_user, "classes.create")
            or user_can_manage_class_subjects(current_user, cls)
        )
    ]
    allowed_class_ids = {cls.id for cls in scoped_classes}
    suggestion_classes = [
        cls for cls in scoped_classes
        if cls.is_active and user_can_view_grade_class(current_user, cls.id)
    ]

    if request.method == "POST":
        if not selected_year:
            flash("Aucune année scolaire accessible pour créer un plan.", "danger")
            return redirect(url_for("multigrade.planner_home"))
        if selected_year.is_closed:
            flash("Impossible de créer un plan dans une année scolaire clôturée.", "danger")
            return redirect(url_for("multigrade.planner_home", year_id=selected_year.id))

        title = (request.form.get("title") or "").strip()
        raw_date = (request.form.get("plan_date") or "").strip()
        class_ids = [int(value) for value in request.form.getlist("class_ids") if value.isdigit()]
        class_ids = list(dict.fromkeys(class_ids))
        chosen_classes = [cls for cls in plan_classes_available if cls.id in class_ids]
        try:
            plan_date = date.fromisoformat(raw_date)
        except ValueError:
            plan_date = None

        if not title or len(title) > 140:
            flash("Donnez au plan un titre de 1 à 140 caractères.", "danger")
        elif plan_date is None:
            flash("Choisissez une date valide pour le plan.", "danger")
        elif len(class_ids) < 2 or len(chosen_classes) != len(class_ids):
            flash("Sélectionnez au moins deux classes actives accessibles de la même année.", "danger")
        elif not _can_manage_classes(chosen_classes):
            abort(403)
        else:
            establishment_id = selected_year.establishment_id or chosen_classes[0].establishment_id or 1
            plan = MultigradePlan(
                establishment_id=establishment_id,
                school_year_id=selected_year.id,
                created_by_id=current_user.id,
                title=title,
                plan_date=plan_date,
            )
            db.session.add(plan)
            db.session.flush()
            for order, cls in enumerate(chosen_classes, start=1):
                db.session.add(
                    MultigradePlanClass(plan_id=plan.id, class_id=cls.id, display_order=order)
                )
            record_audit_log(
                "MULTIGRADE_PLAN_CREATE",
                f"Création du plan multigrade « {title} » pour {plan_date.isoformat()}",
                module="academics",
                establishment_id=establishment_id,
                target_type="MultigradePlan",
                target_id=plan.id,
                commit=True,
            )
            return redirect(url_for("multigrade.plan_detail", plan_id=plan.id))

    plans = []
    can_manage_plans: dict[int, bool] = {}
    if selected_year and allowed_class_ids:
        candidate_plans = (
            MultigradePlan.query.join(MultigradePlanClass)
            .filter(
                MultigradePlan.establishment_id == (selected_year.establishment_id or 1),
                MultigradePlan.school_year_id == selected_year.id,
                MultigradePlanClass.class_id.in_(allowed_class_ids),
            )
            .distinct()
            .order_by(MultigradePlan.plan_date.desc(), MultigradePlan.id.desc())
            .limit(250)
            .all()
        )
        for plan in candidate_plans:
            linked_classes = _plan_classes(plan)
            if linked_classes and all(cls.id in allowed_class_ids for cls in linked_classes):
                plans.append(plan)
                can_manage_plans[plan.id] = (
                    not selected_year.is_closed and _can_manage_classes(linked_classes)
                )

    return render_template(
        "academics/multigrade_planner.html",
        all_years=years,
        selected_year=selected_year,
        available_classes=plan_classes_available,
        plans=plans,
        can_create=bool(
            selected_year
            and not selected_year.is_closed
            and len(plan_classes_available) >= 2
            and any(_can_manage_classes(list(pair)) for pair in combinations(plan_classes_available, 2))
        ),
        can_manage_plans=can_manage_plans,
        suggestion_classes=suggestion_classes,
        can_suggest_week=len(suggestion_classes) >= 2,
        today=date.today().isoformat(),
        week_start_default=(date.today() - timedelta(days=date.today().weekday())).isoformat(),
    )


@multigrade_bp.route("/planificateur-multigrade/suggestion-semaine", methods=["POST"])
@permission_required("classes.view", module="classes")
def suggest_week():
    years = _accessible_years()
    requested_year_id = request.form.get("year_id", type=int)
    selected_year = next((year for year in years if year.id == requested_year_id), None)
    if selected_year is None:
        abort(403)
    if not user_can_access_establishment(current_user, selected_year.establishment_id):
        abort(403)

    scoped_classes = get_accessible_classes_query(current_user, selected_year.id).all()
    class_ids = list(dict.fromkeys(
        int(value) for value in request.form.getlist("class_ids") if value.isdigit()
    ))
    selected_classes = [
        academic_class for academic_class in scoped_classes
        if academic_class.id in class_ids and academic_class.is_active
    ]
    if len(class_ids) < 2 or len(selected_classes) != len(class_ids):
        abort(403)
    if any(not user_can_view_grade_class(current_user, academic_class.id) for academic_class in selected_classes):
        abort(403)

    try:
        week_start = date.fromisoformat((request.form.get("week_start") or "").strip())
    except ValueError:
        flash("Choisissez un lundi valide pour commencer la semaine.", "danger")
        return redirect(url_for("multigrade.planner_home", year_id=selected_year.id))

    subject_ids_by_class = {
        academic_class.id: {
            subject.id for subject in academic_class.subjects
            if subject.is_active and user_can_view_subject(current_user, subject)
        }
        for academic_class in selected_classes
    }
    try:
        suggestion = build_weekly_multigrade_suggestion(
            selected_classes,
            week_start,
            subject_ids_by_class,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("multigrade.planner_home", year_id=selected_year.id))

    return render_template(
        "academics/multigrade_week_suggestion.html",
        suggestion=suggestion,
        selected_year=selected_year,
    )


@multigrade_bp.route("/planificateur-multigrade/<int:plan_id>", methods=["GET", "POST"])
@permission_required("classes.view", module="classes")
def plan_detail(plan_id: int):
    plan = db.get_or_404(MultigradePlan, plan_id)
    linked_classes = _plan_classes(plan)
    if not linked_classes or any(not user_can_view_class(current_user, cls.id) for cls in linked_classes):
        abort(403)
    if not user_can_access_establishment(current_user, plan.establishment_id):
        abort(403)
    can_manage = not plan.school_year.is_closed and _can_manage_classes(linked_classes)

    if request.method == "POST":
        if not can_manage:
            abort(403)
        action = (request.form.get("action") or "").strip()
        if action == "delete_plan":
            title, year_id, establishment_id = plan.title, plan.school_year_id, plan.establishment_id
            deleted_id = plan.id
            db.session.delete(plan)
            record_audit_log(
                "MULTIGRADE_PLAN_DELETE",
                f"Suppression du plan multigrade « {title} »",
                module="academics",
                establishment_id=establishment_id,
                target_type="MultigradePlan",
                target_id=deleted_id,
                commit=True,
            )
            flash("Plan multigrade supprimé.", "success")
            return redirect(url_for("multigrade.planner_home", year_id=year_id))

        if action == "delete_session":
            session_id = request.form.get("session_id", type=int)
            slot = MultigradePlanSession.query.filter_by(id=session_id, plan_id=plan.id).first()
            if slot is None:
                abort(404)
            db.session.delete(slot)
            record_audit_log(
                "MULTIGRADE_SESSION_DELETE",
                f"Suppression d'un bloc du plan « {plan.title} »",
                module="academics",
                establishment_id=plan.establishment_id,
                target_type="MultigradePlanSession",
                target_id=session_id,
                commit=True,
            )
            flash("Bloc supprimé du plan.", "success")
            return redirect(url_for("multigrade.plan_detail", plan_id=plan.id))

        if action not in {"add_session", "update_session"}:
            abort(400)
        edited_slot = None
        if action == "update_session":
            session_id = request.form.get("session_id", type=int)
            edited_slot = MultigradePlanSession.query.filter_by(id=session_id, plan_id=plan.id).first()
            if edited_slot is None:
                abort(404)
        try:
            start_time = _parse_time(request.form.get("start_time", ""), "début")
            end_time = _parse_time(request.form.get("end_time", ""), "fin")
            if start_time >= end_time:
                raise ValueError("L'heure de fin doit être après l'heure de début.")
            for existing in plan.sessions:
                if edited_slot and existing.id == edited_slot.id:
                    continue
                if start_time < existing.end_time and end_time > existing.start_time:
                    raise ValueError(
                        f"Ce bloc chevauche déjà celui de {existing.start_time} à {existing.end_time}."
                    )

            subject = (request.form.get("subject") or "").strip()
            shared_activity = (request.form.get("shared_activity") or "").strip()
            focus_id = request.form.get("teacher_focus_class_id", type=int) or None
            teacher_activity = (request.form.get("teacher_activity") or "").strip()
            group_activities = {
                cls.id: (request.form.get(f"activity_{cls.id}") or "").strip()
                for cls in linked_classes
            }
            if not subject or len(subject) > 100:
                raise ValueError("Indiquez une matière ou un domaine (100 caractères maximum).")
            if any(len(value) > 2000 for value in [shared_activity, teacher_activity, *group_activities.values()]):
                raise ValueError("Chaque description d'activité est limitée à 2 000 caractères.")
            if focus_id and focus_id not in {cls.id for cls in linked_classes}:
                raise ValueError("Le groupe accompagné doit appartenir à ce plan.")
            if focus_id and not teacher_activity:
                raise ValueError("Décrivez l'activité guidée du groupe accompagné par l'enseignant.")
            if not shared_activity and not teacher_activity and not any(group_activities.values()):
                raise ValueError("Ajoutez au moins une activité commune, guidée ou différenciée.")
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("multigrade.plan_detail", plan_id=plan.id))

        if edited_slot is None:
            slot = MultigradePlanSession(
                plan_id=plan.id,
                display_order=max((item.display_order for item in plan.sessions), default=0) + 1,
            )
            db.session.add(slot)
            audit_action = "MULTIGRADE_SESSION_CREATE"
            audit_detail = f"Ajout du bloc {start_time}–{end_time} ({subject}) au plan « {plan.title} »"
        else:
            slot = edited_slot
            MultigradeGroupActivity.query.filter_by(session_id=slot.id).delete()
            audit_action = "MULTIGRADE_SESSION_UPDATE"
            audit_detail = f"Modification du bloc {start_time}–{end_time} ({subject}) du plan « {plan.title} »"

        slot.start_time = start_time
        slot.end_time = end_time
        slot.subject = subject
        slot.shared_activity = shared_activity or None
        slot.teacher_focus_class_id = focus_id
        slot.teacher_activity = teacher_activity or None
        db.session.flush()
        for cls in linked_classes:
            activity = group_activities[cls.id]
            if activity:
                db.session.add(
                    MultigradeGroupActivity(session_id=slot.id, class_id=cls.id, activity=activity)
                )
        record_audit_log(
            audit_action,
            audit_detail,
            module="academics",
            establishment_id=plan.establishment_id,
            target_type="MultigradePlanSession",
            target_id=slot.id,
            commit=True,
        )
        flash("Bloc ajouté au plan multigrade." if edited_slot is None else "Bloc modifié.", "success")
        return redirect(url_for("multigrade.plan_detail", plan_id=plan.id))

    return render_template(
        "academics/multigrade_plan_detail.html",
        plan=plan,
        plan_classes=linked_classes,
        can_manage=can_manage,
    )
