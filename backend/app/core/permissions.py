from enum import StrEnum

from app.core.exceptions import AppError


class Role(StrEnum):
    ADMIN = "ADMIN"
    HR = "HR"
    STAKEHOLDER = "STAKEHOLDER"


CAPABILITIES = {
    "read": frozenset(Role),
    "write": {Role.ADMIN, Role.HR},
    "analyze": {Role.ADMIN, Role.HR},
    "simulate": frozenset(Role),
    "save": frozenset(Role),
    "manage": {Role.ADMIN},
}


def require_capability(role: str, capability: str):
    if role not in CAPABILITIES.get(capability, set()):
        raise AppError(403, "FORBIDDEN", "Operation is not permitted")
