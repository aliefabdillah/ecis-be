from sqlalchemy import select

from app.core.exceptions import AppError
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    LOCAL_ISSUER,
    hash_password,
    verify_password,
)
from app.models import entities as m
from app.repositories.store import Repository, memberships


class AuthenticationService:
    def __init__(self, session, tokens):
        self.session = session
        self.tokens = tokens

    def login(self, data):
        user = self.session.scalar(
            select(m.User).where(
                m.User.issuer == LOCAL_ISSUER,
                m.User.subject == data.username,
                m.User.active.is_(True),
            )
        )
        stored = user.password_hash if user is not None else None
        valid = verify_password(data.password, stored or DUMMY_PASSWORD_HASH)
        if user is None or not stored or not valid:
            raise AppError(401, "INVALID_CREDENTIALS", "Invalid username or password")
        return {
            "access_token": self.tokens.issue(user.subject),
            "token_type": "bearer",
            "expires_in": self.tokens.ttl_seconds,
        }


class IdentityService:
    def __init__(self, repo: Repository, request_id: str):
        self.repo = repo
        self.request_id = request_id

    def me(self):
        return {
            "user": self.repo.actor,
            "memberships": memberships(self.repo.session, self.repo.actor.id),
        }

    def create_user(self, data):
        if self.repo.actor.is_platform_superadmin:
            pass
        elif self.repo.actor.is_platform_admin:
            if bool(data.company_id) != bool(data.role):
                raise AppError(
                    422,
                    "COMPANY_AND_ROLE_REQUIRED",
                    "company_id and role must be provided together",
                )
            if data.company_id:
                self.repo.company(data.company_id, "manage")
        else:
            raise AppError(403, "FORBIDDEN", "User administration permission required")
        record = self.repo.add(
            m.User(
                issuer=LOCAL_ISSUER,
                subject=data.username,
                password_hash=hash_password(data.password),
            )
        )
        self.repo.audit("user.provision", record, self.request_id, ["username"])
        if data.company_id:
            membership = self.repo.add(
                m.Membership(company_id=data.company_id, user_id=record.id, role=data.role)
            )
            self.repo.audit(
                "membership.create", membership, self.request_id, ["company_id", "role"]
            )
        return record

    def update_user(self, user_id, data, company_id=None):
        if user_id == self.repo.actor.id and not data.active:
            raise AppError(
                409, "SELF_DEACTIVATION", "Use a different administrator to deactivate this account"
            )
        if self.repo.actor.is_platform_superadmin:
            pass
        elif self.repo.actor.is_platform_admin and company_id:
            self.repo.company(company_id, "manage")
            membership = self.repo.session.scalar(
                select(m.Membership).where(
                    m.Membership.company_id == company_id,
                    m.Membership.user_id == user_id,
                )
            )
            if membership is None:
                raise AppError(404, "NOT_FOUND", "User is not connected to this company")
        else:
            raise AppError(403, "FORBIDDEN", "User administration permission required")
        record = self.repo.reference(m.User, user_id)
        record.active = data.active
        self.repo.audit("user.update", record, self.request_id, ["active"])
        return record

    def delete_user(self, user_id):
        self.repo.platform_superadmin()
        if user_id == self.repo.actor.id:
            raise AppError(409, "SELF_DELETION", "You cannot delete your own account")
        record = self.repo.reference(m.User, user_id)
        if not record.active:
            return record
        record.active = False
        for membership in self.repo.session.scalars(
            select(m.Membership).where(
                m.Membership.user_id == record.id, m.Membership.active.is_(True)
            )
        ):
            membership.active = False
            membership.version += 1
            self.repo.audit("membership.delete", membership, self.request_id, ["active"])
        self.repo.audit("user.delete", record, self.request_id, ["active"])
        return record

    def create_membership(self, company_id, data):
        self.repo.company(company_id, "manage")
        self.repo.reference(m.User, data.user_id)
        record = self.repo.add(m.Membership(company_id=company_id, **data.model_dump()))
        self.repo.audit("membership.create", record, self.request_id, data.model_fields_set)
        return record

    def update_membership(self, company_id, membership_id, data):
        self.repo.company(company_id, "manage")
        record = self.repo.same_company(m.Membership, membership_id, company_id)
        if record.user_id == self.repo.actor.id and (not data.active or data.role != "ADMIN"):
            raise AppError(
                409, "SELF_DEMOTION", "Another administrator must change this membership"
            )
        self.repo.update_versioned(record, data.version, data.model_dump(exclude={"version"}))
        self.repo.audit("membership.update", record, self.request_id, ["role", "active"])
        return record

    def delete_membership(self, company_id, membership_id):
        self.repo.company(company_id, "manage")
        record = self.repo.same_company(m.Membership, membership_id, company_id)
        if record.user_id == self.repo.actor.id:
            raise AppError(409, "SELF_DELETION", "You cannot delete your own membership")
        if record.active and record.role == "ADMIN":
            count = len(
                self.repo.session.scalars(
                    select(m.Membership.id)
                    .where(
                        m.Membership.company_id == company_id,
                        m.Membership.role == "ADMIN",
                        m.Membership.active.is_(True),
                    )
                    .with_for_update()
                ).all()
            )
            if count <= 1:
                raise AppError(
                    409,
                    "LAST_COMPANY_ADMIN",
                    "The last active company administrator cannot be removed",
                )
        if record.active:
            record.active = False
            record.version += 1
            self.repo.audit("membership.delete", record, self.request_id, ["active"])
        return record
