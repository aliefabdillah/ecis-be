from datetime import date
from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Paging, Repo
from app.models import entities as m
from app.schemas.common import Page
from app.schemas.company import (
    CompanyOut,
    CompanyPatch,
    CompanyProvisionCreate,
    FinancialCreate,
    FinancialOut,
    GradeCreate,
    GradeOut,
    LocationCreate,
    LocationOut,
    MetricsOut,
    PolicyCreate,
    PolicyOut,
)
from app.schemas.employee import WeightCreate, WeightOut
from app.services.catalog import CatalogService

router = APIRouter(prefix="/companies", tags=["Companies"])


@router.get("", response_model=Page[CompanyOut])
def companies(repo: Repo, paging: Paging, company_id: UUID | None = None):
    return repo.companies(company_id, paging.limit, paging.offset)


@router.post("", response_model=CompanyOut, status_code=201)
def create_company(data: CompanyProvisionCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_company(data)


@router.get("/{company_id}", response_model=CompanyOut)
def company(company_id: UUID, repo: Repo):
    return repo.company(company_id)


@router.patch("/{company_id}", response_model=CompanyOut)
def update_company(company_id: UUID, data: CompanyPatch, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).patch_company(company_id, data)


@router.delete("/{company_id}", response_model=CompanyOut)
def delete_company(company_id: UUID, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).delete_company(company_id)


@router.get("/{company_id}/locations", response_model=Page[LocationOut])
def locations(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.CompanyLocation, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/locations", response_model=LocationOut, status_code=201)
def create_location(company_id: UUID, data: LocationCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_location(company_id, data)


@router.get("/{company_id}/financials", response_model=Page[FinancialOut])
def financials(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.CompanyFinancial, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/financials", response_model=FinancialOut, status_code=201)
def create_financial(company_id: UUID, data: FinancialCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.CompanyFinancial, company_id, data
    )


@router.get("/{company_id}/metrics", response_model=MetricsOut)
def metrics(
    company_id: UUID,
    repo: Repo,
    request: Request,
    as_of_date: date | None = None,
    financial_period_id: UUID | None = None,
):
    return CatalogService(repo, request.state.request_id).metrics(
        company_id, as_of_date, financial_period_id
    )


@router.get("/{company_id}/compensation-policies", response_model=Page[PolicyOut])
def policies(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.CompensationPolicy, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/compensation-policies", response_model=PolicyOut, status_code=201)
def create_policy(company_id: UUID, data: PolicyCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.CompensationPolicy, company_id, data
    )


@router.get("/{company_id}/salary-grades", response_model=Page[GradeOut])
def grades(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.SalaryGrade, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/salary-grades", response_model=GradeOut, status_code=201)
def create_grade(company_id: UUID, data: GradeCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.SalaryGrade, company_id, data
    )


@router.get("/{company_id}/scoring-weights", response_model=Page[WeightOut])
def weights(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.ScoringWeight, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/scoring-weights", response_model=WeightOut, status_code=201)
def create_weights(company_id: UUID, data: WeightCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.ScoringWeight, company_id, data
    )
