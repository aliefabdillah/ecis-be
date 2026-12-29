from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import IdempotencyKey, Paging, Repo
from app.models import entities as m
from app.schemas.common import Page, VersionRequest
from app.schemas.recommendation import (
    BatchSimulateRequest,
    BatchSimulationOut,
    GenerateContext,
    GenerateRequest,
    InputVersionOut,
    RecommendationOut,
    SimulateRequest,
    SimulationOut,
)
from app.services.recommendations import RecommendationService, recommendation_out

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


@router.post("/input-version", response_model=InputVersionOut)
def input_version(data: GenerateContext, repo: Repo, request: Request):
    return {
        "input_version": RecommendationService(repo, request.state.request_id).input_version(data)
    }


@router.post("/generate", response_model=RecommendationOut, status_code=201)
def generate(data: GenerateRequest, repo: Repo, request: Request, idempotency_key: IdempotencyKey):
    return RecommendationService(repo, request.state.request_id).generate(data, idempotency_key)


@router.post("/simulate", response_model=SimulationOut)
def simulate(data: SimulateRequest, repo: Repo, request: Request):
    return RecommendationService(repo, request.state.request_id).simulate(data)[0]


@router.post("/simulate-batch", response_model=BatchSimulationOut)
def simulate_batch(data: BatchSimulateRequest, repo: Repo, request: Request):
    return RecommendationService(repo, request.state.request_id).simulate_batch(data)


@router.get("", response_model=Page[RecommendationOut])
def recommendations(
    company_id: UUID,
    repo: Repo,
    paging: Paging,
    employee_id: UUID | None = None,
    status: str | None = None,
):
    result = repo.tenant_page(
        m.SalaryRecommendation,
        company_id,
        paging.limit,
        paging.offset,
        employee_id=employee_id,
        status=status,
    )
    result["items"] = [recommendation_out(record) for record in result["items"]]
    return result


@router.get("/{recommendation_id}", response_model=RecommendationOut)
def recommendation(recommendation_id: UUID, repo: Repo):
    return recommendation_out(repo.owned(m.SalaryRecommendation, recommendation_id))


@router.post("/{recommendation_id}/save", response_model=RecommendationOut)
def save(
    recommendation_id: UUID,
    data: VersionRequest,
    repo: Repo,
    request: Request,
    idempotency_key: IdempotencyKey,
):
    return RecommendationService(repo, request.state.request_id).save(
        recommendation_id, data, idempotency_key
    )
