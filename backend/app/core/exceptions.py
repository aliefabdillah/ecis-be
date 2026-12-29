from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, fields=None):
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields
        super().__init__(message)


def error_response(request: Request, status: int, code: str, message: str, fields=None):
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(
        status_code=status,
        content={
            "code": code,
            "message": message,
            "field_errors": fields or [],
            "request_id": getattr(request.state, "request_id", None),
        },
        headers=headers,
    )


async def application_error(request: Request, exc: AppError):
    return error_response(request, exc.status, exc.code, exc.message, exc.fields)


async def validation_error(request: Request, exc: RequestValidationError):
    fields = [
        {"field": ".".join(map(str, e["loc"])), "message": e["msg"], "type": e["type"]}
        for e in exc.errors()
    ]
    return error_response(request, 422, "VALIDATION_ERROR", "Invalid request", fields)


async def integrity_error(request: Request, exc: IntegrityError):
    return error_response(
        request,
        409,
        "DATA_CONFLICT",
        "A uniqueness, history or relationship constraint was violated",
    )


async def http_error(request: Request, exc: HTTPException):
    return error_response(request, exc.status_code, "HTTP_ERROR", str(exc.detail))


async def database_error(request: Request, exc):
    if getattr(exc.orig, "sqlstate", None) in {"40001", "40P01"}:
        return error_response(
            request,
            409,
            "TRANSACTION_RETRY",
            "Concurrent change; retry using the same idempotency key",
        )
    return error_response(request, 503, "DATABASE_UNAVAILABLE", "Database operation unavailable")
