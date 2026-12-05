"""Tests des règles de calcul et grilles d'appréciations paramétrées par cycle."""

from decimal import Decimal

from tests.conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    CalculationPolicy,
    EducationalCycle,
    SchoolYear,
)
from yelen_notes.services.calculation_service import resolve_policy_for_class


def _policy(year_id: int, scale: str, *, class_id: int | None = None, cycle_id: int | None = None):
    return CalculationPolicy(
        school_year_id=year_id,
        class_id=class_id,
        cycle_id=cycle_id,
        general_average_scale=Decimal(scale),
    )


def test_policy_resolution_priority_is_class_then_cycle_then_year(app, configured_school):
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        cycle = EducationalCycle(
            establishment_id=academic_class.establishment_id or 1,
            name="Primaire",
        )
        db.session.add(cycle)
        db.session.flush()
        academic_class.cycle_id = cycle.id

        year_policy = CalculationPolicy.query.filter_by(
            school_year_id=academic_class.school_year_id,
            class_id=None,
            cycle_id=None,
        ).one()
        cycle_policy = _policy(academic_class.school_year_id, "15", cycle_id=cycle.id)
        class_policy = _policy(
            academic_class.school_year_id,
            "20",
            class_id=academic_class.id,
        )
        db.session.add_all([year_policy, cycle_policy, class_policy])
        db.session.commit()

        assert resolve_policy_for_class(academic_class).id == class_policy.id
        db.session.delete(class_policy)
        db.session.flush()
        assert resolve_policy_for_class(academic_class).id == cycle_policy.id
        db.session.delete(cycle_policy)
        db.session.flush()
        assert resolve_policy_for_class(academic_class).id == year_policy.id


def test_cycle_policy_can_be_created_and_deleted_over_http(app, client, configured_school):
    with app.app_context():
        year_id = configured_school["year_id"]
        year = db.session.get(SchoolYear, year_id)
        cycle = EducationalCycle(
            establishment_id=year.establishment_id or 1,
            name="Primaire",
        )
        db.session.add(cycle)
        db.session.commit()
        cycle_id = cycle.id

    login_page = client.get("/connexion", follow_redirects=True)
    token = extract_csrf_token(login_page.data)
    client.post(
        "/connexion",
        data={"username": "admin", "password": "AdminPass2026!", "csrf_token": token},
        follow_redirects=True,
    )

    page = client.get(f"/regles-et-appreciations?year_id={year_id}&cycle_id={cycle_id}")
    assert page.status_code == 200
    assert "Cycle Primaire" in page.data.decode("utf-8")
    token = extract_csrf_token(page.data)
    response = client.post(
        "/regles-et-appreciations",
        data={
            "csrf_token": token,
            "year_id": str(year_id),
            "class_id": "",
            "cycle_id": str(cycle_id),
            "general_average_scale": "20",
            "decimal_places": "2",
            "rounding_mode": "ROUND_HALF_UP",
            "absence_policy": "ZERO",
            "tie_breaking_mode": "COMPETITION",
            "annual_average_mode": "SIMPLE",
            "annual_require_all_periods": "1",
            "scale_min[]": ["0", "10"],
            "scale_max[]": ["10", "20"],
            "scale_label[]": ["À renforcer", "Acquis"],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        policy = CalculationPolicy.query.filter_by(
            school_year_id=year_id,
            class_id=None,
            cycle_id=cycle_id,
        ).one()
        assert policy.general_average_scale == Decimal("20.00")
        assert [item.appreciation for item in policy.scale_items] == ["À renforcer", "Acquis"]

    token = extract_csrf_token(response.data)
    response = client.post(
        "/regles-et-appreciations",
        data={
            "csrf_token": token,
            "year_id": str(year_id),
            "class_id": "",
            "cycle_id": str(cycle_id),
            "action": "delete_override",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        assert CalculationPolicy.query.filter_by(
            school_year_id=year_id,
            class_id=None,
            cycle_id=cycle_id,
        ).first() is None
