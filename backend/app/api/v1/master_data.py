from datetime import date
from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Paging, Repo
from app.models import entities as m
from app.schemas.common import Page
from app.schemas.master_data import (
    BenchmarkCreate,
    BenchmarkOut,
    NamedCreate,
    NamedOut,
    RegionCreate,
    RegionOut,
    WageCreate,
    WageOut,
    WagePatch,
    WageRuleCreate,
    WageRuleOut,
)
from app.services.catalog import CatalogService

router = APIRouter(prefix="/master", tags=["Master data"])


@router.get("/regions", response_model=Page[RegionOut])
def regions(repo: Repo, paging: Paging, parent_id: UUID | None = None, kind: str | None = None):
    return repo.master_page(
        m.Region,
        paging.limit,
        paging.offset,
        alphabetical=True,
        parent_id=parent_id,
        kind=kind,
    )


@router.post("/regions", response_model=RegionOut, status_code=201)
def create_region(data: RegionCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.Region, data)


@router.get("/industries", response_model=Page[NamedOut])
def industries(repo: Repo, paging: Paging):
    return repo.master_page(m.Industry, paging.limit, paging.offset, alphabetical=True)


@router.post("/industries", response_model=NamedOut, status_code=201)
def create_industry(data: NamedCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.Industry, data)


@router.get("/job-positions", response_model=Page[NamedOut])
def positions(repo: Repo, paging: Paging):
    return repo.master_page(m.JobPosition, paging.limit, paging.offset, alphabetical=True)


@router.post("/job-positions", response_model=NamedOut, status_code=201)
def create_position(data: NamedCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.JobPosition, data)


@router.get("/job-levels", response_model=Page[NamedOut])
def levels(repo: Repo, paging: Paging):
    return repo.master_page(m.JobLevel, paging.limit, paging.offset, alphabetical=True)


@router.post("/job-levels", response_model=NamedOut, status_code=201)
def create_level(data: NamedCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.JobLevel, data)


@router.get("/minimum-wages", response_model=Page[WageOut])
def wages(
    repo: Repo,
    paging: Paging,
    region_id: UUID | None = None,
    sector: str | None = None,
    as_of_date: date | None = None,
    type: str | None = None,
    verification_status: str | None = None,
):
    return repo.master_page(
        m.RegionalMinimumWage,
        paging.limit,
        paging.offset,
        as_of=as_of_date,
        region_id=region_id,
        sector=sector,
        type=type,
        verification_status=verification_status,
    )


@router.post("/minimum-wages", response_model=WageOut, status_code=201)
def create_wage(data: WageCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.RegionalMinimumWage, data)


@router.patch("/minimum-wages/{wage_id}", response_model=WageOut)
def update_wage(wage_id: UUID, data: WagePatch, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).patch_wage(wage_id, data)


@router.delete("/minimum-wages/{wage_id}", status_code=204)
def delete_wage(wage_id: UUID, repo: Repo, request: Request):
    CatalogService(repo, request.state.request_id).delete_wage(wage_id)


@router.get("/salary-benchmarks", response_model=Page[BenchmarkOut], deprecated=True)
def benchmarks(
    repo: Repo,
    paging: Paging,
    region_id: UUID | None = None,
    industry: str | None = None,
    job_position_id: UUID | None = None,
    job_level_id: UUID | None = None,
    as_of_date: date | None = None,
    basis: str | None = None,
    verification_status: str | None = None,
):
    return repo.master_page(
        m.SalaryBenchmark,
        paging.limit,
        paging.offset,
        as_of=as_of_date,
        region_id=region_id,
        industry=industry,
        job_position_id=job_position_id,
        job_level_id=job_level_id,
        basis=basis,
        verification_status=verification_status,
    )


@router.post("/salary-benchmarks", response_model=BenchmarkOut, status_code=201, deprecated=True)
def create_benchmark(data: BenchmarkCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.SalaryBenchmark, data)


@router.get("/wage-rules", response_model=Page[WageRuleOut])
def wage_rules(
    repo: Repo, paging: Paging, region_id: UUID | None = None, as_of_date: date | None = None
):
    return repo.master_page(
        m.WageRule, paging.limit, paging.offset, as_of=as_of_date, region_id=region_id
    )


@router.post("/wage-rules", response_model=WageRuleOut, status_code=201)
def create_wage_rule(data: WageRuleCreate, repo: Repo, request: Request):
    return CatalogService(repo, request.state.request_id).create_master(m.WageRule, data)
