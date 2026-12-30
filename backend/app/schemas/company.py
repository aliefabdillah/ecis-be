from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import (
    CalculatedMoney,
    Code,
    EffectiveSchema,
    Money,
    Name,
    NonnegativeMoney,
    Percent,
    RecordOut,
    Schema,
    Score,
)


class CompanyCreate(Schema):
    name: Name
    industry: Code
    subindustry: Code | None = None
    employee_count: int = Field(ge=0, le=100_000_000)
    established_year: int | None = Field(default=None, ge=1000, le=9999)
    company_size: str = Field(min_length=1, max_length=50)
    branch_count: int = Field(default=1, ge=0)
    business_model: Name | None = None


class CompanyProvisionCreate(CompanyCreate):
    """Platform-superadmin payload used to connect the new company to an admin."""

    admin_user_id: UUID | None = None


class CompanyOut(CompanyCreate, RecordOut):
    version: int
    synthetic: bool
    active: bool = True


class CompanyPatch(Schema):
    version: int = Field(ge=1)
    name: Name | None = None
    industry: Code | None = None
    subindustry: Code | None = None
    employee_count: int | None = Field(default=None, ge=0, le=100_000_000)
    established_year: int | None = Field(default=None, ge=1000, le=9999)
    company_size: str | None = Field(default=None, min_length=1, max_length=50)
    branch_count: int | None = Field(default=None, ge=0)
    business_model: Name | None = None


class LocationCreate(Schema):
    province_id: UUID
    city_id: UUID | None = None
    name: Name
    work_mode: Literal["ONSITE", "HYBRID", "REMOTE"]


class LocationPatch(Schema):
    province_id: UUID | None = None
    city_id: UUID | None = None
    name: Name | None = None
    work_mode: Literal["ONSITE", "HYBRID", "REMOTE"] | None = None


class LocationOut(LocationCreate, RecordOut):
    company_id: UUID


class FinancialCreate(Schema):
    period_start: date
    period_end: date
    annual_revenue: NonnegativeMoney
    annual_net_profit: Money
    monthly_payroll: NonnegativeMoney
    annual_payroll_budget: NonnegativeMoney
    cash_flow: Money | None = None
    operating_cost: NonnegativeMoney
    growth: Percent | None = None
    projected_revenue: NonnegativeMoney | None = None
    committed_annual_raises: NonnegativeMoney = Decimal("0")
    payroll_includes_active_employees: bool = False
    basis: Literal["MONTHLY_BASIC", "MONTHLY_TOTAL"] = "MONTHLY_BASIC"

    @model_validator(mode="after")
    def valid_period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end must not precede period_start")
        return self


class FinancialPatch(Schema):
    period_start: date | None = None
    period_end: date | None = None
    annual_revenue: NonnegativeMoney | None = None
    annual_net_profit: Money | None = None
    monthly_payroll: NonnegativeMoney | None = None
    annual_payroll_budget: NonnegativeMoney | None = None
    cash_flow: Money | None = None
    operating_cost: NonnegativeMoney | None = None
    growth: Percent | None = None
    projected_revenue: NonnegativeMoney | None = None
    committed_annual_raises: NonnegativeMoney | None = None
    payroll_includes_active_employees: bool | None = None
    basis: Literal["MONTHLY_BASIC", "MONTHLY_TOTAL"] | None = None


class FinancialOut(FinancialCreate, RecordOut):
    company_id: UUID


class FinancialMetrics(Schema):
    annualized_payroll: CalculatedMoney
    net_profit_margin: Decimal | None
    payroll_to_revenue_ratio: Decimal | None
    revenue_per_employee: CalculatedMoney | None
    profit_per_employee: CalculatedMoney | None
    remaining_payroll_budget: CalculatedMoney


class MetricsOut(FinancialMetrics):
    company_id: UUID
    financial_period_id: UUID
    basis: str


class PolicyCreate(EffectiveSchema):
    internal_minimum: NonnegativeMoney | None = None
    target_percentile: Score | None = None
    lower_percentile: Score
    upper_percentile: Score
    review_cycle: Code
    max_regular_raise_pct: Percent | None = Field(default=None, ge=0)
    annual_raise_budget: NonnegativeMoney | None = None
    rule_version: Code
    placement_status: Literal["DRAFT", "APPROVED"] = "DRAFT"
    placement_formula: Literal["LINEAR"] = "LINEAR"
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    capacity_approved: bool = False
    equity_approved: bool = False
    proration: Literal["UNCONFIGURED", "FULL_MONTHS"] = "UNCONFIGURED"
    wage_rule_id: UUID | None = None

    @model_validator(mode="after")
    def approval(self):
        if self.lower_percentile >= self.upper_percentile:
            raise ValueError("lower_percentile must be smaller than upper_percentile")
        if (
            self.placement_status == "APPROVED"
            or self.capacity_approved
            or self.equity_approved
            or self.proration != "UNCONFIGURED"
        ) and not self.approval_reference:
            raise ValueError("Approved policies require an approval reference")
        return self


class PolicyPatch(Schema):
    effective_start: date | None = None
    effective_end: date | None = None
    internal_minimum: NonnegativeMoney | None = None
    target_percentile: Score | None = None
    lower_percentile: Score | None = None
    upper_percentile: Score | None = None
    review_cycle: Code | None = None
    max_regular_raise_pct: Percent | None = Field(default=None, ge=0)
    annual_raise_budget: NonnegativeMoney | None = None
    rule_version: Code | None = None
    placement_status: Literal["DRAFT", "APPROVED"] | None = None
    placement_formula: Literal["LINEAR"] | None = None
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)
    capacity_approved: bool | None = None
    equity_approved: bool | None = None
    proration: Literal["UNCONFIGURED", "FULL_MONTHS"] | None = None
    wage_rule_id: UUID | None = None


class PolicyOut(PolicyCreate, RecordOut):
    company_id: UUID


class GradeCreate(EffectiveSchema):
    code: Code
    job_position_id: UUID
    job_level_id: UUID
    minimum: NonnegativeMoney
    midpoint: NonnegativeMoney
    maximum: NonnegativeMoney
    basis: Literal["MONTHLY_BASIC"] = "MONTHLY_BASIC"
    currency: Literal["IDR"] = "IDR"
    approved: bool = False
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def valid_band(self):
        if not self.minimum <= self.midpoint <= self.maximum:
            raise ValueError("Expected minimum <= midpoint <= maximum")
        if self.approved and not self.approval_reference:
            raise ValueError("Approved grades require an approval reference")
        return self


class GradePatch(Schema):
    effective_start: date | None = None
    effective_end: date | None = None
    code: Code | None = None
    job_position_id: UUID | None = None
    job_level_id: UUID | None = None
    minimum: NonnegativeMoney | None = None
    midpoint: NonnegativeMoney | None = None
    maximum: NonnegativeMoney | None = None
    basis: Literal["MONTHLY_BASIC"] | None = None
    currency: Literal["IDR"] | None = None
    approved: bool | None = None
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)


class GradeOut(GradeCreate, RecordOut):
    company_id: UUID
