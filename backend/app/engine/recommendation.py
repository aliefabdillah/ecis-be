from datetime import date
from decimal import Decimal, localcontext

from pydantic import Field

from app.engine.employee_scoring import calculate_score
from app.engine.financial_analysis import available_raise_budget, money
from app.engine.simulation import simulate
from app.engine.wage_validation import applicable_basic_floor
from app.schemas.common import Schema
from app.schemas.company import CompanyOut, FinancialOut, GradeOut, LocationOut, PolicyOut
from app.schemas.employee import AssessmentOut, Criteria, EmployeeOut, SalaryOut, WeightOut
from app.schemas.master_data import BenchmarkOut, WageOut, WageRuleOut
from app.schemas.recommendation import (
    PlacementBasis,
    RecommendationResult,
    SalaryRange,
    SourceRef,
)

ENGINE_VERSION = "ecis-rules-0.3.0"


class EngineInput(Schema):
    as_of_date: date
    company: CompanyOut
    employee: EmployeeOut
    location: LocationOut
    financial: FinancialOut
    assessment: AssessmentOut | None = None
    placement_basis: PlacementBasis = "ASSESSMENT"
    salary: SalaryOut | None
    grade: GradeOut | None
    policies: list[PolicyOut]
    weights: list[WeightOut]
    benchmarks: list[BenchmarkOut] = Field(default_factory=list)
    wages: list[WageOut]
    wage_rules: list[WageRuleOut]


def active(record, as_of: date):
    return record.effective_start <= as_of and (
        record.effective_end is None or as_of <= record.effective_end
    )


def source(kind: str, record, version=None, url=None):
    return SourceRef(
        kind=kind,
        id=record.id,
        version=str(version) if version is not None else None,
        source=str(url) if url is not None else None,
        verification_status=getattr(record, "verification_status", None),
        synthetic=getattr(record, "synthetic", False),
    )


def recommend(inputs: EngineInput, input_version: str) -> RecommendationResult:
    with localcontext() as context:
        context.prec = 40
        return _recommend(inputs, input_version)


def _recommend(i: EngineInput, input_version: str) -> RecommendationResult:
    result = RecommendationResult(
        engine_version=ENGINE_VERSION,
        input_version=input_version,
        placement_basis=i.placement_basis,
        status="REVIEW_REQUIRED",
    )
    missing = []
    conflicts = []
    result.source_refs = [
        source("company", i.company, i.company.version),
        source("employee", i.employee, i.employee.version),
        source("location", i.location),
        source("financial", i.financial),
    ]
    if i.assessment:
        result.source_refs.append(source("assessment", i.assessment, i.assessment.rubric_version))
    policies = [p for p in i.policies if active(p, i.as_of_date)]
    policy = policies[0] if len(policies) == 1 else None
    if not policies:
        missing.append("COMPENSATION_POLICY_MISSING")
    elif policy is None:
        conflicts.append("COMPENSATION_POLICY_AMBIGUOUS")
    if i.placement_basis == "ASSESSMENT":
        if i.assessment is None:
            missing.append("ASSESSMENT_MISSING")
        else:
            weights = [
                w
                for w in i.weights
                if active(w, i.as_of_date)
                and w.job_position_id == i.employee.job_position_id
                and w.rubric_version == i.assessment.rubric_version
            ]
            weight = weights[0] if len(weights) == 1 else None
            if not weights:
                missing.append("SCORING_WEIGHTS_MISSING")
            elif weight is None:
                conflicts.append("SCORING_WEIGHTS_AMBIGUOUS")
            else:
                scores = Criteria.model_validate(i.assessment, from_attributes=True)
                values = Criteria.model_validate(weight, from_attributes=True)
                scored = calculate_score(scores, values)
                result.score, result.breakdown = scored.score, scored.breakdown
                result.weight_version = weight.weight_version
                result.source_refs.append(source("weights", weight, weight.weight_version))
                if weight.approval_status != "APPROVED":
                    conflicts.append("SCORING_RULE_UNAPPROVED")
    if i.salary:
        result.current_salary = i.salary.basic_salary
        result.source_refs.append(source("salary", i.salary))
    else:
        missing.append("CURRENT_SALARY_MISSING")
    grade = i.grade
    if grade is None or not active(grade, i.as_of_date):
        missing.append("ACTIVE_SALARY_GRADE_MISSING")
        grade = None
    elif (
        grade.job_position_id != i.employee.job_position_id
        or grade.job_level_id != i.employee.job_level_id
    ):
        conflicts.append("SALARY_GRADE_CONTEXT_MISMATCH")
        grade = None
    else:
        result.source_refs.append(source("grade", grade))
        if not grade.approved:
            conflicts.append("SALARY_GRADE_UNAPPROVED")
    if i.company.synthetic:
        conflicts.append("SYNTHETIC_COMPANY")
    if i.employee.join_date > i.as_of_date:
        conflicts.append("EMPLOYEE_NOT_YET_JOINED")
    if not i.financial.payroll_includes_active_employees:
        conflicts.append("PAYROLL_INCLUSION_UNCONFIRMED")
    if i.financial.annual_net_profit < 0:
        conflicts.append("NEGATIVE_NET_PROFIT")
    if i.financial.cash_flow is not None and i.financial.cash_flow < 0:
        conflicts.append("NEGATIVE_CASH_FLOW")
    if policy:
        result.rule_version = policy.rule_version
        result.source_refs.append(source("policy", policy, policy.rule_version))
        if grade:
            minimum = max(grade.minimum, policy.internal_minimum or Decimal("0"))
            if minimum <= grade.maximum:
                result.fair_range = SalaryRange(minimum=minimum, maximum=grade.maximum)
            else:
                conflicts.append("INTERNAL_MINIMUM_EXCEEDS_GRADE_MAXIMUM")
        if policy.placement_status != "APPROVED":
            conflicts.append("SALARY_PLACEMENT_UNAPPROVED")
        if not policy.equity_approved:
            conflicts.append("INTERNAL_EQUITY_POLICY_UNAPPROVED")
        if not policy.capacity_approved:
            conflicts.append("CAPACITY_POLICY_UNAPPROVED")
        rules = [r for r in i.wage_rules if r.id == policy.wage_rule_id]
        rule = rules[0] if len(rules) == 1 else None
        if rule:
            result.source_refs.append(source("wage_rule", rule, rule.rule_version, rule.source_url))
        if i.salary:
            floor, wage, issue = applicable_basic_floor(
                rule, i.wages, i.employee, i.location, i.salary, i.company.industry, i.as_of_date
            )
            if issue:
                conflicts.append(issue)
            if wage:
                result.source_refs.append(
                    source("wage", wage, wage.source_version, wage.source_url)
                )
            if floor is not None:
                if result.fair_range:
                    if floor > result.fair_range.maximum:
                        conflicts.append("REGULATORY_FLOOR_EXCEEDS_FAIR_BAND")
                    else:
                        result.fair_range.minimum = max(result.fair_range.minimum, floor)
                if i.salary.basic_salary < floor:
                    conflicts.append("CURRENT_WAGE_BELOW_APPLICABLE_FLOOR")
            if policy.capacity_approved and i.financial.payroll_includes_active_employees:
                available = available_raise_budget(i.financial, policy.annual_raise_budget)
                result.affordable_salary = money(
                    max(Decimal("0"), i.salary.basic_salary + available / 12)
                )
                if available < 0:
                    conflicts.append("EXISTING_BUDGET_DEFICIT")
                if result.fair_range and result.affordable_salary < result.fair_range.minimum:
                    conflicts.append("FAIR_BAND_EXCEEDS_CAPACITY")
    else:
        conflicts.append("WAGE_APPLICABILITY_UNVERIFIED")
    blocking = [
        issue
        for issue in conflicts
        if issue not in {"EXISTING_BUDGET_DEFICIT", "FAIR_BAND_EXCEEDS_CAPACITY"}
    ]
    if (
        not missing
        and not blocking
        and policy
        and i.salary
        and result.fair_range
        and grade
        and (i.placement_basis == "GRADE_MIDPOINT" or result.score is not None)
    ):
        fair = result.fair_range
        if i.placement_basis == "GRADE_MIDPOINT":
            candidate = money(max(fair.minimum, grade.midpoint))
        else:
            candidate = money(fair.minimum + result.score / 100 * (fair.maximum - fair.minimum))
        if candidate < i.salary.basic_salary:
            conflicts.append("AUTOMATIC_SALARY_REDUCTION_BLOCKED")
        else:
            result.recommended_salary = candidate
            result.gap = money(candidate - i.salary.basic_salary)
            result.financial_impact = simulate(
                i.financial,
                i.salary.basic_salary,
                candidate,
                annual_raise_budget=policy.annual_raise_budget,
            )
            conflicts.extend(result.financial_impact.warnings)
            if policy.max_regular_raise_pct is not None:
                if i.salary.basic_salary == 0:
                    conflicts.append("RAISE_PERCENTAGE_UNDEFINED_FOR_ZERO_SALARY")
                elif result.gap / i.salary.basic_salary * 100 > policy.max_regular_raise_pct:
                    conflicts.append("REGULAR_RAISE_POLICY_EXCEEDED")
            result.reasons.append(
                "Grade midpoint placement within the validated fair band."
                if i.placement_basis == "GRADE_MIDPOINT"
                else "Approved linear placement within the validated fair band."
            )
    result.warnings = sorted(set(missing + conflicts))
    result.reasons.extend(
        [
            "Fair value and company affordability are evaluated separately.",
            "Analysis does not approve compensation or modify salary records.",
            "Financial impact estimates basic salary only; no THR, taxes or benefits are added.",
        ]
    )
    result.status = "INSUFFICIENT_DATA" if missing else "REVIEW_REQUIRED" if conflicts else "READY"
    return result
