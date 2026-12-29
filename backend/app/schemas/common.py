from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def decimal_input(value):
    if isinstance(value, (float, bool)):
        raise ValueError("Use a decimal string, not a floating-point number")
    return value


Money = Annotated[
    Decimal,
    BeforeValidator(decimal_input),
    Field(max_digits=20, decimal_places=2, allow_inf_nan=False),
]
NonnegativeMoney = Annotated[Money, Field(ge=0)]
CalculatedMoney = Annotated[
    Decimal, BeforeValidator(decimal_input), Field(decimal_places=2, allow_inf_nan=False)
]
Score = Annotated[
    Decimal, BeforeValidator(decimal_input), Field(ge=0, le=100, max_digits=7, decimal_places=4)
]
Percent = Annotated[
    Decimal,
    BeforeValidator(decimal_input),
    Field(max_digits=9, decimal_places=4, allow_inf_nan=False),
]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Code = Annotated[str, Field(min_length=1, max_length=100)]


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", str_strip_whitespace=True)


class RecordOut(Schema):
    id: UUID
    created_at: datetime


class EffectiveSchema(Schema):
    effective_start: date
    effective_end: date | None = None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.effective_end and self.effective_end < self.effective_start:
            raise ValueError("effective_end must not precede effective_start")
        return self


class Page[T](Schema):
    items: list[T]
    total: int
    limit: int
    offset: int


class FieldError(Schema):
    field: str
    message: str
    type: str


class ErrorOut(Schema):
    code: str
    message: str
    field_errors: list[FieldError]
    request_id: str | None


class HealthOut(Schema):
    status: str


class VersionRequest(Schema):
    version: int = Field(ge=1)
