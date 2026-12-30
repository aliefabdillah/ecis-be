import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import router
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AppError,
    application_error,
    database_error,
    http_error,
    integrity_error,
    validation_error,
)
from app.core.logging import RequestLoggingMiddleware
from app.core.security import TokenVerifier
from app.db.session import session_factory
from app.schemas.common import HealthOut


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    sessions = session_factory(settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        sessions.kw["bind"].dispose()

    logging.basicConfig(level=settings.log_level)
    app = FastAPI(
        title="ECIS Backend",
        version="0.1.0",
        description="Compensation analysis and simulations. Final compensation decisions remain human.",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.environment != "production" else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.token_verifier = TokenVerifier(settings)
    app.add_exception_handler(AppError, application_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(IntegrityError, integrity_error)
    app.add_exception_handler(DBAPIError, database_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.include_router(router)

    @app.get("/health", response_model=HealthOut, tags=["Health"])
    def health():
        return HealthOut(status="ok")

    return app


app = create_app()
