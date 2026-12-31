from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.engine.recommendation import EngineInput, recommend
from app.schemas.company import CompanyOut, FinancialOut, GradeOut, LocationOut, PolicyOut
from app.schemas.employee import AssessmentOut, EmployeeOut, SalaryOut, WeightOut
from app.schemas.master_data import (
    BenchmarkCreate,
    BenchmarkOut,
    WageCreate,
    WageOut,
    WageRuleCreate,
    WageRuleOut,
)

D = Decimal


def record(**values):
    return {"id": uuid4(), "created_at": datetime(2026, 1, 1, tzinfo=UTC)} | values


@pytest.fixture
def inputs():
    company = CompanyOut(
        **record(
            name="Isolated test fixture",
            industry="TEST",
            employee_count=75,
            company_size="MEDIUM",
            branch_count=1,
            version=1,
            synthetic=False,
        )
    )
    province, city, position, level = uuid4(), uuid4(), uuid4(), uuid4()
    location = LocationOut(
        **record(
            company_id=company.id,
            province_id=province,
            city_id=city,
            name="Test office",
            work_mode="ONSITE",
        )
    )
    effective = {"effective_start": date(2026, 1, 1), "effective_end": date(2026, 12, 31)}
    grade = GradeOut(
        **record(
            company_id=company.id,
            code="TEST",
            job_position_id=position,
            job_level_id=level,
            minimum="7000000",
            midpoint="9000000",
            maximum="11000000",
            approved=True,
            approval_reference="Test-only approval fixture",
            **effective,
        )
    )
    employee = EmployeeOut(
        **record(
            company_id=company.id,
            employee_code="TEST",
            name="Test subject",
            department="Test",
            job_position_id=position,
            job_level_id=level,
            salary_grade_id=grade.id,
            location_id=location.id,
            employment_status="PERMANENT",
            join_date=date(2024, 1, 1),
            weekly_hours=40,
            experience=5,
            version=1,
        )
    )
    financial = FinancialOut(
        **record(
            company_id=company.id,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
            annual_revenue="25000000000",
            annual_net_profit="3000000000",
            monthly_payroll="600000000",
            annual_payroll_budget="8000000000",
            operating_cost="22000000000",
            payroll_includes_active_employees=True,
        )
    )
    assessment = AssessmentOut(
        **record(
            company_id=company.id,
            employee_id=employee.id,
            evaluator_id=uuid4(),
            period_start=date(2026, 1, 1),
            period_end=date(2026, 11, 30),
            performance=92,
            competency=85,
            responsibility=85,
            experience=80,
            contribution=90,
            rubric_version="test-v1",
            evidence="Test only",
        )
    )
    salary = SalaryOut(
        **record(
            company_id=company.id,
            employee_id=employee.id,
            effective_date=date(2026, 1, 1),
            basic_salary="7500000",
        )
    )
    weights = WeightOut(
        **record(
            company_id=company.id,
            job_position_id=position,
            weight_version="test-v1",
            rubric_version="test-v1",
            performance=30,
            competency=25,
            responsibility=20,
            experience=15,
            contribution=10,
            approval_status="APPROVED",
            approval_reference="Test-only approval",
            **effective,
        )
    )
    wage_rule = WageRuleOut(
        **record(
            region_id=city,
            employment_status="PERMANENT",
            min_weekly_hours=40,
            max_weekly_hours=40,
            wage_type="UMK",
            components="BASIC",
            approval_status="APPROVED",
            approval_reference="Test-only approval",
            verification_status="VERIFIED",
            source_url="https://example.invalid/test-only-rule",
            rule_version="test-v1",
            **effective,
        )
    )
    policy = PolicyOut(
        **record(
            company_id=company.id,
            lower_percentile=25,
            upper_percentile=75,
            review_cycle="Test",
            rule_version="test-v1",
            placement_status="APPROVED",
            approval_reference="Test-only approval",
            capacity_approved=True,
            equity_approved=True,
            proration="FULL_MONTHS",
            wage_rule_id=wage_rule.id,
            **effective,
        )
    )
    benchmarks = [
        BenchmarkOut(
            **record(
                industry="TEST",
                job_position_id=position,
                job_level_id=level,
                region_id=city,
                percentile=p,
                amount=a,
                period="2026",
                source="https://example.invalid/test-only-market",
                source_version="test-v1",
                sample_size=50,
                verification_status="VERIFIED",
                **effective,
            )
        )
        for p, a in ((25, "6500000"), (75, "12000000"))
    ]
    wage = WageOut(
        **record(
            region_id=city,
            type="UMK",
            amount="3000000",
            year=2026,
            source_url="https://example.invalid/test-only-wage",
            source_version="test-v1",
            verification_status="VERIFIED",
            **effective,
        )
    )
    return EngineInput(
        as_of_date=date(2026, 12, 1),
        company=company,
        employee=employee,
        location=location,
        financial=financial,
        assessment=assessment,
        salary=salary,
        grade=grade,
        policies=[policy],
        weights=[weights],
        benchmarks=benchmarks,
        wages=[wage],
        wage_rules=[wage_rule],
    )


def test_deterministic_approved_recommendation(inputs):
    before = inputs.model_dump_json()
    result = recommend(inputs, "a" * 64)
    assert result.status == "READY"
    assert result.score == D("86.85")
    assert result.recommended_salary == D("10474000.00")
    assert result.fair_range.minimum == D("7000000")
    assert result.fair_range.maximum == D("11000000")
    assert result.rule_version == "test-v1" and result.weight_version == "test-v1"
    assert result == recommend(inputs, "a" * 64)
    assert before == inputs.model_dump_json()


def test_grade_midpoint_does_not_require_assessment_or_weights(inputs):
    grade_only = inputs.model_copy(
        update={"assessment": None, "placement_basis": "GRADE_MIDPOINT", "weights": []}
    )

    result = recommend(grade_only, "b" * 64)

    assert result.status == "READY"
    assert result.placement_basis == "GRADE_MIDPOINT"
    assert result.score is None
    assert result.breakdown == []
    assert result.weight_version is None
    assert result.recommended_salary == D("9000000.00")
    assert "SCORING_WEIGHTS_MISSING" not in result.warnings


def test_draft_placement_has_range_without_amount(inputs):
    inputs.policies[0].placement_status = "DRAFT"
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.fair_range is not None
    assert result.recommended_salary is None


def test_missing_benchmark_is_allowed(inputs):
    inputs.benchmarks = []
    result = recommend(inputs, "a" * 64)
    assert result.status == "READY"
    assert result.market_range is None


def test_unverified_wage(inputs):
    inputs.wages[0].verification_status = "UNVERIFIED"
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.recommended_salary is None


def test_wage_input_defaults_to_verified():
    wage = WageOut(
        **record(
            region_id=uuid4(),
            type="UMK",
            amount=D("5000000"),
            year=2027,
            source_url="https://example.invalid/wage",
            source_version="2027",
            effective_start=date(2027, 1, 1),
        )
    )
    assert wage.verification_status == "VERIFIED"


def test_master_reference_inputs_default_to_verified():
    assert WageCreate.model_fields["verification_status"].default == "VERIFIED"
    assert WageRuleCreate.model_fields["verification_status"].default == "VERIFIED"
    assert BenchmarkCreate.model_fields["verification_status"].default == "VERIFIED"
    assert WageRuleCreate.model_fields["approval_status"].default == "APPROVED"
    assert WageRuleCreate.model_fields["approval_reference"].default == "AUTO-APPROVED"


def test_internal_minimum_above_grade_requires_review(inputs):
    inputs.policies[0].internal_minimum = D("16000000")
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.fair_range is None
    assert "INTERNAL_MINIMUM_EXCEEDS_GRADE_MAXIMUM" in result.warnings


def test_budget_preserves_fair_range(inputs):
    expected = recommend(inputs, "a" * 64).fair_range
    inputs.financial.annual_payroll_budget = D("7000000000")
    result = recommend(inputs, "b" * 64)
    assert result.fair_range == expected
    assert result.status == "REVIEW_REQUIRED"
    assert "EXISTING_BUDGET_DEFICIT" in result.warnings
    assert "PAYROLL_BUDGET_EXCEEDED" in result.warnings
    assert result.recommended_salary == D("10474000")


def test_no_automatic_reduction(inputs):
    inputs.salary.basic_salary = D("13000000")
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.recommended_salary is None
    assert "AUTOMATIC_SALARY_REDUCTION_BLOCKED" in result.warnings


def test_benchmark_data_is_ignored(inputs):
    inputs.benchmarks = []
    result = recommend(inputs, "a" * 64)
    assert result.status == "READY"
    assert result.market_range is None


def test_wage_conditions_and_components(inputs):
    inputs.wage_rules[0].components = "BASIC_FIXED"
    inputs.salary.fixed_allowance = D("1000000")
    inputs.wages[0].amount = D("8500000")
    result = recommend(inputs, "a" * 64)
    assert result.status == "READY"
    assert result.fair_range.minimum == D("7500000")
    inputs.employee.weekly_hours = D("20")
    assert recommend(inputs, "a" * 64).status == "REVIEW_REQUIRED"


def test_regulatory_floor_not_overridden(inputs):
    inputs.wages[0].amount = D("15000000")
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert "REGULATORY_FLOOR_EXCEEDS_FAIR_BAND" in result.warnings
    assert result.recommended_salary is None


def test_identity_and_education_do_not_affect_salary(inputs):
    baseline = recommend(inputs, "a" * 64)
    inputs.employee.name = "Different test subject"
    inputs.employee.education = "Different education"
    inputs.employee.certifications = ["Different certificate"]
    result = recommend(inputs, "a" * 64)
    assert result.score == baseline.score
    assert result.recommended_salary == baseline.recommended_salary


def test_zero_salary_supported(inputs):
    inputs.salary.basic_salary = D("0")
    inputs.wages[0].amount = D("0")
    assert recommend(inputs, "a" * 64).recommended_salary == D("10474000")


def test_negative_financial_signals_require_review(inputs):
    inputs.financial.annual_net_profit = D("-1")
    inputs.financial.cash_flow = D("-2")
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.recommended_salary is None
    assert {"NEGATIVE_NET_PROFIT", "NEGATIVE_CASH_FLOW"} <= set(result.warnings)


def test_ambiguous_benchmark_sources_are_ignored(inputs):
    inputs.benchmarks += [
        row.model_copy(update={"id": uuid4(), "source": "https://example.invalid/second-market"})
        for row in inputs.benchmarks
    ]
    result = recommend(inputs, "a" * 64)
    assert result.status == "READY"
    assert result.market_range is None
    assert result.recommended_salary is not None


def test_synthetic_company_cannot_be_ready(inputs):
    inputs.company.synthetic = True
    assert recommend(inputs, "a" * 64).status == "REVIEW_REQUIRED"


def test_ambiguous_policy_requires_review(inputs):
    inputs.policies.append(inputs.policies[0].model_copy(update={"id": uuid4()}))
    result = recommend(inputs, "a" * 64)
    assert result.status == "REVIEW_REQUIRED"
    assert result.recommended_salary is None


def test_raise_constraints_not_double_counted(inputs):
    inputs.policies[0].annual_raise_budget = D("24000000")
    inputs.financial.committed_annual_raises = D("12000000")
    result = recommend(inputs, "a" * 64)
    assert result.affordable_salary == D("8500000")
    assert "RAISE_BUDGET_EXCEEDED" in result.warnings
