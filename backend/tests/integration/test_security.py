import secrets
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.main import create_app
from scripts.provision_runtime import provision
from scripts.seed_data import DEV_PASSWORD, seed_id
from tests.conftest import TEST_JWT_SECRET

pytestmark = pytest.mark.integration
PREFIX = "/api/v1"


def plain_dsn(url):
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


@pytest.fixture
def runtime_url(db, database_url, postgres_url):
    role = f"ecis_app_{uuid4().hex[:12]}"
    password = secrets.token_hex(16)
    admin_dsn = plain_dsn(postgres_url)
    owner_dsn = plain_dsn(database_url)
    with psycopg.connect(admin_dsn, autocommit=True) as connection:
        connection.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
    with psycopg.connect(owner_dsn, autocommit=True) as connection:
        provision(connection, role)
    url = (
        make_url(database_url)
        .set(username=role, password=password)
        .render_as_string(hide_password=False)
    )
    try:
        yield url
    finally:
        with psycopg.connect(owner_dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            connection.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(
                    sql.Identifier(connection.info.dbname), sql.Identifier(role)
                )
            )
        with psycopg.connect(admin_dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))


def test_runtime_role_is_least_privilege(runtime_url):
    with psycopg.connect(plain_dsn(runtime_url), autocommit=True) as connection:
        assert connection.execute("SELECT count(*) FROM employees").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM alembic_version").fetchone()[0] == 1
        for statement in (
            "CREATE TABLE forbidden (id integer)",
            "ALTER TABLE employees ADD COLUMN forbidden integer",
            "DELETE FROM employees",
            "TRUNCATE audit_logs",
            "DROP TABLE companies",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "UPDATE users SET is_platform_admin = true WHERE id = %s", (seed_id("admin"),)
            )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "UPDATE users SET password_hash = 'forged' WHERE id = %s", (seed_id("admin"),)
            )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("UPDATE company_financials SET annual_revenue = 0")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("UPDATE salary_recommendations SET output = '{}'::jsonb")

        record_id = uuid4()
        connection.execute(
            "INSERT INTO idempotency_records "
            "(id, company_id, actor_id, operation, key, request_hash) "
            "VALUES (%s, %s, %s, 'op', 'key', 'hash')",
            (record_id, seed_id("company"), seed_id("admin")),
        )
        connection.execute(
            "UPDATE idempotency_records SET response = '{}'::jsonb WHERE id = %s", (record_id,)
        )
        connection.execute(
            "UPDATE employees SET department = 'Restricted test', version = version + 1 WHERE id = %s",
            (seed_id("employee"),),
        )
        assert (
            connection.execute(
                "SELECT department FROM employees WHERE id = %s", (seed_id("employee"),)
            ).fetchone()[0]
            == "Restricted test"
        )


def test_restricted_role_runs_api_flow(db, runtime_url):
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=runtime_url,
        auth_jwt_secret=TEST_JWT_SECRET,
        cors_origins=["http://localhost:3000"],
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        login = client.post(
            f"{PREFIX}/auth/login",
            json={"username": "ecis-dev-admin", "password": DEV_PASSWORD},
        )
        assert login.status_code == 200, login.text
        auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert client.get(f"{PREFIX}/auth/me", headers=auth).status_code == 200
        payload = {
            "company_id": str(seed_id("company")),
            "employee_id": str(seed_id("employee")),
            "assessment_id": str(seed_id("assessment")),
            "financial_period_id": str(seed_id("financial")),
            "as_of_date": "2026-12-01",
        }
        version = client.post(f"{PREFIX}/recommendations/input-version", headers=auth, json=payload)
        assert version.status_code == 200, version.text
        payload |= version.json()
        generate_headers = auth | {"Idempotency-Key": "restricted-generate"}
        created = client.post(
            f"{PREFIX}/recommendations/generate", headers=generate_headers, json=payload
        )
        assert created.status_code == 201, created.text
        assert (
            client.post(
                f"{PREFIX}/recommendations/generate", headers=generate_headers, json=payload
            ).json()
            == created.json()
        )
        recommendation_id = created.json()["id"]
        simulated = client.post(
            f"{PREFIX}/recommendations/simulate",
            headers=auth,
            json={
                "recommendation_id": recommendation_id,
                "proposed_basic_salary": "8500000",
                "effective_date": "2026-12-01",
            },
        )
        assert simulated.status_code == 200, simulated.text
        save_headers = auth | {"Idempotency-Key": "restricted-save"}
        save_path = f"{PREFIX}/recommendations/{recommendation_id}/save"
        saved = client.post(save_path, headers=save_headers, json={"version": 1})
        assert saved.status_code == 200, saved.text
        assert (
            client.post(save_path, headers=save_headers, json={"version": 1}).json() == saved.json()
        )
        company_path = f"{PREFIX}/companies/{seed_id('company')}"
        updated = client.patch(
            company_path, headers=auth, json={"version": 1, "name": "Restricted update"}
        )
        assert updated.status_code == 200, updated.text
        financial = client.post(
            f"{company_path}/financials",
            headers=auth,
            json={
                "period_start": "2027-01-01",
                "period_end": "2027-12-31",
                "annual_revenue": "1000",
                "annual_net_profit": "-100",
                "monthly_payroll": "100",
                "annual_payroll_budget": "100",
                "operating_cost": "0",
                "cash_flow": "-50",
            },
        )
        assert financial.status_code == 201, financial.text
        user = client.post(
            f"{PREFIX}/users",
            headers=auth,
            json={
                "username": "restricted-created",
                "password": "restricted-created-password",
            },
        )
        assert user.status_code == 201, user.text
        assert user.json()["is_platform_admin"] is False
