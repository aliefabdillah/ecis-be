from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select

from app.core.exceptions import AppError
from app.engine.financial_analysis import financial_metrics
from app.models import entities as m
from app.repositories.store import Repository
from app.schemas.company import CompanyCreate, FinancialOut, MetricsOut
from app.schemas.employee import EmployeeCreate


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

    def create_location(self, company_id, data):
        self.repo.company(company_id, "write")
        province = self.repo.reference(m.Region, data.province_id)
        if province.kind != "PROVINCE":
            raise AppError(422, "INVALID_REGION", "province_id must identify a province")
        if data.city_id:
            city = self.repo.reference(m.Region, data.city_id)
            if city.parent_id != province.id or city.kind == "PROVINCE":
                raise AppError(422, "INVALID_REGION", "City must belong to the province")
        return self._create(
            m.CompanyLocation, data.model_dump() | {"company_id": company_id}, "location.create"
        )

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
