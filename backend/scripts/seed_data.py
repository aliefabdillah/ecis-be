"""Idempotent synthetic development data; never an official wage or market source."""

from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from app.core.config import get_settings
from app.core.security import LOCAL_ISSUER, hash_password
from app.db.session import session_factory
from app.models import entities as m

DEV_PASSWORD = "ecis-dev-password"


def seed_id(name: str):
    return uuid5(NAMESPACE_URL, f"ecis:synthetic:v1:{name}")


def seed(session):
    def ensure(model, seed_key, **values):
        key = seed_id(seed_key)
        existing = session.get(model, key)
        if existing is not None:
            return existing
        record = model(id=key, **values)
        session.add(record)
        session.flush()
        return record

    password_hash = hash_password(DEV_PASSWORD)
    actor = ensure(
        m.User,
        "admin",
        issuer=LOCAL_ISSUER,
        subject="ecis-dev-admin",
        password_hash=password_hash,
        is_platform_admin=True,
    )
    ensure(
        m.User,
        "superadmin",
        issuer=LOCAL_ISSUER,
        subject="ecis-dev-superadmin",
        password_hash=password_hash,
        is_platform_superadmin=True,
    )
    hr = ensure(
        m.User,
        "hr",
        issuer=LOCAL_ISSUER,
        subject="ecis-dev-hr",
        password_hash=password_hash,
    )
    stakeholder = ensure(
        m.User,
        "stakeholder",
        issuer=LOCAL_ISSUER,
        subject="ecis-dev-stakeholder",
        password_hash=password_hash,
    )
    company = ensure(
        m.Company,
        "company",
        name="SYNTHETIC ECIS Demonstration Company",
        industry="SYNTHETIC_TECH",
        employee_count=75,
        company_size="MEDIUM",
        branch_count=1,
        synthetic=True,
    )
    other = ensure(
        m.Company,
        "other-company",
        name="SYNTHETIC Separate Tenant",
        industry="SYNTHETIC_TECH",
        employee_count=0,
        company_size="SMALL",
        branch_count=1,
        synthetic=True,
    )
    for person, role in ((actor, "ADMIN"), (hr, "HR"), (stakeholder, "STAKEHOLDER")):
        ensure(
            m.Membership, f"membership-{role}", user_id=person.id, company_id=company.id, role=role
        )
    ensure(m.Membership, "other-admin", user_id=actor.id, company_id=other.id, role="ADMIN")
    ensure(m.Industry, "industry", code="SYNTHETIC_TECH", name="Synthetic technology industry")
    province = ensure(
        m.Region,
        "province",
        code="DUMMY-PROVINCE",
        name="SYNTHETIC Province",
        kind="PROVINCE",
        synthetic=True,
    )
    city = ensure(
        m.Region,
        "city",
        code="DUMMY-CITY",
        name="SYNTHETIC City",
        kind="CITY",
        parent_id=province.id,
        synthetic=True,
    )
    location = ensure(
        m.CompanyLocation,
        "location",
        company_id=company.id,
        province_id=province.id,
        city_id=city.id,
        name="SYNTHETIC Office",
        work_mode="ONSITE",
    )
    ensure(
        m.CompanyLocation,
        "other-location",
        company_id=other.id,
        province_id=province.id,
        city_id=city.id,
        name="SYNTHETIC Other Office",
        work_mode="ONSITE",
    )
    position = ensure(m.JobPosition, "position", code="DUMMY-ENGINEER", name="SYNTHETIC Engineer")
    level = ensure(m.JobLevel, "level", code="DUMMY-MID", name="SYNTHETIC Mid Level")
    effective = {"effective_start": date(2026, 1, 1), "effective_end": date(2026, 12, 31)}
    ensure(
        m.CompanyFinancial,
        "financial",
        company_id=company.id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        annual_revenue=Decimal("25000000000"),
        annual_net_profit=Decimal("3000000000"),
        monthly_payroll=Decimal("600000000"),
        annual_payroll_budget=Decimal("8000000000"),
        cash_flow=Decimal("2000000000"),
        operating_cost=Decimal("22000000000"),
        payroll_includes_active_employees=True,
    )
    grade = ensure(
        m.SalaryGrade,
        "grade",
        company_id=company.id,
        code="DUMMY-GRADE",
        job_position_id=position.id,
        job_level_id=level.id,
        minimum=Decimal("7000000"),
        midpoint=Decimal("9000000"),
        maximum=Decimal("11000000"),
        approved=False,
        **effective,
    )
    employee = ensure(
        m.Employee,
        "employee",
        company_id=company.id,
        employee_code="DUMMY-001",
        name="SYNTHETIC Employee 001",
        department="SYNTHETIC Engineering",
        job_position_id=position.id,
        job_level_id=level.id,
        salary_grade_id=grade.id,
        location_id=location.id,
        employment_status="PERMANENT",
        join_date=date(2024, 1, 1),
        weekly_hours=Decimal("40"),
        experience=Decimal("5"),
    )
    ensure(
        m.EmployeeAssessment,
        "assessment",
        company_id=company.id,
        employee_id=employee.id,
        evaluator_id=hr.id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 11, 30),
        performance=Decimal("92"),
        competency=Decimal("85"),
        responsibility=Decimal("85"),
        experience=Decimal("80"),
        contribution=Decimal("90"),
        rubric_version="SYNTHETIC-RUBRIC-v1",
        evidence="Synthetic fixture, not a real assessment.",
    )
    ensure(
        m.EmployeeSalary,
        "salary",
        company_id=company.id,
        employee_id=employee.id,
        effective_date=date(2026, 1, 1),
        basic_salary=Decimal("7500000"),
    )
    ensure(
        m.ScoringWeight,
        "weights",
        company_id=company.id,
        job_position_id=position.id,
        weight_version="SYNTHETIC-DRAFT-v1",
        rubric_version="SYNTHETIC-RUBRIC-v1",
        performance=Decimal("30"),
        competency=Decimal("25"),
        responsibility=Decimal("20"),
        experience=Decimal("15"),
        contribution=Decimal("10"),
        approval_status="DRAFT",
        **effective,
    )
    rule = ensure(
        m.WageRule,
        "wage-rule",
        region_id=city.id,
        employment_status="PERMANENT",
        min_weekly_hours=Decimal("0"),
        max_weekly_hours=Decimal("168"),
        wage_type="UMK",
        components="BASIC",
        source_url="https://example.invalid/synthetic-rule",
        verification_status="UNVERIFIED",
        synthetic=True,
        approval_status="DRAFT",
        rule_version="SYNTHETIC-DRAFT-v1",
        **effective,
    )
    ensure(
        m.CompensationPolicy,
        "policy",
        company_id=company.id,
        lower_percentile=Decimal("25"),
        upper_percentile=Decimal("75"),
        review_cycle="SYNTHETIC annual review",
        rule_version="SYNTHETIC-DRAFT-v1",
        wage_rule_id=rule.id,
        placement_status="DRAFT",
        **effective,
    )
    ensure(
        m.RegionalMinimumWage,
        "wage",
        region_id=city.id,
        type="UMK",
        amount=Decimal("3000000"),
        year=2026,
        source_url="https://example.invalid/synthetic-wage",
        source_version="SYNTHETIC-v1",
        verification_status="UNVERIFIED",
        synthetic=True,
        **effective,
    )
    for percentile, amount in (("25", "6500000"), ("75", "12000000")):
        ensure(
            m.SalaryBenchmark,
            f"benchmark-{percentile}",
            industry=company.industry,
            job_position_id=position.id,
            job_level_id=level.id,
            region_id=city.id,
            percentile=Decimal(percentile),
            amount=Decimal(amount),
            period="SYNTHETIC-2026",
            source="https://example.invalid/synthetic-benchmark",
            source_version="SYNTHETIC-v1",
            sample_size=1,
            verification_status="UNVERIFIED",
            synthetic=True,
            **effective,
        )
    ensure(
        m.AuditLog,
        "seed-audit",
        actor_id=actor.id,
        company_id=company.id,
        action="development.seed",
        entity="companies",
        entity_id=company.id,
        request_id="synthetic-seed-v1",
        change_metadata={"reason": "SYNTHETIC development data; not verified reference data"},
    )
    return company


def main():
    settings = get_settings()
    if settings.environment != "development":
        raise SystemExit("Seeding requires the development environment")
    sessions = session_factory(settings)
    with sessions.begin() as session:
        company = seed(session)
        print(f"Synthetic seed complete. Company ID: {company.id}")
        print(
            "Development accounts: ecis-dev-admin, ecis-dev-hr, ecis-dev-stakeholder "
            f"(password: {DEV_PASSWORD})"
        )
    sessions.kw["bind"].dispose()


if __name__ == "__main__":
    main()
