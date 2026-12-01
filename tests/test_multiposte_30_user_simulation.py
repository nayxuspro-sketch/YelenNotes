"""Simulation HTTP de 30 utilisateurs actifs en multiposte (notes + paiements).

Lancer avec : .venv/bin/pytest -q -s tests/test_multiposte_30_user_simulation.py
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import json
import statistics
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from http.cookiejar import CookieJar

from waitress import create_server

from conftest import extract_csrf_token
from yelen_notes.extensions import db
from yelen_notes.models import (
    AcademicClass,
    EvaluationPeriod,
    FeeSchedule,
    FinanceCategory,
    Grade,
    GradeHistory,
    ROLE_ADMIN,
    StudentPayment,
    StudentPaymentReceipt,
    Subject,
    User,
)
from yelen_notes.services.finance_service import record_student_payment
from yelen_notes.services.student_service import create_and_enroll_student


PASSWORD = "LoadTest2026!"
USER_COUNT = 30


def _request(opener, url, *, data=None, headers=None, timeout=90):
    request = Request(url, data=data, headers=headers or {})
    try:
        response = opener.open(request, timeout=timeout)
        body = response.read()
        return response.status, response.geturl(), body
    except HTTPError as exc:
        return exc.code, exc.geturl(), exc.read()


def _percentile95(values):
    ordered = sorted(values)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def test_simulate_30_users_entering_grades_and_payments(
    app, configured_school, network_license
):
    """Exerce l'application réelle derrière Waitress (6 threads) avec 30 sessions HTTP."""
    with app.app_context():
        academic_class = db.session.get(AcademicClass, configured_school["cm2_id"])
        period = db.session.get(EvaluationPeriod, configured_school["t1_id"])
        subject = db.session.get(Subject, configured_school["s_lec_id"])
        users = []
        enrollments = []
        for index in range(USER_COUNT):
            user = User(
                username=f"load_user_{index + 1:02d}",
                full_name=f"Agent simulation {index + 1:02d}",
                role=ROLE_ADMIN,
                is_active=True,
            )
            user.set_password(PASSWORD)
            users.append(user)
        db.session.add_all(users)
        db.session.flush()

        tuition_category = FinanceCategory(
            establishment_id=1, name="Simulation scolarité", is_schooling=True
        )
        extra_category = FinanceCategory(
            establishment_id=1, name="Simulation frais complémentaires", is_schooling=False
        )
        db.session.add_all([tuition_category, extra_category])
        db.session.flush()
        tuition_schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=academic_class.school_year_id,
            category_id=tuition_category.id,
            name="Scolarité simulation",
            academic_level=academic_class.level_label,
            amount_due=Decimal("500.00"),
        )
        extra_schedule = FeeSchedule(
            establishment_id=1,
            school_year_id=academic_class.school_year_id,
            category_id=extra_category.id,
            name="Paiement simulation",
            academic_level=academic_class.level_label,
            amount_due=Decimal("1000.00"),
        )
        db.session.add_all([tuition_schedule, extra_schedule])
        db.session.flush()

        admin_id = db.session.query(User.id).filter_by(username="admin").scalar()
        for index in range(USER_COUNT):
            enrollment = create_and_enroll_student(
                academic_class=academic_class,
                last_name=f"CHARGE{index + 1:02d}",
                first_names="Eleve Test",
                sex="F" if index % 2 == 0 else "M",
                birth_date=date(2015, 1, (index % 28) + 1),
                commit=False,
            )
            enrollments.append(enrollment)
        db.session.flush()
        for enrollment in enrollments:
            record_student_payment(
                enrollment=enrollment,
                schedule=tuition_schedule,
                amount=Decimal("500.00"),
                payment_date=date.today(),
                due_date=None,
                recorded_by_id=admin_id,
            )
        db.session.commit()

        payloads = [
            {
                "username": user.username,
                "enrollment_id": enrollment.id,
                "user_id": user.id,
            }
            for user, enrollment in zip(users, enrollments)
        ]
        period_id = period.id
        subject_id = subject.id
        extra_schedule_id = extra_schedule.id
        class_id = academic_class.id

    server = create_server(app, host="127.0.0.1", port=0, threads=6)
    server_thread = threading.Thread(target=server.run, name="load-test-waitress", daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{server.effective_port}"
    sessions = []
    timings = {"note": [], "payment": []}
    outcomes = {"note": [], "payment": []}
    errors = []
    start_barrier = threading.Barrier(USER_COUNT)
    finish_barrier = threading.Barrier(USER_COUNT)

    try:
        # Pré-authentifie 30 comptes indépendants et récupère les jetons CSRF hors mesure.
        for payload in payloads:
            opener = build_opener(HTTPCookieProcessor(CookieJar()))
            login_page_status, _, login_html = _request(opener, f"{base_url}/connexion")
            assert login_page_status == 200
            login_token = extract_csrf_token(login_html)
            login_data = urlencode(
                {
                    "username": payload["username"],
                    "password": PASSWORD,
                    "csrf_token": login_token,
                }
            ).encode()
            login_status, login_url, _ = _request(
                opener,
                f"{base_url}/connexion",
                data=login_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            assert login_status == 200 and "/connexion" not in login_url

            grade_url = (
                f"{base_url}/notes?"
                + urlencode({"class_id": class_id, "period_id": period_id, "subject_id": subject_id})
            )
            grade_status, _, grade_html = _request(opener, grade_url)
            assert grade_status == 200
            grade_token = extract_csrf_token(grade_html)
            payment_url = (
                f"{base_url}/comptabilite/paiement?"
                + urlencode(
                    {
                        "enrollment_id": payload["enrollment_id"],
                        "schedule_id": extra_schedule_id,
                    }
                )
            )
            payment_status, _, payment_html = _request(opener, payment_url)
            assert payment_status == 200
            payment_token = extract_csrf_token(payment_html)
            sessions.append((opener, payload, grade_token, payment_token))

        def submit(index, operation):
            opener, payload, grade_token, payment_token = sessions[index]
            started = time.perf_counter()
            try:
                if operation == "note":
                    body = json.dumps(
                        {
                            "enrollment_id": payload["enrollment_id"],
                            "period_id": period_id,
                            "subject_id": subject_id,
                            "value": "7.5",
                            "version": 0,
                        }
                    ).encode()
                    status, _, response_body = _request(
                        opener,
                        f"{base_url}/notes/api/cellule",
                        data=body,
                        headers={"Content-Type": "application/json", "X-CSRFToken": grade_token},
                    )
                    result = status == 200 and json.loads(response_body).get("ok") is True
                else:
                    body = urlencode(
                        {
                            "csrf_token": payment_token,
                            "enrollment_id": payload["enrollment_id"],
                            "payment_date": date.today().isoformat(),
                            "payment_method": "Espèces",
                            "fee_schedule_ids": str(extra_schedule_id),
                            f"payment_amount_{extra_schedule_id}": "1000.00",
                        }
                    ).encode()
                    status, final_url, _ = _request(
                        opener,
                        f"{base_url}/comptabilite/paiement",
                        data=body,
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    result = status == 200 and "/comptabilite/recu/" in final_url
                elapsed = time.perf_counter() - started
                timings[operation].append(elapsed)
                outcomes[operation].append(result)
                if not result:
                    errors.append(
                        f"utilisateur {payload['username']} — {operation}: HTTP {status}"
                    )
            except Exception as exc:  # diagnostics of the concurrent workload
                elapsed = time.perf_counter() - started
                timings[operation].append(elapsed)
                outcomes[operation].append(False)
                errors.append(f"utilisateur {payload['username']} — {operation}: {exc!r}")

        def worker(index):
            first_operation = "note" if index % 2 == 0 else "payment"
            second_operation = "payment" if first_operation == "note" else "note"
            start_barrier.wait(timeout=90)
            submit(index, first_operation)
            finish_barrier.wait(timeout=90)
            submit(index, second_operation)

        with ThreadPoolExecutor(max_workers=USER_COUNT) as executor:
            futures = [executor.submit(worker, index) for index in range(USER_COUNT)]
            for future in futures:
                future.result(timeout=180)
    finally:
        server.close()
        server_thread.join(timeout=15)

    with app.app_context():
        assert Grade.query.filter(Grade.enrollment_id.in_([e["enrollment_id"] for e in payloads])).count() == USER_COUNT
        assert GradeHistory.query.filter(GradeHistory.enrollment_id.in_([e["enrollment_id"] for e in payloads])).count() == USER_COUNT
        assert StudentPayment.query.filter(StudentPayment.fee_schedule_id == extra_schedule_id).count() == USER_COUNT
        assert StudentPaymentReceipt.query.filter(
            StudentPaymentReceipt.enrollment_id.in_([e["enrollment_id"] for e in payloads])
        ).count() == USER_COUNT * 2

    summary = {}
    for operation in ("note", "payment"):
        operation_times = timings[operation]
        summary[operation] = {
            "réussites": sum(outcomes[operation]),
            "total": len(outcomes[operation]),
            "médiane_s": round(statistics.median(operation_times), 3),
            "p95_s": round(_percentile95(operation_times), 3),
            "max_s": round(max(operation_times), 3),
        }
    print(f"\nSimulation 30 utilisateurs, Waitress 6 threads : {summary}")
    assert not errors, "Échecs pendant la simulation : " + "; ".join(errors[:10])
    assert all(summary[k]["réussites"] == USER_COUNT for k in summary)
