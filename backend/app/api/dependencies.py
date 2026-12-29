from typing import Annotated

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.entities import User
from app.repositories.store import Repository, identity

bearer = HTTPBearer(auto_error=False)


def get_session(request: Request):
    with request.app.state.sessions() as session, session.begin():
        yield session


SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def get_actor(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "AUTHENTICATION_REQUIRED", "Bearer access token required")
    claims = request.app.state.token_verifier.verify(credentials.credentials)
    actor = identity(session, claims["iss"], claims["sub"])
    if actor is None:
        raise AppError(403, "IDENTITY_NOT_PROVISIONED", "Active provisioned identity required")
    return actor


Actor = Annotated[User, Depends(get_actor)]


def get_repository(session: SessionDep, actor: Actor):
    return Repository(session, actor)


Repo = Annotated[Repository, Depends(get_repository)]


class Pagination:
    def __init__(
        self,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=1_000_000),
    ):
        self.limit = limit
        self.offset = offset


Paging = Annotated[Pagination, Depends()]
IdempotencyKey = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$"),
]
