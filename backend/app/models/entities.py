from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

MONEY = Numeric(20, 2)
PERCENT = Numeric(9, 4)
SCORE = Numeric(7, 4)


class Effective:
    effective_start: Mapped[date] = mapped_column(Date)
    effective_end: Mapped[date | None] = mapped_column(Date)


class User(Record, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)
    issuer: Mapped[str] = mapped_column(String(500))
    subject: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, server_default=false())
    is_platform_superadmin: Mapped[bool] = mapped_column(Boolean, server_default=false())

    @property
    def username(self) -> str:
        return self.subject


class Company(Record, Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint("employee_count >= 0 AND branch_count >= 0", name="counts"),
        CheckConstraint("version > 0", name="version"),
    )
    name: Mapped[str] = mapped_column(String(200))
    industry: Mapped[str] = mapped_column(String(100))
    subindustry: Mapped[str | None] = mapped_column(String(100))
    employee_count: Mapped[int] = mapped_column(Integer)
    established_year: Mapped[int | None] = mapped_column(Integer)
    company_size: Mapped[str] = mapped_column(String(50))
    branch_count: Mapped[int] = mapped_column(Integer, default=1)
    business_model: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Membership(Record, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("company_id", "user_id"),
        CheckConstraint("role IN ('ADMIN','HR','STAKEHOLDER')", name="role"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Region(Record, Base):
    __tablename__ = "regions"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("kind IN ('PROVINCE','CITY','REGENCY')", name="kind"),
        CheckConstraint(
            "(kind = 'PROVINCE' AND parent_id IS NULL) OR "
            "(kind <> 'PROVINCE' AND parent_id IS NOT NULL)",
            name="parent",
        ),
    )
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("regions.id"), index=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class Industry(Record, Base):
    __tablename__ = "industries"
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class JobPosition(Record, Base):
    __tablename__ = "job_positions"
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class JobLevel(Record, Base):
    __tablename__ = "job_levels"
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class CompanyLocation(Record, Base):
    __tablename__ = "company_locations"
    __table_args__ = (UniqueConstraint("company_id", "id"),)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    province_id: Mapped[UUID] = mapped_column(ForeignKey("regions.id"))
    city_id: Mapped[UUID | None] = mapped_column(ForeignKey("regions.id"))
    name: Mapped[str] = mapped_column(String(200))
    work_mode: Mapped[str] = mapped_column(String(40))


class CompanyFinancial(Record, Base):
    __tablename__ = "company_financials"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("company_id", "period_start", "period_end"),
        CheckConstraint("period_start <= period_end", name="period"),
        CheckConstraint(
            "annual_revenue >= 0 AND monthly_payroll >= 0 AND annual_payroll_budget >= 0 "
            "AND operating_cost >= 0 AND committed_annual_raises >= 0",
            name="nonnegative",
        ),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    annual_revenue: Mapped[Decimal] = mapped_column(MONEY)
    annual_net_profit: Mapped[Decimal] = mapped_column(MONEY)
    monthly_payroll: Mapped[Decimal] = mapped_column(MONEY)
    annual_payroll_budget: Mapped[Decimal] = mapped_column(MONEY)
    cash_flow: Mapped[Decimal | None] = mapped_column(MONEY)
    operating_cost: Mapped[Decimal] = mapped_column(MONEY)
    growth: Mapped[Decimal | None] = mapped_column(PERCENT)
    projected_revenue: Mapped[Decimal | None] = mapped_column(MONEY)
    committed_annual_raises: Mapped[Decimal] = mapped_column(MONEY, default=0)
    payroll_includes_active_employees: Mapped[bool] = mapped_column(Boolean, default=False)
    basis: Mapped[str] = mapped_column(String(40), default="MONTHLY_BASIC")


class WageRule(Record, Effective, Base):
    __tablename__ = "wage_rules"
    __table_args__ = (
        CheckConstraint("verification_status IN ('UNVERIFIED','VERIFIED')", name="verification"),
        CheckConstraint("NOT synthetic OR verification_status = 'UNVERIFIED'", name="synthetic"),
        CheckConstraint(
            "min_weekly_hours >= 0 AND min_weekly_hours <= max_weekly_hours "
            "AND max_weekly_hours <= 168 AND min_tenure_months >= 0 "
            "AND (max_tenure_months IS NULL OR max_tenure_months >= min_tenure_months)",
            name="conditions",
        ),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
        CheckConstraint("wage_type IN ('UMP','UMK','UMSK')", name="type"),
        CheckConstraint("components IN ('BASIC','BASIC_FIXED')", name="components"),
        CheckConstraint("approval_status IN ('DRAFT','APPROVED')", name="approval"),
    )
    region_id: Mapped[UUID] = mapped_column(ForeignKey("regions.id"), index=True)
    sector: Mapped[str | None] = mapped_column(String(100))
    employment_status: Mapped[str] = mapped_column(String(40))
    min_weekly_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    max_weekly_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    min_tenure_months: Mapped[int] = mapped_column(Integer, default=0)
    max_tenure_months: Mapped[int | None] = mapped_column(Integer)
    wage_type: Mapped[str] = mapped_column(String(10))
    components: Mapped[str] = mapped_column(String(20))
    approval_status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    approval_reference: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    rule_version: Mapped[str] = mapped_column(String(100))


class CompensationPolicy(Record, Effective, Base):
    __tablename__ = "compensation_policies"
    __table_args__ = (
        CheckConstraint("placement_formula = 'LINEAR'", name="formula"),
        CheckConstraint("proration IN ('UNCONFIGURED','FULL_MONTHS')", name="proration"),
        CheckConstraint(
            "lower_percentile >= 0 AND upper_percentile <= 100 "
            "AND (annual_raise_budget IS NULL OR annual_raise_budget >= 0) "
            "AND (internal_minimum IS NULL OR internal_minimum >= 0)",
            name="values",
        ),
        UniqueConstraint("company_id", "rule_version"),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
        CheckConstraint("placement_status IN ('DRAFT','APPROVED')", name="approval"),
        CheckConstraint("lower_percentile < upper_percentile", name="percentiles"),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    internal_minimum: Mapped[Decimal | None] = mapped_column(MONEY)
    target_percentile: Mapped[Decimal | None] = mapped_column(SCORE)
    lower_percentile: Mapped[Decimal] = mapped_column(SCORE)
    upper_percentile: Mapped[Decimal] = mapped_column(SCORE)
    review_cycle: Mapped[str] = mapped_column(String(100))
    max_regular_raise_pct: Mapped[Decimal | None] = mapped_column(PERCENT)
    annual_raise_budget: Mapped[Decimal | None] = mapped_column(MONEY)
    rule_version: Mapped[str] = mapped_column(String(100))
    placement_status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    placement_formula: Mapped[str] = mapped_column(String(30), default="LINEAR")
    approval_reference: Mapped[str | None] = mapped_column(Text)
    capacity_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    equity_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    proration: Mapped[str] = mapped_column(String(30), default="UNCONFIGURED")
    wage_rule_id: Mapped[UUID | None] = mapped_column(ForeignKey("wage_rules.id"))


class SalaryGrade(Record, Effective, Base):
    __tablename__ = "salary_grades"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("company_id", "code", "effective_start"),
        CheckConstraint(
            "minimum >= 0 AND minimum <= midpoint AND midpoint <= maximum", name="band"
        ),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    code: Mapped[str] = mapped_column(String(100))
    job_position_id: Mapped[UUID] = mapped_column(ForeignKey("job_positions.id"))
    job_level_id: Mapped[UUID] = mapped_column(ForeignKey("job_levels.id"))
    minimum: Mapped[Decimal] = mapped_column(MONEY)
    midpoint: Mapped[Decimal] = mapped_column(MONEY)
    maximum: Mapped[Decimal] = mapped_column(MONEY)
    basis: Mapped[str] = mapped_column(String(40), default="MONTHLY_BASIC")
    currency: Mapped[str] = mapped_column(String(3), default="IDR")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_reference: Mapped[str | None] = mapped_column(Text)


class Employee(Record, Base):
    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("company_id", "employee_code"),
        ForeignKeyConstraint(
            ["company_id", "location_id"], ["company_locations.company_id", "company_locations.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "salary_grade_id"], ["salary_grades.company_id", "salary_grades.id"]
        ),
        CheckConstraint("weekly_hours >= 0 AND experience >= 0 AND version > 0", name="values"),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    employee_code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(200))
    job_position_id: Mapped[UUID] = mapped_column(ForeignKey("job_positions.id"))
    job_level_id: Mapped[UUID] = mapped_column(ForeignKey("job_levels.id"))
    salary_grade_id: Mapped[UUID | None]
    location_id: Mapped[UUID]
    employment_status: Mapped[str] = mapped_column(String(40))
    join_date: Mapped[date] = mapped_column(Date)
    weekly_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    experience: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    education: Mapped[str | None] = mapped_column(String(200))
    certifications: Mapped[list] = mapped_column(JSONB, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ScoringWeight(Record, Effective, Base):
    __tablename__ = "scoring_weights"
    __table_args__ = (
        Index("ix_weights_scope_effective", "company_id", "job_position_id", "effective_start"),
        UniqueConstraint("company_id", "weight_version"),
        CheckConstraint(
            "performance + competency + responsibility + experience + contribution = 100",
            name="total",
        ),
        CheckConstraint(
            "performance BETWEEN 0 AND 100 AND competency BETWEEN 0 AND 100 AND "
            "responsibility BETWEEN 0 AND 100 AND experience BETWEEN 0 AND 100 AND "
            "contribution BETWEEN 0 AND 100",
            name="range",
        ),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
        CheckConstraint("approval_status IN ('DRAFT','APPROVED')", name="approval"),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    job_position_id: Mapped[UUID] = mapped_column(ForeignKey("job_positions.id"))
    weight_version: Mapped[str] = mapped_column(String(100))
    rubric_version: Mapped[str] = mapped_column(String(100))
    performance: Mapped[Decimal] = mapped_column(SCORE)
    competency: Mapped[Decimal] = mapped_column(SCORE)
    responsibility: Mapped[Decimal] = mapped_column(SCORE)
    experience: Mapped[Decimal] = mapped_column(SCORE)
    contribution: Mapped[Decimal] = mapped_column(SCORE)
    approval_status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    approval_reference: Mapped[str | None] = mapped_column(Text)


class EmployeeAssessment(Record, Base):
    __tablename__ = "employee_assessments"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        UniqueConstraint("employee_id", "period_start", "period_end", "rubric_version"),
        CheckConstraint("period_start <= period_end", name="period"),
        CheckConstraint(
            "performance BETWEEN 0 AND 100 AND competency BETWEEN 0 AND 100 AND "
            "responsibility BETWEEN 0 AND 100 AND experience BETWEEN 0 AND 100 AND "
            "contribution BETWEEN 0 AND 100",
            name="scores",
        ),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    employee_id: Mapped[UUID] = mapped_column(index=True)
    evaluator_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    performance: Mapped[Decimal] = mapped_column(SCORE)
    competency: Mapped[Decimal] = mapped_column(SCORE)
    responsibility: Mapped[Decimal] = mapped_column(SCORE)
    experience: Mapped[Decimal] = mapped_column(SCORE)
    contribution: Mapped[Decimal] = mapped_column(SCORE)
    rubric_version: Mapped[str] = mapped_column(String(100))
    evidence: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)


class EmployeeSalary(Record, Base):
    __tablename__ = "employee_salaries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        UniqueConstraint("employee_id", "effective_date"),
        CheckConstraint(
            "basic_salary >= 0 AND fixed_allowance >= 0 AND variable_allowance >= 0 AND annual_bonus >= 0",
            name="nonnegative",
        ),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    employee_id: Mapped[UUID] = mapped_column(index=True)
    effective_date: Mapped[date] = mapped_column(Date)
    basic_salary: Mapped[Decimal] = mapped_column(MONEY)
    fixed_allowance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    variable_allowance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    annual_bonus: Mapped[Decimal] = mapped_column(MONEY, default=0)
    last_raise_pct: Mapped[Decimal | None] = mapped_column(PERCENT)
    last_review_date: Mapped[date | None] = mapped_column(Date)


class RegionalMinimumWage(Record, Effective, Base):
    __tablename__ = "regional_minimum_wages"
    __table_args__ = (
        Index("ix_wages_scope_effective", "region_id", "type", "effective_start"),
        CheckConstraint("amount >= 0", name="amount"),
        CheckConstraint("type IN ('UMP','UMK','UMSK')", name="type"),
        CheckConstraint("verification_status IN ('UNVERIFIED','VERIFIED')", name="verification"),
        CheckConstraint("NOT synthetic OR verification_status = 'UNVERIFIED'", name="synthetic"),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
    )
    region_id: Mapped[UUID] = mapped_column(ForeignKey("regions.id"), index=True)
    sector: Mapped[str | None] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    year: Mapped[int] = mapped_column(Integer)
    source_url: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(String(100))
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class SalaryBenchmark(Record, Effective, Base):
    __tablename__ = "salary_benchmarks"
    __table_args__ = (
        CheckConstraint("sample_size > 0", name="sample_size"),
        CheckConstraint("amount >= 0 AND percentile BETWEEN 0 AND 100", name="values"),
        CheckConstraint("verification_status IN ('UNVERIFIED','VERIFIED')", name="verification"),
        CheckConstraint("NOT synthetic OR verification_status = 'UNVERIFIED'", name="synthetic"),
        CheckConstraint("effective_end IS NULL OR effective_start <= effective_end", name="period"),
        Index("ix_benchmark_context", "industry", "job_position_id", "job_level_id", "region_id"),
    )
    industry: Mapped[str] = mapped_column(String(100))
    job_position_id: Mapped[UUID] = mapped_column(ForeignKey("job_positions.id"))
    job_level_id: Mapped[UUID] = mapped_column(ForeignKey("job_levels.id"))
    region_id: Mapped[UUID] = mapped_column(ForeignKey("regions.id"))
    currency: Mapped[str] = mapped_column(String(3), default="IDR")
    basis: Mapped[str] = mapped_column(String(40), default="MONTHLY_BASIC")
    percentile: Mapped[Decimal] = mapped_column(SCORE)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    period: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(String(100))
    sample_size: Mapped[int] = mapped_column(Integer)
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class SalaryRecommendation(Record, Base):
    __tablename__ = "salary_recommendations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        CheckConstraint("status IN ('READY','REVIEW_REQUIRED','INSUFFICIENT_DATA')", name="status"),
        CheckConstraint("version > 0", name="version"),
    )
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    employee_id: Mapped[UUID] = mapped_column(index=True)
    input_snapshot: Mapped[dict] = mapped_column(JSONB)
    output: Mapped[dict] = mapped_column(JSONB)
    input_version: Mapped[str] = mapped_column(String(64))
    engine_version: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class IdempotencyRecord(Record, Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("company_id", "actor_id", "operation", "key"),)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(150))
    key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict | None] = mapped_column(JSONB)


class AuditLog(Record, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"), index=True)
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[UUID]
    request_id: Mapped[str] = mapped_column(String(100), index=True)
    change_metadata: Mapped[dict] = mapped_column(JSONB)
