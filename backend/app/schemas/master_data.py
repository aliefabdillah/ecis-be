from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, HttpUrl, model_validator

from app.schemas.common import (
    Code,
    EffectiveSchema,
    Name,
    NonnegativeMoney,
    RecordOut,
    Schema,
    Score,
)


class RegionCreate(Schema):
    code: str = Field(min_length=1, max_length=30)
    name: Name
    kind: Literal["PROVINCE", "CITY", "REGENCY"]
    parent_id: UUID | None = None
    synthetic: bool = False

    @model_validator(mode="after")
    def parent(self):
        if (self.kind == "PROVINCE") != (self.parent_id is None):
            raise ValueError("Only provinces have no parent")
        return self


class RegionOut(RegionCreate, RecordOut):
    pass


class NamedCreate(Schema):
    code: Code
    name: Name


class NamedOut(NamedCreate, RecordOut):
    pass


class Reference(EffectiveSchema):
    verification_status: Literal["UNVERIFIED", "VERIFIED"] = "UNVERIFIED"
    synthetic: bool = False

    @model_validator(mode="after")
    def synthetic_reference(self):
        if self.synthetic and self.verification_status == "VERIFIED":
            raise ValueError("Synthetic references cannot be verified")
        return self


class WageCreate(Reference):
    verification_status: Literal["UNVERIFIED", "VERIFIED"] = "VERIFIED"
    region_id: UUID
    sector: Code | None = None
    type: Literal["UMP", "UMK", "UMSK"]
    amount: NonnegativeMoney
    year: int = Field(ge=1900, le=9999)
    source_url: HttpUrl
    source_version: Code


class WagePatch(Schema):
    effective_start: date | None = None
    effective_end: date | None = None
    verification_status: Literal["UNVERIFIED", "VERIFIED"] | None = None
    synthetic: bool | None = None
    region_id: UUID | None = None
    sector: Code | None = None
    type: Literal["UMP", "UMK", "UMSK"] | None = None
    amount: NonnegativeMoney | None = None
    year: int | None = Field(default=None, ge=1900, le=9999)
    source_url: HttpUrl | None = None
    source_version: Code | None = None


class WageOut(WageCreate, RecordOut):
    pass


class BenchmarkCreate(Reference):
    verification_status: Literal["UNVERIFIED", "VERIFIED"] = "VERIFIED"
    industry: Code
    job_position_id: UUID
    job_level_id: UUID
    region_id: UUID
    currency: Literal["IDR"] = "IDR"
    basis: Literal["MONTHLY_BASIC", "ANNUAL_BASIC", "MONTHLY_TOTAL"] = "MONTHLY_BASIC"
    percentile: Score
    amount: NonnegativeMoney
    period: Code
    source: HttpUrl
    source_version: Code
    sample_size: int = Field(ge=1)


class BenchmarkOut(BenchmarkCreate, RecordOut):
    pass


class WageRuleCreate(Reference):
    verification_status: Literal["UNVERIFIED", "VERIFIED"] = "VERIFIED"
    region_id: UUID
    sector: Code | None = None
    employment_status: Literal["PERMANENT", "CONTRACT", "PART_TIME", "PROBATION"]
    min_weekly_hours: Decimal = Field(ge=0, le=168, decimal_places=2)
    max_weekly_hours: Decimal = Field(ge=0, le=168, decimal_places=2)
    min_tenure_months: int = Field(default=0, ge=0)
    max_tenure_months: int | None = Field(default=None, ge=0)
    wage_type: Literal["UMP", "UMK", "UMSK"]
    components: Literal["BASIC", "BASIC_FIXED"]
    approval_status: Literal["DRAFT", "APPROVED"] = "APPROVED"
    approval_reference: str | None = Field(
        default="AUTO-APPROVED", min_length=1, max_length=2000
    )
    source_url: HttpUrl
    rule_version: Code

    @model_validator(mode="after")
    def conditions(self):
        if self.min_weekly_hours > self.max_weekly_hours:
            raise ValueError("Invalid weekly hours interval")
        if self.max_tenure_months is not None and self.max_tenure_months < self.min_tenure_months:
            raise ValueError("Invalid tenure interval")
        if self.approval_status == "APPROVED" and (
            not self.approval_reference or self.verification_status != "VERIFIED" or self.synthetic
        ):
            raise ValueError("Approved applicability requires verified evidence")
        return self


class WageRuleOut(WageRuleCreate, RecordOut):
    pass
