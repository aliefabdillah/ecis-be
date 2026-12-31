from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import CalculatedMoney, Money, NonnegativeMoney, Schema
from app.schemas.employee import ScorePart

PlacementBasis = Literal["ASSESSMENT", "GRADE_MIDPOINT"]


class GenerateContext(Schema):
    company_id: UUID
    employee_id: UUID
    assessment_id: UUID | None = None
    as_of_date: date
    financial_period_id: UUID
    placement_basis: PlacementBasis = "ASSESSMENT"

    @model_validator(mode="after")
    def assessment_required_for_basis(self):
        if self.placement_basis == "ASSESSMENT" and self.assessment_id is None:
            raise ValueError("assessment_id is required for ASSESSMENT placement")
        return self


class GenerateRequest(GenerateContext):
    input_version: str = Field(pattern=r"^[a-f0-9]{64}$")


class InputVersionOut(Schema):
    input_version: str


class SalaryRange(Schema):
    minimum: Money
    maximum: Money
    currency: Literal["IDR"] = "IDR"
    basis: Literal["MONTHLY_BASIC"] = "MONTHLY_BASIC"


class SourceRef(Schema):
    kind: str
    id: UUID
    version: str | None = None
    source: str | None = None
    verification_status: str | None = None
    synthetic: bool = False


class FinancialImpact(Schema):
    monthly_salary_delta: CalculatedMoney
    annualized_salary_delta: CalculatedMoney
    projected_annual_payroll: CalculatedMoney
    projected_payroll_ratio: Decimal | None
    projected_remaining_budget: CalculatedMoney
    annual_raise_budget_remaining: CalculatedMoney | None = None
    effective_months: int | None = None
    effective_period_delta: CalculatedMoney | None = None
    effective_date: date | None = None
    warnings: list[str] = Field(default_factory=list)
    basis: Literal["BASIC_SALARY_ONLY"] = "BASIC_SALARY_ONLY"


class RecommendationResult(Schema):
    placement_basis: PlacementBasis = "ASSESSMENT"
    score: Decimal | None = None
    breakdown: list[ScorePart] = Field(default_factory=list)
    market_range: SalaryRange | None = None
    fair_range: SalaryRange | None = None
    affordable_salary: CalculatedMoney | None = None
    recommended_salary: Money | None = None
    current_salary: Money | None = None
    gap: Money | None = None
    financial_impact: FinancialImpact | None = None
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)
    rule_version: str | None = None
    weight_version: str | None = None
    engine_version: str
    input_version: str
    status: Literal["READY", "REVIEW_REQUIRED", "INSUFFICIENT_DATA"]


class RecommendationOut(RecommendationResult):
    id: UUID
    company_id: UUID
    employee_id: UUID
    created_at: datetime
    saved_at: datetime | None
    version: int


class SimulateRequest(Schema):
    recommendation_id: UUID
    proposed_basic_salary: NonnegativeMoney
    effective_date: date


class SimulationOut(FinancialImpact):
    recommendation_id: UUID
    input_version: str
    data_basis: Literal["RECOMMENDATION_SNAPSHOT"] = "RECOMMENDATION_SNAPSHOT"


class BatchSimulateRequest(Schema):
    scenarios: list[SimulateRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        ids = [s.recommendation_id for s in self.scenarios]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate recommendation in batch")
        return self


class BatchSimulationOut(Schema):
    company_id: UUID
    results: list[SimulationOut]
    cumulative_impact: FinancialImpact
