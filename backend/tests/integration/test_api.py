import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import entities as m
from scripts.seed_data import DEV_PASSWORD, seed_id

pytestmark = pytest.mark.integration
PREFIX = "/api/v1"


def login(client, username, password):
    return client.post(f"{PREFIX}/auth/login", json={"username": username, "password": password})


def context():
    return {
        "company_id": str(seed_id("company")),
        "employee_id": str(seed_id("employee")),
        "assessment_id": str(seed_id("assessment")),
        "financial_period_id": str(seed_id("financial")),
        "as_of_date": "2026-12-01",
    }


def generate_request(client, auth):
    payload = context()
    version = client.post(f"{PREFIX}/recommendations/input-version", headers=auth, json=payload)
    assert version.status_code == 200, version.text
    return payload | version.json()


def generate(client, auth, key="generate-test"):
    payload = generate_request(client, auth)
    response = client.post(
        f"{PREFIX}/recommendations/generate",
        headers=auth | {"Idempotency-Key": key},
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def employee_payload():
    return {
        "company_id": str(seed_id("company")),
        "employee_code": "NEW-001",
        "name": "Test employee",
        "department": "Test department",
        "job_position_id": str(seed_id("position")),
        "job_level_id": str(seed_id("level")),
        "salary_grade_id": str(seed_id("grade")),
        "location_id": str(seed_id("location")),
        "employment_status": "PERMANENT",
        "join_date": "2024-01-01",
        "weekly_hours": "40",
        "experience": "5",
    }


def test_company_crud_and_version(client, auth, token):
    superadmin_auth = {"Authorization": f"Bearer {token('ecis-dev-superadmin')}"}
    response = client.post(
        f"{PREFIX}/companies",
        headers=superadmin_auth,
        json={
            "name": "API test company",
            "industry": "TEST",
            "employee_count": 0,
            "company_size": "SMALL",
            "admin_user_id": str(seed_id("admin")),
        },
    )
    assert response.status_code == 201, response.text
    company = response.json()
    assert client.get(f"{PREFIX}/auth/me", headers=superadmin_auth).json()["memberships"] == []
    selected_admin = client.get(f"{PREFIX}/auth/me", headers=auth).json()["memberships"]
    assert any(
        item["company_id"] == company["id"] and item["role"] == "ADMIN" for item in selected_admin
    )
    path = f"{PREFIX}/companies/{company['id']}"
    assert client.get(path, headers=auth).status_code == 200
    assert (
        client.patch(path, headers=auth, json={"version": 1, "employee_count": 10}).status_code
        == 200
    )
    assert (
        client.patch(path, headers=auth, json={"version": 1, "employee_count": 11}).status_code
        == 409
    )
    assert client.get(path, headers=auth).json()["employee_count"] == 10
    assert client.patch(path, headers=auth, json={"version": 2, "name": None}).status_code == 422
    listing = client.get(f"{PREFIX}/companies?limit=1", headers=auth)
    assert listing.json()["limit"] == 1
    assert len(listing.json()["items"]) == 1


def test_employee_crud_duplicate_and_tenant_reference(client, auth):
    payload = employee_payload()
    created = client.post(f"{PREFIX}/employees", headers=auth, json=payload)
    assert created.status_code == 201, created.text
    assert client.post(f"{PREFIX}/employees", headers=auth, json=payload).status_code == 409
    bad = payload | {"employee_code": "BAD-TENANT", "location_id": str(seed_id("other-location"))}
    assert client.post(f"{PREFIX}/employees", headers=auth, json=bad).status_code == 422
    path = f"{PREFIX}/employees/{created.json()['id']}"
    assert client.get(path, headers=auth).status_code == 200
    assert (
        client.patch(path, headers=auth, json={"version": 1, "department": "Changed"}).status_code
        == 200
    )
    assert (
        client.patch(path, headers=auth, json={"version": 1, "department": "Stale"}).status_code
        == 409
    )
    assert (
        client.patch(path, headers=auth, json={"version": 2, "location_id": None}).status_code
        == 422
    )


def test_financial_metrics_and_history(client, auth):
    company_id = seed_id("company")
    metrics = client.get(
        f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2026-12-01", headers=auth
    )
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["annualized_payroll"] == "7200000000.00"
    assert metrics.json()["payroll_to_revenue_ratio"] == "28.800"
    response = client.post(
        f"{PREFIX}/companies/{company_id}/financials",
        headers=auth,
        json={
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
            "annual_revenue": "0",
            "annual_net_profit": "-100",
            "monthly_payroll": "100",
            "annual_payroll_budget": "0",
            "operating_cost": "100",
        },
    )
    assert response.status_code == 201, response.text
    zero = client.get(
        f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2027-01-01", headers=auth
    ).json()
    assert zero["net_profit_margin"] is None
    assert zero["remaining_payroll_budget"] == "-1200.00"
    history = client.get(f"{PREFIX}/companies/{company_id}/financials", headers=auth).json()
    assert history["total"] == 2
    financial_id = response.json()["id"]
    updated = client.patch(
        f"{PREFIX}/companies/{company_id}/financials/{financial_id}",
        headers=auth,
        json={"annual_revenue": "200.00"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["annual_revenue"] == "200.00"
    deleted = client.delete(
        f"{PREFIX}/companies/{company_id}/financials/{financial_id}", headers=auth
    )
    assert deleted.status_code == 204
    assert (
        client.get(f"{PREFIX}/companies/{company_id}/financials", headers=auth).json()["total"] == 1
    )
    assert (
        client.get(
            f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2027-01-01", headers=auth
        ).status_code
        == 404
    )


def test_compensation_policy_edit_and_delete(client, auth):
    company_id = seed_id("company")
    created = client.post(
        f"{PREFIX}/companies/{company_id}/compensation-policies",
        headers=auth,
        json={
            "lower_percentile": "25",
            "upper_percentile": "75",
            "review_cycle": "Annual",
            "rule_version": "API-POLICY-EDIT",
            "effective_start": "2027-01-01",
        },
    )
    assert created.status_code == 201, created.text
    policy_id = created.json()["id"]
    path = f"{PREFIX}/companies/{company_id}/compensation-policies/{policy_id}"

    updated = client.patch(path, headers=auth, json={"upper_percentile": "80"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["upper_percentile"] == "80"

    deleted = client.delete(path, headers=auth)
    assert deleted.status_code == 204
    policies = client.get(
        f"{PREFIX}/companies/{company_id}/compensation-policies", headers=auth
    ).json()
    assert all(policy["id"] != policy_id for policy in policies["items"])


def test_edit_and_delete_company_and_employee_history(client, auth):
    company_id = seed_id("company")
    location = client.post(
        f"{PREFIX}/companies/{company_id}/locations",
        headers=auth,
        json={
            "province_id": str(seed_id("province")),
            "city_id": str(seed_id("city")),
            "name": "Editable office",
            "work_mode": "HYBRID",
        },
    )
    assert location.status_code == 201, location.text
    location_id = location.json()["id"]
    location_path = f"{PREFIX}/companies/{company_id}/locations/{location_id}"
    assert client.patch(location_path, headers=auth, json={"name": "Updated office"}).status_code == 200
    assert client.delete(location_path, headers=auth).status_code == 204

    grade = client.post(
        f"{PREFIX}/companies/{company_id}/salary-grades",
        headers=auth,
        json={
            "code": "API-GRADE-EDIT",
            "job_position_id": str(seed_id("position")),
            "job_level_id": str(seed_id("level")),
            "minimum": "7000000",
            "midpoint": "9000000",
            "maximum": "11000000",
            "effective_start": "2027-01-01",
        },
    )
    assert grade.status_code == 201, grade.text
    grade_path = (
        f"{PREFIX}/companies/{company_id}/salary-grades/{grade.json()['id']}"
    )
    assert (
        client.patch(grade_path, headers=auth, json={"minimum": "8000000"}).status_code
        == 200
    )
    assert client.delete(grade_path, headers=auth).status_code == 204

    weight = client.post(
        f"{PREFIX}/companies/{company_id}/scoring-weights",
        headers=auth,
        json={
            "job_position_id": str(seed_id("position")),
            "weight_version": "API-WEIGHT-EDIT",
            "rubric_version": "API-RUBRIC-EDIT",
            "performance": "30",
            "competency": "25",
            "responsibility": "20",
            "experience": "15",
            "contribution": "10",
            "effective_start": "2027-01-01",
        },
    )
    assert weight.status_code == 201, weight.text
    weight_path = (
        f"{PREFIX}/companies/{company_id}/scoring-weights/{weight.json()['id']}"
    )
    updated_weight = client.patch(
        weight_path,
        headers=auth,
        json={"performance": "35", "contribution": "5"},
    )
    assert updated_weight.status_code == 200, updated_weight.text
    assert client.delete(weight_path, headers=auth).status_code == 204

    employee_id = seed_id("employee")
    assessment = client.post(
        f"{PREFIX}/employees/{employee_id}/assessments",
        headers=auth,
        json={
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
            "performance": "80",
            "competency": "80",
            "responsibility": "80",
            "experience": "80",
            "contribution": "80",
            "rubric_version": "API-ASSESSMENT-EDIT",
            "evidence": "Assessment evidence",
        },
    )
    assert assessment.status_code == 201, assessment.text
    assessment_path = (
        f"{PREFIX}/employees/{employee_id}/assessments/{assessment.json()['id']}"
    )
    assert (
        client.patch(assessment_path, headers=auth, json={"performance": "90"}).status_code
        == 200
    )
    assert client.delete(assessment_path, headers=auth).status_code == 204

    salary = client.post(
        f"{PREFIX}/employees/{employee_id}/salaries",
        headers=auth,
        json={
            "effective_date": "2027-01-01",
            "basic_salary": "8000000",
        },
    )
    assert salary.status_code == 201, salary.text
    salary_path = f"{PREFIX}/employees/{employee_id}/salaries/{salary.json()['id']}"
    assert (
        client.patch(salary_path, headers=auth, json={"basic_salary": "8500000"}).status_code
        == 200
    )
    assert client.delete(salary_path, headers=auth).status_code == 204


def test_local_login(client):
    response = login(client, "ecis-dev-admin", DEV_PASSWORD)
    assert response.status_code == 200, response.text
    tokens = response.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] > 0
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    me = client.get(f"{PREFIX}/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "ecis-dev-admin"
    for username, password in (
        ("ecis-dev-admin", "wrong-password"),
        ("unknown", DEV_PASSWORD),
    ):
        denied = login(client, username, password)
        assert denied.status_code == 401
        assert denied.json()["code"] == "INVALID_CREDENTIALS"
    assert login(client, "ecis-dev-admin", "").status_code == 422


def test_manage_account_cli_create_reset_and_duplicate(client, db, database_url, monkeypatch):
    from app.core.config import Settings
    from scripts import manage_account
    from tests.conftest import TEST_JWT_SECRET

    settings = Settings(_env_file=None, database_url=database_url, auth_jwt_secret=TEST_JWT_SECRET)
    monkeypatch.setattr(manage_account, "get_settings", lambda: settings)

    def run(password, *args):
        answers = iter((password, password))
        monkeypatch.setattr(manage_account.getpass, "getpass", lambda prompt: next(answers))
        monkeypatch.setattr(sys, "argv", ["manage_account.py", *args])
        manage_account.main()

    run("initial-admin-password", "--username", "ops-admin", "--platform-admin")
    signed_in = login(client, "ops-admin", "initial-admin-password")
    assert signed_in.status_code == 200, signed_in.text
    me = client.get(
        f"{PREFIX}/auth/me", headers={"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    )
    assert me.json()["user"]["username"] == "ops-admin"
    assert me.json()["user"]["is_platform_admin"] is True

    with pytest.raises(SystemExit):
        run("another-password", "--username", "ops-admin")

    run("updated-admin-password", "--username", "ops-admin", "--reset-password")
    assert login(client, "ops-admin", "initial-admin-password").status_code == 401
    assert login(client, "ops-admin", "updated-admin-password").status_code == 200


def test_authorization_and_cross_company(client, auth, token):
    hr = {"Authorization": f"Bearer {token('ecis-dev-hr')}"}
    viewer = {"Authorization": f"Bearer {token('ecis-dev-stakeholder')}"}
    assert client.get(f"{PREFIX}/employees?company_id={seed_id('company')}").status_code == 401
    assert (
        client.get(f"{PREFIX}/companies/{seed_id('other-company')}", headers=hr).status_code == 404
    )
    assert (
        client.get(
            f"{PREFIX}/employees?company_id={seed_id('other-company')}", headers=hr
        ).status_code
        == 404
    )
    assert (
        client.post(f"{PREFIX}/employees", headers=viewer, json=employee_payload()).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/master/job-levels", headers=hr, json={"code": "X", "name": "X"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/companies",
            headers=hr,
            json={
                "name": "X",
                "industry": "X",
                "employee_count": 0,
                "company_size": "SMALL",
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"{PREFIX}/auth/me", headers={"Authorization": f"Bearer {token('unmapped')}"}
        ).status_code
        == 403
    )
    invalid = client.get(f"{PREFIX}/auth/me", headers={"Authorization": "Bearer invalid"})
    assert invalid.status_code == 401
    assert set(invalid.json()) == {"code", "message", "field_errors", "request_id"}


def test_history_assessments_and_salary(client, auth):
    employee_id = seed_id("employee")
    assessment = {
        "period_start": "2026-12-01",
        "period_end": "2026-12-31",
        "performance": "90",
        "competency": "80",
        "responsibility": "80",
        "experience": "70",
        "contribution": "85",
        "rubric_version": "NEXT",
        "evidence": "Test only",
    }
    path = f"{PREFIX}/employees/{employee_id}"
    assert client.post(f"{path}/assessments", headers=auth, json=assessment).status_code == 201
    assert (
        client.post(
            f"{path}/assessments", headers=auth, json=assessment | {"performance": 101}
        ).status_code
        == 422
    )
    del assessment["performance"]
    assert client.post(f"{path}/assessments", headers=auth, json=assessment).status_code == 422
    assert (
        client.post(
            f"{path}/salaries",
            headers=auth,
            json={
                "effective_date": "2027-01-01",
                "basic_salary": "0",
            },
        ).status_code
        == 201
    )
    assert client.get(f"{path}/assessments", headers=auth).json()["total"] == 2
    assert client.get(f"{path}/salaries", headers=auth).json()["total"] == 2


def test_generation_idempotency_and_stale_input(client, auth):
    payload = generate_request(client, auth)
    headers = auth | {"Idempotency-Key": "stable-key"}
    path = f"{PREFIX}/recommendations/generate"
    first = client.post(path, headers=headers, json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "INSUFFICIENT_DATA"
    assert first.json()["recommended_salary"] is None
    assert client.post(path, headers=headers, json=payload).json() == first.json()
    assert (
        client.post(path, headers=headers, json=payload | {"as_of_date": "2026-12-02"}).status_code
        == 409
    )
    client.patch(
        f"{PREFIX}/employees/{seed_id('employee')}",
        headers=auth,
        json={"version": 1, "department": "Changed"},
    )
    assert (
        client.post(path, headers=auth | {"Idempotency-Key": "new-key"}, json=payload).status_code
        == 409
    )
    assert client.post(path, headers=headers, json=payload).json() == first.json()


def test_simulation_is_delta_and_has_no_salary_write(client, auth, db):
    recommendation = generate(client, auth)
    response = client.post(
        f"{PREFIX}/recommendations/simulate",
        headers=auth,
        json={
            "recommendation_id": recommendation["id"],
            "proposed_basic_salary": "8500000",
            "effective_date": "2026-12-01",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["monthly_salary_delta"] == "1000000.00"
    assert response.json()["projected_annual_payroll"] == "7212000000.00"
    assert response.json()["projected_remaining_budget"] == "788000000.00"
    assert response.json()["data_basis"] == "RECOMMENDATION_SNAPSHOT"
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(m.EmployeeSalary)) == 1
        assert str(session.get(m.EmployeeSalary, seed_id("salary")).basic_salary) == "7500000.00"


def test_snapshot_finalization_and_audit(client, auth, db):
    recommendation = generate(client, auth)
    path = f"{PREFIX}/recommendations/{recommendation['id']}"
    headers = auth | {"Idempotency-Key": "save-key"}
    saved = client.post(f"{path}/save", headers=headers, json={"version": 1})
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved_at"] and saved.json()["version"] == 2
    assert client.post(f"{path}/save", headers=headers, json={"version": 1}).json() == saved.json()
    assert (
        client.post(
            f"{path}/save", headers=auth | {"Idempotency-Key": "another"}, json={"version": 2}
        ).status_code
        == 409
    )
    client.patch(
        f"{PREFIX}/companies/{seed_id('company')}",
        headers=auth,
        json={"version": 1, "name": "Changed"},
    )
    assert client.get(path, headers=auth).json() == saved.json()
    with Session(db) as session:
        session.execute(
            text("UPDATE salary_recommendations SET output = '{}'::jsonb WHERE id = :id"),
            {"id": recommendation["id"]},
        )
        session.commit()
    audits = client.get(f"{PREFIX}/companies/{seed_id('company')}/audit-logs", headers=auth).json()[
        "items"
    ]
    assert any(row["action"] == "recommendation.save" for row in audits)
    assert all("7500000" not in str(row["change_metadata"]) for row in audits)
    assert all(row["request_id"] and row["actor_id"] for row in audits)


def test_generate_rejects_foreign_financial(client, auth):
    payload = context() | {"financial_period_id": str(uuid4())}
    result = client.post(f"{PREFIX}/recommendations/input-version", headers=auth, json=payload)
    assert result.status_code == 422


def test_generate_grade_midpoint_without_assessment(client, auth):
    payload = {key: value for key, value in context().items() if key != "assessment_id"}
    payload["placement_basis"] = "GRADE_MIDPOINT"
    version = client.post(f"{PREFIX}/recommendations/input-version", headers=auth, json=payload)
    assert version.status_code == 200, version.text
    payload |= version.json()

    result = client.post(
        f"{PREFIX}/recommendations/generate",
        headers=auth | {"Idempotency-Key": "grade-midpoint-generate"},
        json=payload,
    )

    assert result.status_code == 201, result.text
    output = result.json()
    assert output["placement_basis"] == "GRADE_MIDPOINT"
    assert output["score"] is None
    assert output["weight_version"] is None
    assert "SCORING_WEIGHTS_MISSING" not in output["warnings"]


def test_concurrent_idempotency(client, auth, db):
    payload = generate_request(client, auth)
    headers = auth | {"Idempotency-Key": "concurrent"}

    def request():
        return client.post(f"{PREFIX}/recommendations/generate", headers=headers, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: request(), range(2)))
    assert all(row.status_code in {201, 409} for row in responses)
    replay = request()
    assert replay.status_code == 201, replay.text
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(m.SalaryRecommendation)) == 1


def test_invalid_weights_and_master_synthetic_verification(client, auth, token):
    superadmin = {"Authorization": f"Bearer {token('ecis-dev-superadmin')}"}
    response = client.post(
        f"{PREFIX}/companies/{seed_id('company')}/scoring-weights",
        headers=auth,
        json={
            "job_position_id": str(seed_id("position")),
            "weight_version": "invalid",
            "rubric_version": "X",
            "performance": 30,
            "competency": 25,
            "responsibility": 20,
            "experience": 15,
            "contribution": 9,
            "effective_start": "2027-01-01",
        },
    )
    assert response.status_code == 422
    response = client.post(
        f"{PREFIX}/master/minimum-wages",
        headers=superadmin,
        json={
            "region_id": str(seed_id("city")),
            "type": "UMK",
            "amount": "1",
            "year": 2027,
            "effective_start": "2027-01-01",
            "source_url": "https://example.invalid/dummy",
            "source_version": "dummy",
            "synthetic": True,
            "verification_status": "VERIFIED",
        },
    )
    assert response.status_code == 422


def test_minimum_wage_edit_and_delete(client, token):
    superadmin = {"Authorization": f"Bearer {token('ecis-dev-superadmin')}"}
    path = f"{PREFIX}/master/minimum-wages/{seed_id('wage')}"
    updated = client.patch(path, headers=superadmin, json={"amount": "3500000.00"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["amount"] == "3500000.00"
    assert client.delete(path, headers=superadmin).status_code == 204


def test_role_capability_matrix_and_stakeholder_decisions(client, auth, token):
    company_id = seed_id("company")
    hr = {"Authorization": f"Bearer {token('ecis-dev-hr')}"}
    viewer = {"Authorization": f"Bearer {token('ecis-dev-stakeholder')}"}
    payload = generate_request(client, auth)
    recommendation = generate(client, auth, key="matrix-generate")

    assert (
        client.post(
            f"{PREFIX}/recommendations/input-version", headers=viewer, json=context()
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/recommendations/generate",
            headers=viewer | {"Idempotency-Key": "v"},
            json=payload,
        ).status_code
        == 403
    )
    simulated = client.post(
        f"{PREFIX}/recommendations/simulate",
        headers=viewer,
        json={
            "recommendation_id": recommendation["id"],
            "proposed_basic_salary": "8500000",
            "effective_date": "2026-12-01",
        },
    )
    assert simulated.status_code == 200, simulated.text
    saved = client.post(
        f"{PREFIX}/recommendations/{recommendation['id']}/save",
        headers=viewer | {"Idempotency-Key": "viewer-save"},
        json={"version": 1},
    )
    assert saved.status_code == 200, saved.text
    assert (
        client.get(f"{PREFIX}/recommendations?company_id={company_id}", headers=viewer).json()[
            "total"
        ]
        == 1
    )
    assert (
        client.get(
            f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2026-12-01", headers=viewer
        ).status_code
        == 200
    )
    assert client.get(f"{PREFIX}/master/regions", headers=viewer).status_code == 200
    assert (
        client.get(f"{PREFIX}/companies/{company_id}/audit-logs", headers=viewer).status_code == 403
    )
    assert (
        client.get(f"{PREFIX}/companies/{company_id}/memberships", headers=viewer).status_code
        == 403
    )
    assert (
        client.patch(
            f"{PREFIX}/companies/{company_id}",
            headers=viewer,
            json={
                "version": 1,
                "name": "Viewer cannot edit",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/financials",
            headers=viewer,
            json={
                "period_start": "2027-01-01",
                "period_end": "2027-12-31",
                "annual_revenue": "1000",
                "annual_net_profit": "100",
                "monthly_payroll": "10",
                "annual_payroll_budget": "100",
                "operating_cost": "0",
            },
        ).status_code
        == 403
    )

    assert client.get(f"{PREFIX}/companies/{company_id}/audit-logs", headers=hr).status_code == 403
    assert client.get(f"{PREFIX}/companies/{company_id}/memberships", headers=hr).status_code == 403
    assert (
        client.post(
            f"{PREFIX}/users",
            headers=hr,
            json={
                "username": "hr-cannot-provision",
                "password": "long-enough-password",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/compensation-policies",
            headers=hr,
            json={
                "lower_percentile": 25,
                "upper_percentile": 75,
                "review_cycle": "Annual",
                "rule_version": "X",
                "effective_start": "2027-01-01",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/salary-grades",
            headers=hr,
            json={
                "code": "HR-NO",
                "job_position_id": str(seed_id("position")),
                "job_level_id": str(seed_id("level")),
                "minimum": "1000",
                "midpoint": "2000",
                "maximum": "3000",
                "effective_start": "2027-01-01",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/scoring-weights",
            headers=hr,
            json={
                "job_position_id": str(seed_id("position")),
                "weight_version": "HR-NO",
                "rubric_version": "X",
                "performance": 30,
                "competency": 25,
                "responsibility": 20,
                "experience": 15,
                "contribution": 10,
                "effective_start": "2027-01-01",
            },
        ).status_code
        == 403
    )
    location = client.post(
        f"{PREFIX}/companies/{company_id}/locations",
        headers=hr,
        json={
            "province_id": str(seed_id("province")),
            "city_id": str(seed_id("city")),
            "name": "HR office",
            "work_mode": "HYBRID",
        },
    )
    assert location.status_code == 201, location.text
    assert (
        client.patch(
            f"{PREFIX}/companies/{company_id}",
            headers=hr,
            json={
                "version": 1,
                "name": "HR renamed",
            },
        ).status_code
        == 200
    )
    assert (
        client.get(f"{PREFIX}/companies/{company_id}/audit-logs", headers=auth).status_code == 200
    )
    assert (
        client.get(f"{PREFIX}/companies/{company_id}/memberships", headers=auth).status_code == 200
    )


def test_company_admin_cannot_write_global_master_data(client, auth):
    response = client.post(
        f"{PREFIX}/master/job-levels",
        headers=auth,
        json={"code": "COMPANY-ONLY-LEVEL", "name": "Company only level"},
    )
    assert response.status_code == 403


def test_user_membership_lifecycle_and_self_protection(client, auth):
    company_id = seed_id("company")
    self_demotion = client.patch(
        f"{PREFIX}/companies/{company_id}/memberships/{seed_id('membership-ADMIN')}",
        headers=auth,
        json={"version": 1, "role": "HR", "active": True},
    )
    assert self_demotion.status_code == 409
    assert (
        client.patch(
            f"{PREFIX}/users/{seed_id('admin')}", headers=auth, json={"active": False}
        ).status_code
        == 409
    )

    password = "lifecycle-password"
    created = client.post(
        f"{PREFIX}/users",
        headers=auth,
        json={"username": "lifecycle-user", "password": password},
    )
    assert created.status_code == 201, created.text
    user = created.json()
    assert user["username"] == "lifecycle-user"
    assert user["active"] is True and user["is_platform_admin"] is False
    duplicate = client.post(
        f"{PREFIX}/users",
        headers=auth,
        json={"username": "lifecycle-user", "password": password},
    )
    assert duplicate.status_code == 409
    tokens = login(client, "lifecycle-user", password)
    assert tokens.status_code == 200, tokens.text
    new_auth = {"Authorization": f"Bearer {tokens.json()['access_token']}"}
    assert client.get(f"{PREFIX}/auth/me", headers=new_auth).json()["memberships"] == []
    assert client.get(f"{PREFIX}/companies", headers=new_auth).json()["total"] == 0
    assert client.get(f"{PREFIX}/companies/{company_id}", headers=new_auth).status_code == 404

    missing_user = client.post(
        f"{PREFIX}/companies/{company_id}/memberships",
        headers=auth,
        json={
            "user_id": str(uuid4()),
            "role": "HR",
        },
    )
    assert missing_user.status_code == 422
    membership = client.post(
        f"{PREFIX}/companies/{company_id}/memberships",
        headers=auth,
        json={
            "user_id": user["id"],
            "role": "HR",
        },
    )
    assert membership.status_code == 201, membership.text
    membership_id = membership.json()["id"]
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/memberships",
            headers=auth,
            json={
                "user_id": user["id"],
                "role": "HR",
            },
        ).status_code
        == 409
    )
    assert client.get(f"{PREFIX}/companies/{company_id}", headers=new_auth).status_code == 200
    deactivated = client.patch(
        f"{PREFIX}/companies/{company_id}/memberships/{membership_id}",
        headers=auth,
        json={"version": 1, "role": "HR", "active": False},
    )
    assert deactivated.status_code == 200 and deactivated.json()["version"] == 2
    assert client.get(f"{PREFIX}/companies/{company_id}", headers=new_auth).status_code == 404
    assert (
        client.patch(
            f"{PREFIX}/companies/{company_id}/memberships/{membership_id}",
            headers=auth,
            json={"version": 1, "role": "HR", "active": True},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"{PREFIX}/users/{user['id']}?company_id={company_id}",
            headers=auth,
            json={"active": False},
        ).status_code
        == 200
    )
    assert client.get(f"{PREFIX}/auth/me", headers=new_auth).status_code == 403
    inactive_login = login(client, "lifecycle-user", password)
    assert inactive_login.status_code == 401
    assert inactive_login.json()["code"] == "INVALID_CREDENTIALS"


def test_soft_delete_user_membership_and_company(client, auth, token):
    superadmin = {"Authorization": f"Bearer {token('ecis-dev-superadmin')}"}
    created = client.post(
        f"{PREFIX}/users",
        headers=superadmin,
        json={"username": "delete-user", "password": "delete-user-password"},
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    membership = client.post(
        f"{PREFIX}/companies/{seed_id('company')}/memberships",
        headers=auth,
        json={"user_id": user_id, "role": "HR"},
    )
    assert membership.status_code == 201, membership.text
    membership_id = membership.json()["id"]

    deleted_membership = client.delete(
        f"{PREFIX}/companies/{seed_id('company')}/memberships/{membership_id}",
        headers=auth,
    )
    assert deleted_membership.status_code == 200
    assert deleted_membership.json()["active"] is False

    deleted_user = client.delete(f"{PREFIX}/users/{user_id}", headers=superadmin)
    assert deleted_user.status_code == 200
    assert deleted_user.json()["active"] is False
    assert login(client, "delete-user", "delete-user-password").status_code == 401

    company = client.post(
        f"{PREFIX}/companies",
        headers=superadmin,
        json={
            "name": "Delete test company",
            "industry": "TEST",
            "employee_count": 0,
            "company_size": "SMALL",
            "admin_user_id": str(seed_id("admin")),
        },
    )
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    deleted_company = client.delete(f"{PREFIX}/companies/{company_id}", headers=superadmin)
    assert deleted_company.status_code == 200
    assert deleted_company.json()["active"] is False
    assert client.get(f"{PREFIX}/companies/{company_id}", headers=superadmin).status_code == 404


def test_batch_simulation_cumulative_budget_and_no_salary_writes(client, auth, db):
    first = generate(client, auth, key="batch-first")
    second_employee = client.post(
        f"{PREFIX}/employees",
        headers=auth,
        json=employee_payload()
        | {
            "employee_code": "BATCH-002",
            "name": "Batch second",
        },
    )
    assert second_employee.status_code == 201, second_employee.text
    employee_id = second_employee.json()["id"]
    assessment = client.post(
        f"{PREFIX}/employees/{employee_id}/assessments",
        headers=auth,
        json={
            "period_start": "2026-01-01",
            "period_end": "2026-11-30",
            "performance": "92",
            "competency": "85",
            "responsibility": "85",
            "experience": "80",
            "contribution": "90",
            "rubric_version": "SYNTHETIC-RUBRIC-v1",
            "evidence": "Synthetic batch fixture",
        },
    )
    assert assessment.status_code == 201, assessment.text
    second_salary = client.post(
        f"{PREFIX}/employees/{employee_id}/salaries",
        headers=auth,
        json={
            "effective_date": "2026-01-01",
            "basic_salary": "7500000",
        },
    )
    assert second_salary.status_code == 201, second_salary.text
    payload = context() | {"employee_id": employee_id, "assessment_id": assessment.json()["id"]}
    version = client.post(f"{PREFIX}/recommendations/input-version", headers=auth, json=payload)
    assert version.status_code == 200, version.text
    second = client.post(
        f"{PREFIX}/recommendations/generate",
        headers=auth | {"Idempotency-Key": "batch-second"},
        json=payload | version.json(),
    )
    assert second.status_code == 201, second.text
    second = second.json()

    scenarios = [
        {
            "recommendation_id": first["id"],
            "proposed_basic_salary": "8500000",
            "effective_date": "2026-12-01",
        },
        {
            "recommendation_id": second["id"],
            "proposed_basic_salary": "9000000",
            "effective_date": "2026-12-01",
        },
    ]
    batch = client.post(
        f"{PREFIX}/recommendations/simulate-batch",
        headers=auth,
        json={
            "scenarios": scenarios,
        },
    )
    assert batch.status_code == 200, batch.text
    body = batch.json()
    assert body["company_id"] == str(seed_id("company"))
    assert [row["data_basis"] for row in body["results"]] == [
        "RECOMMENDATION_SNAPSHOT",
        "RECOMMENDATION_SNAPSHOT",
    ]
    assert [row["monthly_salary_delta"] for row in body["results"]] == ["1000000.00", "1500000.00"]
    for row in body["results"]:
        assert "SNAPSHOT_SCENARIO_NOT_CURRENT_BUDGET_RESERVATION" in row["warnings"]
        assert row["effective_period_delta"] is None
        assert "EFFECTIVE_PERIOD_REQUIRES_APPROVED_PRORATION" in row["warnings"]
    cumulative = body["cumulative_impact"]
    assert cumulative["monthly_salary_delta"] == "2500000.00"
    assert cumulative["annualized_salary_delta"] == "30000000.00"
    assert cumulative["projected_annual_payroll"] == "7230000000.00"
    assert cumulative["projected_remaining_budget"] == "770000000.00"
    assert cumulative["effective_period_delta"] is None
    assert "EFFECTIVE_PERIOD_REQUIRES_APPROVED_PRORATION" in cumulative["warnings"]

    conflict = client.post(
        f"{PREFIX}/recommendations/simulate-batch",
        headers=auth,
        json={
            "scenarios": [scenarios[0] | {"proposed_basic_salary": "400000000"}, scenarios[1]],
        },
    )
    assert conflict.status_code == 200, conflict.text
    assert "PAYROLL_BUDGET_EXCEEDED" in conflict.json()["results"][0]["warnings"]
    assert "PAYROLL_BUDGET_EXCEEDED" in conflict.json()["cumulative_impact"]["warnings"]
    assert conflict.json()["cumulative_impact"]["projected_remaining_budget"].startswith("-")
    assert (
        client.post(
            f"{PREFIX}/recommendations/simulate-batch",
            headers=auth,
            json={
                "scenarios": [scenarios[0], scenarios[0]],
            },
        ).status_code
        == 422
    )

    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(m.EmployeeSalary)) == 2
        assert str(session.get(m.EmployeeSalary, seed_id("salary")).basic_salary) == "7500000.00"
        assert all(row.saved_at is None for row in session.scalars(select(m.SalaryRecommendation)))


def test_large_financial_values_and_negative_signals(client, auth):
    company_id = seed_id("company")
    large = client.post(
        f"{PREFIX}/companies/{company_id}/financials",
        headers=auth,
        json={
            "period_start": "2028-01-01",
            "period_end": "2028-12-31",
            "annual_revenue": "999999999999999999.99",
            "annual_net_profit": "-999999999999999999.99",
            "monthly_payroll": "999999999999999999.99",
            "annual_payroll_budget": "999999999999999999.99",
            "operating_cost": "0",
        },
    )
    assert large.status_code == 201, large.text
    metrics = client.get(
        f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2028-06-01", headers=auth
    )
    assert metrics.status_code == 200, metrics.text
    body = metrics.json()
    assert body["annualized_payroll"] == "11999999999999999999.88"
    assert body["remaining_payroll_budget"] == "-10999999999999999999.89"
    assert body["net_profit_margin"].startswith("-100")
    negative = client.post(
        f"{PREFIX}/companies/{company_id}/financials",
        headers=auth,
        json={
            "period_start": "2029-01-01",
            "period_end": "2029-12-31",
            "annual_revenue": "1000",
            "annual_net_profit": "-100",
            "monthly_payroll": "10",
            "annual_payroll_budget": "100",
            "operating_cost": "0",
            "cash_flow": "-50",
        },
    )
    assert negative.status_code == 201, negative.text
    negative_metrics = client.get(
        f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2029-06-01", headers=auth
    ).json()
    assert negative_metrics["net_profit_margin"].startswith("-10")
    assert negative_metrics["remaining_payroll_budget"] == "-20.00"
    missing = client.get(
        f"{PREFIX}/companies/{company_id}/metrics?as_of_date=2035-01-01", headers=auth
    )
    assert missing.status_code == 404


def test_validation_evidence_requirements_and_master_filters(client, auth, token):
    superadmin = {"Authorization": f"Bearer {token('ecis-dev-superadmin')}"}
    company_id = seed_id("company")
    assert (
        client.post(
            f"{PREFIX}/companies",
            headers=auth,
            json={
                "name": "X",
                "industry": "X",
                "employee_count": -1,
                "company_size": "SMALL",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{PREFIX}/companies",
            headers=auth,
            json={
                "name": "X",
                "industry": "X",
                "employee_count": 0,
                "established_year": 99,
                "company_size": "SMALL",
            },
        ).status_code
        == 422
    )

    other_level = client.post(
        f"{PREFIX}/master/job-levels",
        headers=superadmin,
        json={
            "code": "OTHER-LEVEL",
            "name": "Other level",
        },
    )
    assert other_level.status_code == 201, other_level.text
    grade_payload = {
        "code": "LEVEL-GRADE",
        "job_position_id": str(seed_id("position")),
        "job_level_id": other_level.json()["id"],
        "minimum": "1000",
        "midpoint": "2000",
        "maximum": "3000",
        "effective_start": "2026-01-01",
        "effective_end": "2026-12-31",
    }
    grade = client.post(
        f"{PREFIX}/companies/{company_id}/salary-grades", headers=auth, json=grade_payload
    )
    assert grade.status_code == 201, grade.text
    mismatch = client.post(
        f"{PREFIX}/employees",
        headers=auth,
        json=employee_payload()
        | {
            "employee_code": "MISMATCH",
            "salary_grade_id": grade.json()["id"],
        },
    )
    assert mismatch.status_code == 422 and mismatch.json()["code"] == "INVALID_GRADE"
    foreign_grade = client.post(
        f"{PREFIX}/companies/{seed_id('other-company')}/salary-grades",
        headers=auth,
        json=grade_payload | {"code": "FOREIGN-GRADE"},
    )
    assert foreign_grade.status_code == 201, foreign_grade.text
    foreign = client.post(
        f"{PREFIX}/employees",
        headers=auth,
        json=employee_payload()
        | {
            "employee_code": "FOREIGN",
            "salary_grade_id": foreign_grade.json()["id"],
        },
    )
    assert foreign.status_code == 422 and foreign.json()["code"] == "INVALID_REFERENCE"

    before_join = client.post(
        f"{PREFIX}/employees/{seed_id('employee')}/assessments",
        headers=auth,
        json={
            "period_start": "2023-01-01",
            "period_end": "2023-12-31",
            "performance": "90",
            "competency": "80",
            "responsibility": "80",
            "experience": "70",
            "contribution": "85",
            "rubric_version": "X",
            "evidence": "Test",
        },
    )
    assert before_join.status_code == 422 and before_join.json()["code"] == "INVALID_PERIOD"
    valid_assessment = {
        "period_start": "2026-01-01",
        "period_end": "2026-11-30",
        "performance": "90",
        "competency": "80",
        "responsibility": "80",
        "experience": "70",
        "contribution": "85",
        "rubric_version": "TEST-EVIDENCE",
        "evidence": "Recorded evidence",
    }
    for missing in ("evidence", "rubric_version"):
        payload = valid_assessment | {missing: ""}
        response = client.post(
            f"{PREFIX}/employees/{seed_id('employee')}/assessments", headers=auth, json=payload
        )
        assert response.status_code == 422 and response.json()["code"] == "VALIDATION_ERROR"
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/scoring-weights",
            headers=auth,
            json={
                "job_position_id": str(seed_id("position")),
                "weight_version": "APPROVED-NO-REF",
                "rubric_version": "X",
                "performance": 30,
                "competency": 25,
                "responsibility": 20,
                "experience": 15,
                "contribution": 10,
                "approval_status": "APPROVED",
                "effective_start": "2027-01-01",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/compensation-policies",
            headers=auth,
            json={
                "lower_percentile": 25,
                "upper_percentile": 75,
                "review_cycle": "Annual",
                "rule_version": "X",
                "placement_status": "APPROVED",
                "effective_start": "2027-01-01",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{PREFIX}/companies/{company_id}/salary-grades",
            headers=auth,
            json={
                **grade_payload,
                "code": "NO-REF",
                "approved": True,
            },
        ).status_code
        == 422
    )
    benchmark = client.post(
        f"{PREFIX}/master/salary-benchmarks",
        headers=superadmin,
        json={
            "industry": "SYNTHETIC_TECH",
            "job_position_id": str(seed_id("position")),
            "job_level_id": str(seed_id("level")),
            "region_id": str(seed_id("city")),
            "percentile": 50,
            "amount": "5000000",
            "period": "2026",
            "source": "https://example.invalid/benchmark",
            "source_version": "v1",
            "sample_size": 10,
            "verification_status": "VERIFIED",
            "effective_start": "2026-01-01",
        },
    )
    assert benchmark.status_code == 422 and benchmark.json()["code"] == "SYNTHETIC_REFERENCE"
    assert (
        client.post(
            f"{PREFIX}/master/wage-rules",
            headers=superadmin,
            json={
                "region_id": str(seed_id("city")),
                "employment_status": "PERMANENT",
                "min_weekly_hours": "50",
                "max_weekly_hours": "40",
                "wage_type": "UMK",
                "components": "BASIC",
                "source_url": "https://example.invalid/rule",
                "rule_version": "X",
                "effective_start": "2026-01-01",
            },
        ).status_code
        == 422
    )

    wages = client.get(
        f"{PREFIX}/master/minimum-wages?as_of_date=2026-12-01&region_id={seed_id('city')}"
        "&verification_status=UNVERIFIED",
        headers=auth,
    )
    assert wages.status_code == 200 and wages.json()["total"] == 1
    assert (
        client.get(f"{PREFIX}/master/minimum-wages?as_of_date=2025-12-31", headers=auth).json()[
            "total"
        ]
        == 0
    )
    benchmarks = client.get(
        f"{PREFIX}/master/salary-benchmarks?industry=SYNTHETIC_TECH&basis=MONTHLY_BASIC"
        "&as_of_date=2026-12-01",
        headers=auth,
    )
    assert benchmarks.status_code == 200 and benchmarks.json()["total"] == 2
    assert (
        client.get(f"{PREFIX}/master/salary-benchmarks?basis=ANNUAL_BASIC", headers=auth).json()[
            "total"
        ]
        == 0
    )
