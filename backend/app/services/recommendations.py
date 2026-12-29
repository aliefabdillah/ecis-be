import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

from app.core.exceptions import AppError
from app.engine.financial_analysis import money
from app.engine.recommendation import ENGINE_VERSION, EngineInput, recommend
from app.engine.simulation import simulate
from app.models import entities as m
from app.repositories.store import Repository
from app.schemas.company import CompanyOut, FinancialOut, GradeOut, LocationOut, PolicyOut
from app.schemas.employee import AssessmentOut, EmployeeOut, SalaryOut, WeightOut
from app.schemas.master_data import BenchmarkOut, WageOut, WageRuleOut
from app.schemas.recommendation import (
    BatchSimulationOut,
    RecommendationOut,
    SimulationOut,
)


def fingerprint(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def recommendation_out(record) -> RecommendationOut:
    return RecommendationOut(
        **record.output,
        id=record.id,
        company_id=record.company_id,
        employee_id=record.employee_id,
        created_at=record.created_at,
        saved_at=record.saved_at,
        version=record.version,
    )


class RecommendationService:
    def __init__(self, repo: Repository, request_id: str):
        self.repo = repo
        self.request_id = request_id

    def load_inputs(self, request):
        company = self.repo.company(request.company_id, "analyze")
        employee = self.repo.same_company(m.Employee, request.employee_id, company.id)
        assessment = self.repo.same_company(m.EmployeeAssessment, request.assessment_id, company.id)
        financial = self.repo.same_company(
            m.CompanyFinancial, request.financial_period_id, company.id
        )
        if assessment.employee_id != employee.id:
            raise AppError(422, "INVALID_ASSESSMENT", "Assessment belongs to another employee")
        if assessment.period_end > request.as_of_date:
            raise AppError(
                422, "INVALID_PERIOD", "Assessment must be complete at the analysis date"
            )
        if not financial.period_start <= request.as_of_date <= financial.period_end:
            raise AppError(
                422, "INVALID_PERIOD", "Analysis date must be inside the financial period"
            )
        location = self.repo.same_company(m.CompanyLocation, employee.location_id, company.id)
        grade = (
            self.repo.same_company(m.SalaryGrade, employee.salary_grade_id, company.id)
            if employee.salary_grade_id
            else None
        )
        salary = self.repo.latest_salary(employee.id, request.as_of_date)
        policies = self.repo.effective(
            m.CompensationPolicy, request.as_of_date, company_id=company.id
        )
        weights = self.repo.effective(
            m.ScoringWeight,
            request.as_of_date,
            company_id=company.id,
            job_position_id=employee.job_position_id,
            rubric_version=assessment.rubric_version,
        )
        benchmarks = self.repo.effective(
            m.SalaryBenchmark,
            request.as_of_date,
            industry=company.industry,
            job_position_id=employee.job_position_id,
            job_level_id=employee.job_level_id,
            region_id=location.city_id or location.province_id,
        )
        rules = [
            self.repo.reference(m.WageRule, rule_id)
            for rule_id in sorted({p.wage_rule_id for p in policies if p.wage_rule_id})
        ]
        wages = {
            wage.id: wage
            for rule in rules
            for wage in self.repo.effective(
                m.RegionalMinimumWage,
                request.as_of_date,
                region_id=rule.region_id,
                sector=rule.sector,
                type=rule.wage_type,
            )
        }
        return EngineInput(
            as_of_date=request.as_of_date,
            company=CompanyOut.model_validate(company),
            employee=EmployeeOut.model_validate(employee),
            location=LocationOut.model_validate(location),
            financial=FinancialOut.model_validate(financial),
            assessment=AssessmentOut.model_validate(assessment),
            salary=SalaryOut.model_validate(salary) if salary else None,
            grade=GradeOut.model_validate(grade) if grade else None,
            policies=[PolicyOut.model_validate(p) for p in policies],
            weights=[WeightOut.model_validate(w) for w in weights],
            benchmarks=[BenchmarkOut.model_validate(b) for b in benchmarks],
            wage_rules=[WageRuleOut.model_validate(r) for r in rules],
            wages=[WageOut.model_validate(wages[key]) for key in sorted(wages)],
        )

    def input_version(self, request):
        inputs = self.load_inputs(request)
        return fingerprint({"engine": ENGINE_VERSION, "inputs": inputs.model_dump(mode="json")})

    def generate(self, request, key):
        self.repo.company(request.company_id, "analyze")
        replay = self.repo.idempotency(
            request.company_id, "generate", key, fingerprint(request.model_dump(mode="json"))
        )
        if replay.response is not None:
            return RecommendationOut.model_validate(replay.response)
        inputs = self.load_inputs(request)
        snapshot = inputs.model_dump(mode="json")
        version = fingerprint({"engine": ENGINE_VERSION, "inputs": snapshot})
        if version != request.input_version:
            raise AppError(
                409, "INPUT_VERSION_CONFLICT", "Analysis inputs changed; fetch their version again"
            )
        output = recommend(inputs, version)
        record = self.repo.add(
            m.SalaryRecommendation(
                company_id=request.company_id,
                employee_id=request.employee_id,
                input_snapshot=snapshot,
                output=output.model_dump(mode="json"),
                input_version=version,
                engine_version=ENGINE_VERSION,
                status=output.status,
                created_by=self.repo.actor.id,
            )
        )
        self.repo.audit(
            "recommendation.generate", record, self.request_id, ["input_snapshot", "output"]
        )
        response = recommendation_out(record)
        replay.response = response.model_dump(mode="json")
        return response

    def save(self, recommendation_id, request, key):
        record = self.repo.owned(m.SalaryRecommendation, recommendation_id, "save")
        replay = self.repo.idempotency(
            record.company_id,
            f"save:{record.id}",
            key,
            fingerprint(request.model_dump(mode="json")),
        )
        if replay.response is not None:
            return RecommendationOut.model_validate(replay.response)
        if record.saved_at is not None:
            raise AppError(409, "ALREADY_FINALIZED", "Recommendation is already immutable")
        self.repo.finalize(record, request.version, datetime.now(UTC))
        self.repo.audit("recommendation.save", record, self.request_id, ["saved_at", "version"])
        response = recommendation_out(record)
        replay.response = response.model_dump(mode="json")
        return response

    def simulate(self, request):
        record = self.repo.owned(m.SalaryRecommendation, request.recommendation_id, "simulate")
        inputs = EngineInput.model_validate(record.input_snapshot)
        if not inputs.salary:
            raise AppError(422, "INSUFFICIENT_DATA", "Snapshot does not contain a current salary")
        if not inputs.financial.payroll_includes_active_employees:
            raise AppError(
                422,
                "PAYROLL_INCLUSION_UNCONFIRMED",
                "Cannot calculate a delta against this payroll",
            )
        policy = inputs.policies[0] if len(inputs.policies) == 1 else None
        try:
            impact = simulate(
                inputs.financial,
                inputs.salary.basic_salary,
                request.proposed_basic_salary,
                request.effective_date,
                policy.proration if policy else "UNCONFIGURED",
                policy.annual_raise_budget if policy else None,
            )
        except ValueError as exc:
            raise AppError(422, "INVALID_SCENARIO", str(exc)) from exc
        impact.warnings.append("SNAPSHOT_SCENARIO_NOT_CURRENT_BUDGET_RESERVATION")
        self.repo.audit("recommendation.simulate", record, self.request_id, ["scenario"])
        return (
            SimulationOut(
                **impact.model_dump(),
                recommendation_id=record.id,
                input_version=record.input_version,
            ),
            inputs,
            record,
        )

    def simulate_batch(self, request):
        loaded = [self.simulate(scenario) for scenario in request.scenarios]
        first = loaded[0][1]
        financial_json = first.financial.model_dump(mode="json")
        policy_json = [p.model_dump(mode="json") for p in first.policies]
        if any(
            item.company.id != first.company.id
            or item.financial.model_dump(mode="json") != financial_json
            or [p.model_dump(mode="json") for p in item.policies] != policy_json
            for _, item, _ in loaded
        ):
            raise AppError(
                422,
                "INCOMPATIBLE_SCENARIOS",
                "Batch must use one company, financial snapshot and policy",
            )
        employees = [item.employee.id for _, item, _ in loaded]
        if len(set(employees)) != len(employees):
            raise AppError(422, "DUPLICATE_EMPLOYEE", "Only one scenario per employee is allowed")
        monthly_delta = sum((row.monthly_salary_delta for row, _, _ in loaded), Decimal("0"))
        current_total = sum((item.salary.basic_salary for _, item, _ in loaded), Decimal("0"))
        policy = first.policies[0] if len(first.policies) == 1 else None
        cumulative = simulate(
            first.financial,
            current_total,
            current_total + monthly_delta,
            annual_raise_budget=policy.annual_raise_budget if policy else None,
        )
        if all(row.effective_period_delta is not None for row, _, _ in loaded):
            cumulative.effective_period_delta = money(
                sum((row.effective_period_delta for row, _, _ in loaded), Decimal("0"))
            )
        else:
            cumulative.warnings.append("EFFECTIVE_PERIOD_REQUIRES_APPROVED_PRORATION")
        return BatchSimulationOut(
            company_id=first.company.id,
            results=[row for row, _, _ in loaded],
            cumulative_impact=cumulative,
        )
