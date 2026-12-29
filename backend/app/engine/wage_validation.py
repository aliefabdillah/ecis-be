from datetime import date
from decimal import Decimal

from app.schemas.company import LocationOut
from app.schemas.employee import EmployeeOut, SalaryOut
from app.schemas.master_data import WageOut, WageRuleOut


def applicable_basic_floor(
    rule: WageRuleOut | None,
    wages: list[WageOut],
    employee: EmployeeOut,
    location: LocationOut,
    salary: SalaryOut,
    sector: str,
    as_of: date,
) -> tuple[Decimal | None, WageOut | None, str | None]:
    if (
        rule is None
        or rule.approval_status != "APPROVED"
        or rule.verification_status != "VERIFIED"
        or rule.synthetic
        or not rule.approval_reference
    ):
        return None, None, "WAGE_APPLICABILITY_UNVERIFIED"
    tenure = (as_of.year - employee.join_date.year) * 12 + as_of.month - employee.join_date.month
    if as_of.day < employee.join_date.day:
        tenure -= 1
    if not (
        rule.region_id in {location.province_id, location.city_id}
        and rule.sector in {None, sector}
        and rule.employment_status == employee.employment_status
        and rule.min_weekly_hours <= employee.weekly_hours <= rule.max_weekly_hours
        and rule.min_tenure_months <= tenure
        and (rule.max_tenure_months is None or tenure <= rule.max_tenure_months)
        and rule.effective_start <= as_of
        and (rule.effective_end is None or as_of <= rule.effective_end)
    ):
        return None, None, "WAGE_RULE_CONTEXT_MISMATCH"
    matches = [
        wage
        for wage in wages
        if wage.region_id == rule.region_id
        and wage.sector == rule.sector
        and wage.type == rule.wage_type
        and wage.effective_start <= as_of
        and (wage.effective_end is None or as_of <= wage.effective_end)
        and wage.verification_status == "VERIFIED"
        and not wage.synthetic
    ]
    if len(matches) != 1:
        return None, None, "WAGE_REFERENCE_MISSING_OR_AMBIGUOUS"
    wage = matches[0]
    allowance = salary.fixed_allowance if rule.components == "BASIC_FIXED" else Decimal("0")
    return max(Decimal("0"), wage.amount - allowance), wage, None
