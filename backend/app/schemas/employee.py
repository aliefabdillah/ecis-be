from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import (
    Code,
    EffectiveSchema,
    Name,
    NonnegativeMoney,
    Percent,
    RecordOut,
    Schema,
    Score,
)


class EmployeeCreate(Schema):
    company_id: UUID
    employee_code: Code
    name: Name
    department: Name
    job_position_id: UUID
    job_level_id: UUID
    salary_grade_id: UUID | None = None
    location_id: UUID
    employment_status: Literal["PERMANENT", "CONTRACT", "PART_TIME", "PROBATION"]
    join_date: date
    weekly_hours: Decimal = Field(ge=0, le=168, max_digits=6, decimal_places=2)
    experience: Decimal = Field(ge=0, le=100, max_digits=6, decimal_places=2)
    education: Name | None = None
    certifications: list[Name] = Field(default_factory=list, max_length=100)


class EmployeeOut(EmployeeCreate, RecordOut):
    version: int


class EmployeePatch(Schema):
    version: int = Field(ge=1)
    employee_code: Code | None = None
    name: Name | None = None
    department: Name | None = None
    job_position_id: UUID | None = None
    job_level_id: UUID | None = None
    salary_grade_id: UUID | None = None
    location_id: UUID | None = None
    employment_status: Literal["PERMANENT", "CONTRACT", "PART_TIME", "PROBATION"] | None = None
    join_date: date | None = None
    weekly_hours: Decimal | None = Field(default=None, ge=0, le=168, max_digits=6, decimal_places=2)
    experience: Decimal | None = Field(default=None, ge=0, le=100, max_digits=6, decimal_places=2)
    education: Name | None = None
    certifications: list[Name] | None = Field(default=None, max_length=100)


class Criteria(Schema):
    performance: Score
    competency: Score
    responsibility: Score
    experience: Score
    contribution: Score


class AssessmentCreate(Criteria):
    period_start: date
    period_end: date
    rubric_version: Code
    evidence: str = Field(min_length=1, max_length=10000)
    details: dict[str, str] = Field(default_factory=dict, max_length=100)

    @model_validator(mode="after")
    def period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end must not precede period_start")
        return self


class AssessmentPatch(Schema):
    period_start: date | None = None
    period_end: date | None = None
    performance: Score | None = None
    competency: Score | None = None
    responsibility: Score | None = None
    experience: Score | None = None
    contribution: Score | None = None
    rubric_version: Code | None = None
    evidence: str | None = Field(default=None, min_length=1, max_length=10000)
    details: dict[str, str] | None = Field(default=None, max_length=100)


class AssessmentOut(AssessmentCreate, RecordOut):
    company_id: UUID
    employee_id: UUID
    evaluator_id: UUID


class WeightCreate(Criteria, EffectiveSchema):
    job_position_id: UUID
    weight_version: Code
    rubric_version: Code
    approval_status: Literal["DRAFT", "APPROVED"] = "DRAFT"
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def total(self):
        total = sum(getattr(self, key) for key in Criteria.model_fields)
        if total != Decimal("100"):
            raise ValueError("Weights must total exactly 100")
        if self.approval_status == "APPROVED" and not self.approval_reference:
            raise ValueError("Approved weights require an approval reference")
        return self


class WeightPatch(Schema):
    effective_start: date | None = None
    effective_end: date | None = None
    performance: Score | None = None
    competency: Score | None = None
    responsibility: Score | None = None
    experience: Score | None = None
    contribution: Score | None = None
    job_position_id: UUID | None = None
    weight_version: Code | None = None
    rubric_version: Code | None = None
    approval_status: Literal["DRAFT", "APPROVED"] | None = None
    approval_reference: str | None = Field(default=None, min_length=1, max_length=2000)


class WeightOut(WeightCreate, RecordOut):
    company_id: UUID


class SalaryCreate(Schema):
    effective_date: date
    basic_salary: NonnegativeMoney
    fixed_allowance: NonnegativeMoney = Decimal("0")
    variable_allowance: NonnegativeMoney = Decimal("0")
    annual_bonus: NonnegativeMoney = Decimal("0")
    last_raise_pct: Percent | None = None
    last_review_date: date | None = None


class SalaryPatch(Schema):
    effective_date: date | None = None
    basic_salary: NonnegativeMoney | None = None
    fixed_allowance: NonnegativeMoney | None = None
    variable_allowance: NonnegativeMoney | None = None
    annual_bonus: NonnegativeMoney | None = None
    last_raise_pct: Percent | None = None
    last_review_date: date | None = None


class SalaryOut(SalaryCreate, RecordOut):
    company_id: UUID
    employee_id: UUID


class ScorePart(Schema):
    criterion: str
    score: Decimal
    weight: Decimal
    contribution: Decimal


class ScoreResult(Schema):
    score: Decimal
    breakdown: list[ScorePart]
