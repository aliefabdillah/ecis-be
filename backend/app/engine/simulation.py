import calendar
from datetime import date
from decimal import Decimal, localcontext

from app.engine.financial_analysis import money, ratio
from app.schemas.company import FinancialCreate
from app.schemas.recommendation import FinancialImpact


def simulate(
    financial: FinancialCreate,
    current_salary: Decimal,
    proposed_salary: Decimal,
    effective_date: date | None = None,
    proration: str = "UNCONFIGURED",
    annual_raise_budget: Decimal | None = None,
) -> FinancialImpact:
    if current_salary < 0 or proposed_salary < 0:
        raise ValueError("Salaries cannot be negative")
    if effective_date and not financial.period_start <= effective_date <= financial.period_end:
        raise ValueError("effective_date is outside the financial period")
    with localcontext() as ctx:
        ctx.prec = 40
        monthly_delta = money(proposed_salary - current_salary)
        annual_delta = money(monthly_delta * 12)
        projected = money(financial.monthly_payroll * 12 + annual_delta)
        remaining = money(financial.annual_payroll_budget - projected)
        raise_remaining = (
            money(annual_raise_budget - financial.committed_annual_raises - annual_delta)
            if annual_raise_budget is not None
            else None
        )
        warnings = []
        if remaining < 0:
            warnings.append("PAYROLL_BUDGET_EXCEEDED")
        if raise_remaining is not None and raise_remaining < 0:
            warnings.append("RAISE_BUDGET_EXCEEDED")
        if monthly_delta < 0:
            warnings.append("USER_REQUESTED_REDUCTION_SCENARIO")
        months = None
        if effective_date:
            if (
                proration == "FULL_MONTHS"
                and effective_date.day == 1
                and financial.period_end.day
                == calendar.monthrange(financial.period_end.year, financial.period_end.month)[1]
            ):
                months = (
                    (financial.period_end.year - effective_date.year) * 12
                    + financial.period_end.month
                    - effective_date.month
                    + 1
                )
            else:
                warnings.append("EFFECTIVE_PERIOD_REQUIRES_APPROVED_PRORATION")
        return FinancialImpact(
            monthly_salary_delta=monthly_delta,
            annualized_salary_delta=annual_delta,
            projected_annual_payroll=projected,
            projected_payroll_ratio=ratio(projected, financial.annual_revenue),
            projected_remaining_budget=remaining,
            annual_raise_budget_remaining=raise_remaining,
            effective_months=months,
            effective_period_delta=money(monthly_delta * months) if months is not None else None,
            effective_date=effective_date,
            warnings=warnings,
        )
