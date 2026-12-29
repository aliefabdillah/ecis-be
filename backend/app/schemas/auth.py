from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.permissions import Role
from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.schemas.common import RecordOut, Schema


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=255)

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Username is required")
        return value


class LoginRequest(Credentials):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class TokenOut(Schema):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class UserCreate(Credentials):
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    company_id: UUID | None = None
    role: Role | None = None


class UserOut(RecordOut):
    username: str
    active: bool
    is_platform_admin: bool
    is_platform_superadmin: bool


class UserPatch(Schema):
    active: bool


class MembershipCreate(Schema):
    user_id: UUID
    role: Role


class MembershipPatch(Schema):
    version: int = Field(ge=1)
    role: Role
    active: bool


class MembershipOut(MembershipCreate, RecordOut):
    company_id: UUID
    active: bool
    version: int


class IdentityOut(Schema):
    user: UserOut
    memberships: list[MembershipOut]


class AuditOut(RecordOut):
    actor_id: UUID
    company_id: UUID | None
    action: str
    entity: str
    entity_id: UUID
    request_id: str
    change_metadata: dict[str, str | int | list[str] | None]
