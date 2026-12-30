from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Paging, Repo
from app.models import entities as m
from app.schemas.common import Page
from app.schemas.employee import (
    AssessmentCreate,
    AssessmentOut,
    AssessmentPatch,
    EmployeeCreate,
    EmployeeOut,
    EmployeePatch,
    SalaryCreate,
    SalaryOut,
    SalaryPatch,
)
from app.services.catalog import CatalogService

router = APIRouter(prefix="/employees", tags=["Employees"])


@router.get("", response_model=Page[EmployeeOut])
def employees(
    company_id: UUID,
    repo: Repo,
    paging: Paging,
    department: str | None = None,
    job_position_id: UUID | None = None,
    job_level_id: UUID | None = None,
):
    return repo.tenant_page(
        m.Employee,
        company_id,
        paging.limit,
        paging.offset,
        department=department,
        job_position_id=job_position_id,
        job_level_id=job_level_id,
    )


@router.post("", response_model=EmployeeOut, status_code=201)
def create_employee(data: EmployeeCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_employee(data)


@router.get("/{employee_id}", response_model=EmployeeOut)
def employee(employee_id: UUID, repo: Repo):
    return repo.owned(m.Employee, employee_id)


@router.patch("/{employee_id}", response_model=EmployeeOut)
def update_employee(employee_id: UUID, data: EmployeePatch, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).patch_employee(employee_id, data)


@router.get("/{employee_id}/assessments", response_model=Page[AssessmentOut])
def assessments(employee_id: UUID, repo: Repo, paging: Paging):
    employee = repo.owned(m.Employee, employee_id)
    return repo.tenant_page(
        m.EmployeeAssessment,
        employee.company_id,
        paging.limit,
        paging.offset,
        employee_id=employee.id,
    )


@router.post("/{employee_id}/assessments", response_model=AssessmentOut, status_code=201)
def create_assessment(employee_id: UUID, data: AssessmentCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).employee_history(
        m.EmployeeAssessment, employee_id, data
    )


@router.patch("/{employee_id}/assessments/{assessment_id}", response_model=AssessmentOut)
def update_assessment(
    employee_id: UUID,
    assessment_id: UUID,
    data: AssessmentPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_assessment(
        employee_id, assessment_id, data
    )


@router.delete("/{employee_id}/assessments/{assessment_id}", status_code=204)
def delete_assessment(
    employee_id: UUID, assessment_id: UUID, repo: Repo, request: Request
):
    CatalogService(repo, request.state.request_id).delete_assessment(
        employee_id, assessment_id
    )


@router.get("/{employee_id}/salaries", response_model=Page[SalaryOut])
def salaries(employee_id: UUID, repo: Repo, paging: Paging):
    employee = repo.owned(m.Employee, employee_id)
    return repo.tenant_page(
        m.EmployeeSalary, employee.company_id, paging.limit, paging.offset, employee_id=employee.id
    )


@router.post("/{employee_id}/salaries", response_model=SalaryOut, status_code=201)
def create_salary(employee_id: UUID, data: SalaryCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).employee_history(
        m.EmployeeSalary, employee_id, data
    )


@router.patch("/{employee_id}/salaries/{salary_id}", response_model=SalaryOut)
def update_salary(
    employee_id: UUID,
    salary_id: UUID,
    data: SalaryPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_salary(
        employee_id, salary_id, data
    )


@router.delete("/{employee_id}/salaries/{salary_id}", status_code=204)
def delete_salary(employee_id: UUID, salary_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_salary(employee_id, salary_id)
