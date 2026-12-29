from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.engine.employee_scoring import calculate_score
from app.engine.financial_analysis import financial_metrics
from app.engine.simulation import simulate
from app.schemas.company import FinancialCreate
from app.schemas.employee import Criteria

D = Decimal


@pytest.fixture
def financial():
    return FinancialCreate(
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        annual_revenue=D("25000000000"),
        annual_net_profit=D("3000000000"),
        monthly_payroll=D("600000000"),
        annual_payroll_budget=D("8000000000"),
        operating_cost=D("22000000000"),
    )


def test_financial_fixture(financial):
    metrics = financial_metrics(financial, 75)
    assert metrics.net_profit_margin == D("12")
    assert metrics.annualized_payroll == D("7200000000")
    assert metrics.payroll_to_revenue_ratio == D("28.8")
    assert metrics.remaining_payroll_budget == D("800000000")
    assert metrics.revenue_per_employee == D("333333333.33")


def test_simulation_fixture(financial):
    impact = simulate(financial, D("7500000"), D("8500000"))
    assert impact.monthly_salary_delta == D("1000000")
    assert impact.annualized_salary_delta == D("12000000")
    assert impact.projected_annual_payroll == D("7212000000")
    assert impact.projected_payroll_ratio == D("28.848")
    assert impact.projected_remaining_budget == D("788000000")
    assert impact.effective_period_delta is None


def test_zero_denominators_negative_profit_budget(financial):
    financial.annual_revenue = D("0")
    financial.annual_net_profit = D("-100")
    financial.annual_payroll_budget = D("0")
    metrics = financial_metrics(financial, 0)
    assert metrics.net_profit_margin is None
    assert metrics.payroll_to_revenue_ratio is None
    assert metrics.revenue_per_employee is None
    assert metrics.profit_per_employee is None
    assert metrics.remaining_payroll_budget == D("-7200000000")
    assert financial_metrics(financial, 2).profit_per_employee == D("-50.00")


def test_weights_fixture():
    scores = Criteria(
        performance=92, competency=85, responsibility=85, experience=80, contribution=90
    )
    weights = Criteria(
        performance=30, competency=25, responsibility=20, experience=15, contribution=10
    )
    result = calculate_score(scores, weights)
    assert result.score == D("86.85")
    assert sum(row.contribution for row in result.breakdown) == result.score
    weights.contribution = D("9")
    with pytest.raises(ValueError, match="100"):
        calculate_score(scores, weights)


@pytest.mark.parametrize("value", [-1, 101, None, "NaN", "Infinity"])
def test_invalid_score(value):
    with pytest.raises(ValidationError):
        Criteria(
            performance=value, competency=85, responsibility=85, experience=80, contribution=90
        )


def test_missing_score():
    with pytest.raises(ValidationError):
        Criteria(performance=92, competency=85, responsibility=85, experience=80)


def test_proration_and_deficit(financial):
    impact = simulate(
        financial, D("7500000"), D("8500000"), date(2026, 10, 1), "FULL_MONTHS", D("5000000")
    )
    assert impact.effective_months == 3
    assert impact.effective_period_delta == D("3000000")
    assert "RAISE_BUDGET_EXCEEDED" in impact.warnings
    midmonth = simulate(financial, D("0"), D("100"), date(2026, 10, 15), "FULL_MONTHS")
    assert midmonth.effective_period_delta is None
    with pytest.raises(ValueError):
        simulate(financial, D("0"), D("100"), date(2027, 1, 1))


def test_large_calculated_money_is_not_truncated():
    largest = D("999999999999999999.99")
    financial = FinancialCreate(
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        annual_revenue=largest,
        annual_net_profit=D("-999999999999999999.99"),
        monthly_payroll=largest,
        annual_payroll_budget=largest,
        operating_cost=largest,
    )
    metrics = financial_metrics(financial, 1)
    assert metrics.annualized_payroll == D("11999999999999999999.88")
    assert metrics.remaining_payroll_budget == D("-10999999999999999999.89")
    impact = simulate(financial, D("0"), largest)
    assert impact.annualized_salary_delta == D("11999999999999999999.88")
    assert impact.projected_annual_payroll == D("23999999999999999999.76")


@pytest.mark.parametrize("value", [1.5, True, "NaN", "Infinity", "1000000000000000000.00"])
def test_invalid_money(financial, value):
    payload = financial.model_dump()
    payload["annual_revenue"] = value
    with pytest.raises(ValidationError):
        FinancialCreate.model_validate(payload)
