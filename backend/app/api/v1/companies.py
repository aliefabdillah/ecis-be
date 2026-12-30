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
    FinancialPatch,
    GradeCreate,
    GradeOut,
    GradePatch,
    LocationCreate,
    LocationOut,
    LocationPatch,
    MetricsOut,
    PolicyCreate,
    PolicyOut,
    PolicyPatch,
)
from app.schemas.employee import WeightCreate, WeightOut, WeightPatch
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


@router.patch("/{company_id}/locations/{location_id}", response_model=LocationOut)
def update_location(
    company_id: UUID,
    location_id: UUID,
    data: LocationPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_location(
        company_id, location_id, data
    )


@router.delete("/{company_id}/locations/{location_id}", status_code=204)
def delete_location(company_id: UUID, location_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_location(company_id, location_id)


@router.get("/{company_id}/financials", response_model=Page[FinancialOut])
def financials(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.CompanyFinancial, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/financials", response_model=FinancialOut, status_code=201)
def create_financial(company_id: UUID, data: FinancialCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.CompanyFinancial, company_id, data
    )


@router.patch("/{company_id}/financials/{financial_id}", response_model=FinancialOut)
def update_financial(
    company_id: UUID,
    financial_id: UUID,
    data: FinancialPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_financial(
        company_id, financial_id, data
    )


@router.delete("/{company_id}/financials/{financial_id}", status_code=204)
def delete_financial(company_id: UUID, financial_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_financial(company_id, financial_id)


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


@router.patch(
    "/{company_id}/compensation-policies/{policy_id}",
    response_model=PolicyOut,
)
def update_policy(
    company_id: UUID,
    policy_id: UUID,
    data: PolicyPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_policy(
        company_id, policy_id, data
    )


@router.delete("/{company_id}/compensation-policies/{policy_id}", status_code=204)
def delete_policy(company_id: UUID, policy_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_policy(company_id, policy_id)


@router.get("/{company_id}/salary-grades", response_model=Page[GradeOut])
def grades(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.SalaryGrade, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/salary-grades", response_model=GradeOut, status_code=201)
def create_grade(company_id: UUID, data: GradeCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.SalaryGrade, company_id, data
    )


@router.patch("/{company_id}/salary-grades/{grade_id}", response_model=GradeOut)
def update_grade(
    company_id: UUID,
    grade_id: UUID,
    data: GradePatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_grade(company_id, grade_id, data)


@router.delete("/{company_id}/salary-grades/{grade_id}", status_code=204)
def delete_grade(company_id: UUID, grade_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_grade(company_id, grade_id)


@router.get("/{company_id}/scoring-weights", response_model=Page[WeightOut])
def weights(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.ScoringWeight, company_id, paging.limit, paging.offset)


@router.post("/{company_id}/scoring-weights", response_model=WeightOut, status_code=201)
def create_weights(company_id: UUID, data: WeightCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).company_history(
        m.ScoringWeight, company_id, data
    )


@router.patch("/{company_id}/scoring-weights/{weight_id}", response_model=WeightOut)
def update_weights(
    company_id: UUID,
    weight_id: UUID,
    data: WeightPatch,
    repo: Repo,
    request: Request,
):
    return CatalogService(repo, request.state.request_id).patch_weight(
        company_id, weight_id, data
    )


@router.delete("/{company_id}/scoring-weights/{weight_id}", status_code=204)
def delete_weights(company_id: UUID, weight_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_weight(company_id, weight_id)
