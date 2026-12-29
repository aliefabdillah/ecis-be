import pytest
from alembic import command
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import entities as m
from scripts.seed_data import seed, seed_id
from tests.conftest import migration_config

pytestmark = pytest.mark.integration


def test_migrations_match_models(db, database_url):
    command.check(migration_config(database_url))


def test_seed_idempotent(db):
    with Session(db) as session, session.begin():
        before = session.scalar(select(func.count()).select_from(m.Employee))
        seed(session)
        assert session.scalar(select(func.count()).select_from(m.Employee)) == before == 1


def test_database_rejects_cross_tenant_location(db):
    with Session(db) as session, pytest.raises(IntegrityError):
        session.execute(
            text("UPDATE employees SET location_id = :location WHERE id = :employee"),
            {"location": seed_id("other-location"), "employee": seed_id("employee")},
        )
        session.commit()


def test_historical_data_and_audit_are_immutable(db):
    for table in ("employee_salaries", "audit_logs", "salary_benchmarks"):
        with Session(db) as session, pytest.raises(IntegrityError):
            session.execute(text(f"DELETE FROM {table}"))
            session.commit()


def test_migration_roundtrip_empty_database(database_url):
    config = migration_config(database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)
