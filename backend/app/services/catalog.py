from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select

from app.core.exceptions import AppError
from app.engine.financial_analysis import financial_metrics
from app.models import entities as m
from app.repositories.store import Repository
from app.schemas.company import (
    CompanyCreate,
    FinancialCreate,
    FinancialOut,
    GradeCreate,
    LocationCreate,
    MetricsOut,
    PolicyCreate,
)
from app.schemas.employee import AssessmentCreate, EmployeeCreate, SalaryCreate, WeightCreate
from app.schemas.master_data import WageCreate


class CatalogService:
    def __init__(self, repository: Repository, request_id: str):
        self.repo = repository
        self.request_id = request_id

    def create_company(self, data):
        self.repo.platform_superadmin()
        if data.admin_user_id is None:
            raise AppError(
                422, "ADMIN_USER_REQUIRED", "Select the user who will administer this company"
            )
        values = data.model_dump(exclude={"admin_user_id"})
        company = self.repo.add(m.Company(**values))
        admin_user = self.repo.reference(m.User, data.admin_user_id)
        if admin_user.is_platform_superadmin:
            raise AppError(
                422, "INVALID_ADMIN_USER", "A platform superadmin cannot be a company member"
            )
        if not admin_user.active:
            raise AppError(422, "INVALID_ADMIN_USER", "The selected company admin is inactive")
        self.repo.add(m.Membership(company_id=company.id, user_id=data.admin_user_id, role="ADMIN"))
        self.repo.audit("company.create", company, self.request_id, data.model_fields_set)
        return company

    def patch_company(self, company_id, data):
        company = self.repo.company(company_id, "write")
        values = data.model_dump(exclude_unset=True, exclude={"version"})
        current = CompanyCreate.model_validate(company).model_dump()
        try:
            CompanyCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes company fields invalid") from exc
        self.repo.update_versioned(company, data.version, values)
        self.repo.audit("company.update", company, self.request_id, values)
        return company

    def delete_company(self, company_id):
        self.repo.platform_superadmin()
        company = self.repo.session.scalar(select(m.Company).where(m.Company.id == company_id))
        if company is None:
            raise AppError(404, "NOT_FOUND", "Company not found")
        if not company.active:
            return company
        company.active = False
        company.version += 1
        for membership in self.repo.session.scalars(
            select(m.Membership).where(
                m.Membership.company_id == company.id, m.Membership.active.is_(True)
            )
        ):
            membership.active = False
            membership.version += 1
            self.repo.audit("membership.delete", membership, self.request_id, ["active"])
        self.repo.audit("company.delete", company, self.request_id, ["active"])
        return company

    def metrics(self, company_id, as_of, financial_period_id):
        company = self.repo.company(company_id)
        financial = (
            self.repo.same_company(m.CompanyFinancial, financial_period_id, company_id)
            if financial_period_id
            else self.repo.financial_period(company_id, as_of or datetime.now(UTC).date())
        )
        values = financial_metrics(FinancialOut.model_validate(financial), company.employee_count)
        return MetricsOut(
            **values.model_dump(),
            company_id=company_id,
            financial_period_id=financial.id,
            basis=financial.basis,
        )

    def patch_financial(self, company_id, financial_id, data):
        self.repo.company(company_id, "write")
        financial = self.repo.same_company(m.CompanyFinancial, financial_id, company_id)
        values = data.model_dump(exclude_unset=True)
        current = FinancialCreate.model_validate(financial).model_dump()
        try:
            FinancialCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(
                422, "INVALID_UPDATE", "Update makes financial fields invalid"
            ) from exc
        for field, value in values.items():
            setattr(financial, field, value)
        self.repo.session.flush()
        self.repo.audit("company_financials.update", financial, self.request_id, values)
        return financial

    def delete_financial(self, company_id, financial_id):
        self.repo.company(company_id, "write")
        financial = self.repo.same_company(m.CompanyFinancial, financial_id, company_id)
        self.repo.audit("company_financials.delete", financial, self.request_id, ["id"])
        self.repo.session.delete(financial)
        self.repo.session.flush()

    def patch_policy(self, company_id, policy_id, data):
        self.repo.company(company_id, "manage")
        policy = self.repo.same_company(m.CompensationPolicy, policy_id, company_id)
        values = data.model_dump(exclude_unset=True)
        current = PolicyCreate.model_validate(policy).model_dump()
        try:
            PolicyCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes policy fields invalid") from exc
        if values.get("wage_rule_id"):
            self.repo.reference(m.WageRule, values["wage_rule_id"])
        for field, value in values.items():
            setattr(policy, field, value)
        self.repo.session.flush()
        self.repo.audit("compensation_policies.update", policy, self.request_id, values)
        return policy

    def delete_policy(self, company_id, policy_id):
        self.repo.company(company_id, "manage")
        policy = self.repo.same_company(m.CompensationPolicy, policy_id, company_id)
        self.repo.audit("compensation_policies.delete", policy, self.request_id, ["id"])
        self.repo.session.delete(policy)
        self.repo.session.flush()

    def _validate_location(self, data):
        province = self.repo.reference(m.Region, data.province_id)
        if province.kind != "PROVINCE":
            raise AppError(422, "INVALID_REGION", "province_id must identify a province")
        if data.city_id:
            city = self.repo.reference(m.Region, data.city_id)
            if city.parent_id != province.id or city.kind == "PROVINCE":
                raise AppError(422, "INVALID_REGION", "City must belong to the province")

    def create_location(self, company_id, data):
        self.repo.company(company_id, "write")
        self._validate_location(data)
        return self._create(
            m.CompanyLocation, data.model_dump() | {"company_id": company_id}, "location.create"
        )

    def patch_location(self, company_id, location_id, data):
        self.repo.company(company_id, "write")
        location = self.repo.same_company(m.CompanyLocation, location_id, company_id)
        values = data.model_dump(exclude_unset=True)
        current = LocationCreate.model_validate(location).model_dump()
        try:
            merged = LocationCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes location fields invalid") from exc
        self._validate_location(merged)
        for field, value in values.items():
            setattr(location, field, value)
        self.repo.session.flush()
        self.repo.audit("company_locations.update", location, self.request_id, values)
        return location

    def delete_location(self, company_id, location_id):
        self.repo.company(company_id, "write")
        location = self.repo.same_company(m.CompanyLocation, location_id, company_id)
        self.repo.audit("company_locations.delete", location, self.request_id, ["id"])
        self.repo.session.delete(location)
        self.repo.session.flush()

    def company_history(self, model, company_id, data):
        self.repo.company(
            company_id,
            "manage"
            if model in {m.CompensationPolicy, m.ScoringWeight, m.SalaryGrade}
            else "write",
        )
        values = data.model_dump()
        if values.get("job_position_id"):
            self.repo.reference(m.JobPosition, values["job_position_id"])
        if values.get("job_level_id"):
            self.repo.reference(m.JobLevel, values["job_level_id"])
        if values.get("wage_rule_id"):
            self.repo.reference(m.WageRule, values["wage_rule_id"])
        return self._create(
            model, values | {"company_id": company_id}, f"{model.__tablename__}.create"
        )

    def patch_grade(self, company_id, grade_id, data):
        self.repo.company(company_id, "manage")
        grade = self.repo.same_company(m.SalaryGrade, grade_id, company_id)
        values = data.model_dump(exclude_unset=True)
        current = GradeCreate.model_validate(grade).model_dump()
        try:
            GradeCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes grade fields invalid") from exc
        for field in ("job_position_id", "job_level_id"):
            if values.get(field):
                self.repo.reference(
                    m.JobPosition if field == "job_position_id" else m.JobLevel, values[field]
                )
        for field, value in values.items():
            setattr(grade, field, value)
        self.repo.session.flush()
        self.repo.audit("salary_grades.update", grade, self.request_id, values)
        return grade

    def delete_grade(self, company_id, grade_id):
        self.repo.company(company_id, "manage")
        grade = self.repo.same_company(m.SalaryGrade, grade_id, company_id)
        self.repo.audit("salary_grades.delete", grade, self.request_id, ["id"])
        self.repo.session.delete(grade)
        self.repo.session.flush()

    def patch_weight(self, company_id, weight_id, data):
        self.repo.company(company_id, "manage")
        weight = self.repo.same_company(m.ScoringWeight, weight_id, company_id)
        values = data.model_dump(exclude_unset=True)
        current = WeightCreate.model_validate(weight).model_dump()
        try:
            WeightCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes weight fields invalid") from exc
        if values.get("job_position_id"):
            self.repo.reference(m.JobPosition, values["job_position_id"])
        for field, value in values.items():
            setattr(weight, field, value)
        self.repo.session.flush()
        self.repo.audit("scoring_weights.update", weight, self.request_id, values)
        return weight

    def delete_weight(self, company_id, weight_id):
        self.repo.company(company_id, "manage")
        weight = self.repo.same_company(m.ScoringWeight, weight_id, company_id)
        self.repo.audit("scoring_weights.delete", weight, self.request_id, ["id"])
        self.repo.session.delete(weight)
        self.repo.session.flush()

    def _employee_references(self, data):
        self.repo.same_company(m.CompanyLocation, data.location_id, data.company_id)
        self.repo.reference(m.JobPosition, data.job_position_id)
        self.repo.reference(m.JobLevel, data.job_level_id)
        if data.salary_grade_id:
            grade = self.repo.same_company(m.SalaryGrade, data.salary_grade_id, data.company_id)
            if (
                grade.job_position_id != data.job_position_id
                or grade.job_level_id != data.job_level_id
            ):
                raise AppError(
                    422, "INVALID_GRADE", "Grade must match the employee's job and level"
                )

    def create_employee(self, data):
        self.repo.company(data.company_id, "write")
        self._employee_references(data)
        return self._create(m.Employee, data.model_dump(), "employee.create")

    def patch_employee(self, employee_id, data):
        employee = self.repo.owned(m.Employee, employee_id, "write")
        values = data.model_dump(exclude_unset=True, exclude={"version"})
        current = EmployeeCreate.model_validate(employee).model_dump()
        try:
            merged = EmployeeCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes employee fields invalid") from exc
        self._employee_references(merged)
        self.repo.update_versioned(employee, data.version, values)
        self.repo.audit("employee.update", employee, self.request_id, values)
        return employee

    def employee_history(self, model, employee_id, data):
        employee = self.repo.owned(m.Employee, employee_id, "write")
        values = data.model_dump() | {"company_id": employee.company_id, "employee_id": employee.id}
        if model == m.EmployeeAssessment:
            if data.period_start < employee.join_date:
                raise AppError(422, "INVALID_PERIOD", "Assessment cannot precede employment")
            values["evaluator_id"] = self.repo.actor.id
        if model == m.EmployeeSalary and data.effective_date < employee.join_date:
            raise AppError(422, "INVALID_PERIOD", "Salary cannot precede employment")
        return self._create(model, values, f"{model.__tablename__}.create")

    def _employee_history_record(self, model, employee_id, record_id):
        employee = self.repo.owned(m.Employee, employee_id, "write")
        record = self.repo.owned(model, record_id, "write")
        if record.company_id != employee.company_id or record.employee_id != employee.id:
            raise AppError(404, "NOT_FOUND", "Record not found")
        return employee, record

    def patch_salary(self, employee_id, salary_id, data):
        employee, salary = self._employee_history_record(
            m.EmployeeSalary, employee_id, salary_id
        )
        values = data.model_dump(exclude_unset=True)
        current = SalaryCreate.model_validate(salary).model_dump()
        try:
            merged = SalaryCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes salary fields invalid") from exc
        if merged.effective_date < employee.join_date:
            raise AppError(422, "INVALID_PERIOD", "Salary cannot precede employment")
        for field, value in values.items():
            setattr(salary, field, value)
        self.repo.session.flush()
        self.repo.audit("employee_salaries.update", salary, self.request_id, values)
        return salary

    def delete_salary(self, employee_id, salary_id):
        _, salary = self._employee_history_record(m.EmployeeSalary, employee_id, salary_id)
        self.repo.audit("employee_salaries.delete", salary, self.request_id, ["id"])
        self.repo.session.delete(salary)
        self.repo.session.flush()

    def patch_assessment(self, employee_id, assessment_id, data):
        employee, assessment = self._employee_history_record(
            m.EmployeeAssessment, employee_id, assessment_id
        )
        values = data.model_dump(exclude_unset=True)
        current = AssessmentCreate.model_validate(assessment).model_dump()
        try:
            merged = AssessmentCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(
                422, "INVALID_UPDATE", "Update makes assessment fields invalid"
            ) from exc
        if merged.period_start < employee.join_date:
            raise AppError(422, "INVALID_PERIOD", "Assessment cannot precede employment")
        for field, value in values.items():
            setattr(assessment, field, value)
        self.repo.session.flush()
        self.repo.audit("employee_assessments.update", assessment, self.request_id, values)
        return assessment

    def delete_assessment(self, employee_id, assessment_id):
        _, assessment = self._employee_history_record(
            m.EmployeeAssessment, employee_id, assessment_id
        )
        self.repo.audit("employee_assessments.delete", assessment, self.request_id, ["id"])
        self.repo.session.delete(assessment)
        self.repo.session.flush()

    def patch_wage(self, wage_id, data):
        self.repo.platform_superadmin()
        wage = self.repo.reference(m.RegionalMinimumWage, wage_id)
        values = data.model_dump(exclude_unset=True)
        current = WageCreate.model_validate(wage).model_dump()
        try:
            merged = WageCreate.model_validate(current | values)
        except ValidationError as exc:
            raise AppError(422, "INVALID_UPDATE", "Update makes wage fields invalid") from exc
        region = self.repo.reference(m.Region, merged.region_id)
        if region.synthetic and merged.verification_status == "VERIFIED":
            raise AppError(
                422,
                "SYNTHETIC_REFERENCE",
                "A synthetic region cannot support verified references",
            )
        for field, value in values.items():
            if field == "source_url":
                value = str(value)
            setattr(wage, field, value)
        self.repo.session.flush()
        self.repo.audit("regional_minimum_wages.update", wage, self.request_id, values)
        return wage

    def delete_wage(self, wage_id):
        self.repo.platform_superadmin()
        wage = self.repo.reference(m.RegionalMinimumWage, wage_id)
        self.repo.audit("regional_minimum_wages.delete", wage, self.request_id, ["id"])
        self.repo.session.delete(wage)
        self.repo.session.flush()

    def create_master(self, model, data):
        self.repo.platform_superadmin()
        values = data.model_dump()
        if model in {m.RegionalMinimumWage, m.SalaryBenchmark, m.WageRule}:
            values["verification_status"] = "VERIFIED"
        if model == m.WageRule:
            values["approval_status"] = "APPROVED"
            values["approval_reference"] = f"AUTO-APPROVED:{values['rule_version']}"
        for field in ("source", "source_url"):
            if field in values:
                values[field] = str(values[field])
        if model == m.Region and data.parent_id:
            parent = self.repo.reference(m.Region, data.parent_id)
            if parent.kind != "PROVINCE":
                raise AppError(422, "INVALID_REGION", "A city/regency must belong to a province")
        for field, reference in (
            ("region_id", m.Region),
            ("job_position_id", m.JobPosition),
            ("job_level_id", m.JobLevel),
        ):
            if values.get(field):
                linked = self.repo.reference(reference, values[field])
                if (
                    field == "region_id"
                    and linked.synthetic
                    and values.get("verification_status") == "VERIFIED"
                ):
                    raise AppError(
                        422,
                        "SYNTHETIC_REFERENCE",
                        "A synthetic region cannot support verified references",
                    )
        return self._create(model, values, f"{model.__tablename__}.create")

    def _create(self, model, values, action):
        record = self.repo.add(model(**values))
        self.repo.audit(action, record, self.request_id, values)
        return record
