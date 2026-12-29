from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.schemas.company import FinancialCreate, FinancialMetrics


def money(value: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 40
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def ratio(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    if denominator == 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 40
        return numerator / denominator * 100


def financial_metrics(financial: FinancialCreate, employee_count: int) -> FinancialMetrics:
    with localcontext() as ctx:
        ctx.prec = 40
        payroll = money(financial.monthly_payroll * 12)
        return FinancialMetrics(
            annualized_payroll=payroll,
            net_profit_margin=ratio(financial.annual_net_profit, financial.annual_revenue),
            payroll_to_revenue_ratio=ratio(payroll, financial.annual_revenue),
            revenue_per_employee=(
                money(financial.annual_revenue / employee_count) if employee_count else None
            ),
            profit_per_employee=(
                money(financial.annual_net_profit / employee_count) if employee_count else None
            ),
            remaining_payroll_budget=money(financial.annual_payroll_budget - payroll),
        )


def available_raise_budget(financial: FinancialCreate, annual_raise_budget: Decimal | None):
    available = financial.annual_payroll_budget - financial.monthly_payroll * 12
    if annual_raise_budget is not None:
        available = min(available, annual_raise_budget - financial.committed_annual_raises)
    return available
