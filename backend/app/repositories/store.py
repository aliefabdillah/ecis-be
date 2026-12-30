from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.permissions import require_capability
from app.models import entities as m


class Repository:
    def __init__(self, session: Session, actor: m.User):
        self.session = session
        self.actor = actor

    def company(self, company_id: UUID, capability="read"):
        if self.actor.is_platform_superadmin:
            company = self.session.scalar(
                select(m.Company).where(m.Company.id == company_id, m.Company.active.is_(True))
            )
            if company is None:
                raise AppError(404, "NOT_FOUND", "Company not found")
            return company
        member = self.session.scalar(
            select(m.Membership).where(
                m.Membership.company_id == company_id,
                m.Membership.user_id == self.actor.id,
                m.Membership.active.is_(True),
            )
        )
        if member is None:
            raise AppError(404, "NOT_FOUND", "Company not found")
        require_capability(member.role, capability)
        company = self.session.scalar(
            select(m.Company).where(m.Company.id == company_id, m.Company.active.is_(True))
        )
        if company is None:
            raise AppError(404, "NOT_FOUND", "Company not found")
        return company

    def owned(self, model, entity_id: UUID, capability="read"):
        entity = self.session.scalar(
            select(model)
            .join(m.Membership, m.Membership.company_id == model.company_id)
            .where(
                model.id == entity_id,
                m.Membership.user_id == self.actor.id,
                m.Membership.active.is_(True),
            )
        )
        if entity is None:
            raise AppError(404, "NOT_FOUND", "Record not found")
        self.company(entity.company_id, capability)
        return entity

    def same_company(self, model, entity_id: UUID, company_id: UUID):
        entity = self.session.scalar(
            select(model).where(model.id == entity_id, model.company_id == company_id)
        )
        if entity is None:
            raise AppError(422, "INVALID_REFERENCE", "Reference does not belong to this company")
        return entity

    def reference(self, model, entity_id: UUID):
        entity = self.session.get(model, entity_id)
        if entity is None:
            raise AppError(422, "INVALID_REFERENCE", "Referenced record does not exist")
        return entity

    def platform_admin(self):
        if not self.actor.is_platform_admin:
            raise AppError(403, "FORBIDDEN", "Platform administration permission required")

    def platform_superadmin(self):
        if not self.actor.is_platform_superadmin:
            raise AppError(403, "FORBIDDEN", "Platform superadmin permission required")

    def add(self, record):
        self.session.add(record)
        self.session.flush()
        return record

    def audit(self, action, record, request_id, fields=(), reason=None):
        company_id = (
            record.id if isinstance(record, m.Company) else getattr(record, "company_id", None)
        )
        self.session.add(
            m.AuditLog(
                actor_id=self.actor.id,
                company_id=company_id,
                action=action,
                entity=record.__tablename__,
                entity_id=record.id,
                request_id=request_id,
                change_metadata={
                    "fields": sorted(fields),
                    "version": getattr(record, "version", None),
                    "reason": reason or action,
                },
            )
        )
        self.session.flush()

    def update_versioned(self, record, expected: int, values: dict):
        model = type(record)
        changed = self.session.scalar(
            update(model)
            .where(model.id == record.id, model.version == expected)
            .values(**values, version=expected + 1)
            .returning(model.id)
        )
        if changed is None:
            raise AppError(409, "VERSION_CONFLICT", "Record changed; reload before retrying")
        self.session.refresh(record)
        return record

    def companies(self, company_id, limit, offset):
        if self.actor.is_platform_superadmin:
            statement = select(m.Company).where(m.Company.active.is_(True))
            if company_id:
                statement = statement.where(m.Company.id == company_id)
            return self._page(statement, m.Company, limit, offset)
        statement = (
            select(m.Company)
            .join(m.Membership, m.Membership.company_id == m.Company.id)
            .where(
                m.Membership.user_id == self.actor.id,
                m.Membership.active.is_(True),
                m.Company.active.is_(True),
            )
        )
        if company_id:
            self.company(company_id)
            statement = statement.where(m.Company.id == company_id)
        return self._page(statement, m.Company, limit, offset)

    def users(self, company_id, limit, offset):
        if self.actor.is_platform_superadmin:
            statement = select(m.User)
            if company_id:
                statement = statement.join(m.Membership).where(
                    m.Membership.company_id == company_id
                )
            return self._page(statement, m.User, limit, offset)
        if not company_id:
            raise AppError(422, "COMPANY_REQUIRED", "company_id is required for a company admin")
        self.company(company_id, "manage")
        statement = (
            select(m.User)
            .join(m.Membership, m.Membership.user_id == m.User.id)
            .where(m.Membership.company_id == company_id)
        )
        return self._page(statement, m.User, limit, offset)

    def tenant_page(self, model, company_id, limit, offset, capability="read", **filters):
        self.company(company_id, capability)
        statement = select(model).where(model.company_id == company_id)
        for name, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(model, name) == value)
        return self._page(statement, model, limit, offset)

    def master_page(self, model, limit, offset, as_of=None, alphabetical=False, **filters):
        statement = select(model)
        for name, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(model, name) == value)
        if as_of is not None:
            statement = statement.where(
                model.effective_start <= as_of,
                or_(model.effective_end.is_(None), model.effective_end >= as_of),
            )
        return self._page(statement, model, limit, offset, alphabetical=alphabetical)

    def _page(self, statement, model, limit, offset, alphabetical=False):
        count = self.session.scalar(select(func.count()).select_from(statement.subquery()))
        ordering = (
            (func.lower(model.name), model.code, model.id)
            if alphabetical
            else (model.created_at.desc(), model.id)
        )
        items = list(
            self.session.scalars(
                statement.order_by(*ordering).limit(limit).offset(offset)
            )
        )
        return {"items": items, "total": count, "limit": limit, "offset": offset}

    def effective(self, model, as_of: date, **filters):
        statement = select(model).where(
            model.effective_start <= as_of,
            or_(model.effective_end.is_(None), model.effective_end >= as_of),
        )
        for name, value in filters.items():
            statement = statement.where(getattr(model, name) == value)
        return list(self.session.scalars(statement.order_by(model.id)))

    def latest_salary(self, employee_id, as_of):
        return self.session.scalar(
            select(m.EmployeeSalary)
            .where(
                m.EmployeeSalary.employee_id == employee_id,
                m.EmployeeSalary.effective_date <= as_of,
            )
            .order_by(m.EmployeeSalary.effective_date.desc())
            .limit(1)
        )

    def financial_period(self, company_id, as_of):
        periods = list(
            self.session.scalars(
                select(m.CompanyFinancial).where(
                    m.CompanyFinancial.company_id == company_id,
                    m.CompanyFinancial.period_start <= as_of,
                    m.CompanyFinancial.period_end >= as_of,
                )
            )
        )
        if not periods:
            raise AppError(404, "NOT_FOUND", "No financial period covers this date")
        if len(periods) != 1:
            raise AppError(409, "AMBIGUOUS_PERIOD", "Specify an explicit financial period")
        return periods[0]

    def idempotency(self, company_id, operation, key, request_hash):
        record_id = self.session.scalar(
            insert(m.IdempotencyRecord)
            .values(
                id=uuid4(),
                company_id=company_id,
                actor_id=self.actor.id,
                operation=operation,
                key=key,
                request_hash=request_hash,
            )
            .on_conflict_do_nothing()
            .returning(m.IdempotencyRecord.id)
        )
        if record_id:
            return self.session.get(m.IdempotencyRecord, record_id)
        record = self.session.scalar(
            select(m.IdempotencyRecord).where(
                m.IdempotencyRecord.company_id == company_id,
                m.IdempotencyRecord.actor_id == self.actor.id,
                m.IdempotencyRecord.operation == operation,
                m.IdempotencyRecord.key == key,
            )
        )
        if record.request_hash != request_hash:
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "Key was used for another request")
        return record

    def finalize(self, recommendation, version, saved_at):
        return self.update_versioned(recommendation, version, {"saved_at": saved_at})


def identity(session: Session, issuer: str, subject: str):
    return session.scalar(
        select(m.User).where(
            m.User.issuer == issuer, m.User.subject == subject, m.User.active.is_(True)
        )
    )


def memberships(session: Session, user_id: UUID):
    return list(session.scalars(select(m.Membership).where(m.Membership.user_id == user_id)))
