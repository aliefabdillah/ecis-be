"""Provision the runtime database role. Run as the schema owner after migrations."""

import argparse
import os
import re

from psycopg import connect, sql
from sqlalchemy.engine import make_url

# All application tables are editable except audit logs.
EDITABLE_TABLES = (
    "users",
    "companies",
    "memberships",
    "regions",
    "industries",
    "job_positions",
    "job_levels",
    "company_locations",
    "company_financials",
    "wage_rules",
    "compensation_policies",
    "salary_grades",
    "employees",
    "scoring_weights",
    "employee_assessments",
    "employee_salaries",
    "regional_minimum_wages",
    "salary_benchmarks",
    "salary_recommendations",
    "idempotency_records",
)
APPEND_ONLY = ("audit_logs",)
# Tables the application only reads.
READ_ONLY = ("alembic_version",)

ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def provisioning_statements(role: str, database: str) -> list:
    role_id = sql.Identifier(role)
    database_id = sql.Identifier(database)
    statements = [
        sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database_id),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database_id, role_id),
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role_id),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role_id),
    ]
    for table in EDITABLE_TABLES:
        statements.append(
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {} TO {}").format(
                sql.Identifier(table), role_id
            )
        )
    for table in APPEND_ONLY:
        statements.append(
            sql.SQL("GRANT SELECT, INSERT ON TABLE {} TO {}").format(sql.Identifier(table), role_id)
        )
    for table in READ_ONLY:
        statements.append(
            sql.SQL("GRANT SELECT ON TABLE {} TO {}").format(sql.Identifier(table), role_id)
        )
    return statements


def provision(connection, role: str):
    if not ROLE_NAME.fullmatch(role):
        raise ValueError("Role name must be a lower-case PostgreSQL identifier")
    with connection.cursor() as cursor:
        for statement in provisioning_statements(role, connection.info.dbname):
            cursor.execute(statement)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", default=os.getenv("RUNTIME_DB_ROLE", "ecis_app"))
    args = parser.parse_args()
    if not ROLE_NAME.fullmatch(args.role):
        raise SystemExit("Role name must be a lower-case PostgreSQL identifier")
    password = os.getenv("RUNTIME_DB_PASSWORD")
    with connect(sql_url(os.getenv("DATABASE_URL")), autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (args.role,))
            if cursor.fetchone():
                if password:
                    cursor.execute(
                        sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                            sql.Identifier(args.role), sql.Literal(password)
                        )
                    )
            else:
                if not password:
                    raise SystemExit("Set RUNTIME_DB_PASSWORD or create the runtime role first")
                cursor.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(args.role), sql.Literal(password)
                    )
                )
        provision(connection, args.role)
    print(f"Runtime role {args.role} provisioned with editable-table grants.")


def sql_url(value: str | None) -> str:
    if value:
        raw = value
    else:
        from app.core.config import get_settings

        raw = get_settings().database_url.get_secret_value()
    return make_url(raw).set(drivername="postgresql").render_as_string(hide_password=False)


if __name__ == "__main__":
    main()
