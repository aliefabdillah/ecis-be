from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Paging, Repo, SessionDep
from app.models import entities as m
from app.schemas.auth import (
    AuditOut,
    IdentityOut,
    LoginRequest,
    MembershipCreate,
    MembershipOut,
    MembershipPatch,
    TokenOut,
    UserCreate,
    UserOut,
    UserPatch,
)
from app.schemas.common import Page
from app.services.auth import AuthenticationService, IdentityService

router = APIRouter(tags=["Identity and access"])


@router.post("/auth/login", response_model=TokenOut)
def login(data: LoginRequest, request: Request, session: SessionDep):
    return AuthenticationService(session, request.app.state.token_verifier).login(data)


@router.get("/auth/me", response_model=IdentityOut)
def me(repo: Repo, request: Request):
    return IdentityService(repo, request.state.request_id).me()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(data: UserCreate, repo: Repo, request: Request):
    return IdentityService(repo, request.state.request_id).create_user(data)


@router.get("/users", response_model=Page[UserOut])
def users(repo: Repo, paging: Paging, company_id: UUID | None = None):
    return repo.users(company_id, paging.limit, paging.offset)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: UUID, data: UserPatch, repo: Repo, request: Request, company_id: UUID | None = None
):
    return IdentityService(repo, request.state.request_id).update_user(user_id, data, company_id)


@router.delete("/users/{user_id}", response_model=UserOut)
def delete_user(user_id: UUID, repo: Repo, request: Request):
    return IdentityService(repo, request.state.request_id).delete_user(user_id)


@router.get("/companies/{company_id}/memberships", response_model=Page[MembershipOut])
def list_memberships(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.Membership, company_id, paging.limit, paging.offset, "manage")


@router.post("/companies/{company_id}/memberships", response_model=MembershipOut, status_code=201)
def create_membership(company_id: UUID, data: MembershipCreate, repo: Repo, request: Request):
    return IdentityService(repo, request.state.request_id).create_membership(company_id, data)


@router.patch("/companies/{company_id}/memberships/{membership_id}", response_model=MembershipOut)
def update_membership(
    company_id: UUID, membership_id: UUID, data: MembershipPatch, repo: Repo, request: Request
):
    return IdentityService(repo, request.state.request_id).update_membership(
        company_id, membership_id, data
    )


@router.delete("/companies/{company_id}/memberships/{membership_id}", response_model=MembershipOut)
def delete_membership(company_id: UUID, membership_id: UUID, repo: Repo, request: Request):
    return IdentityService(repo, request.state.request_id).delete_membership(
        company_id, membership_id
    )


@router.get("/companies/{company_id}/audit-logs", response_model=Page[AuditOut])
def audit_logs(company_id: UUID, repo: Repo, paging: Paging):
    return repo.tenant_page(m.AuditLog, company_id, paging.limit, paging.offset, "manage")
