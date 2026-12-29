from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import DEFAULT_JWT_SECRET, Settings
from app.core.exceptions import AppError
from app.core.permissions import require_capability
from app.core.security import (
    LOCAL_ISSUER,
    TOKEN_ALGORITHM,
    TOKEN_AUDIENCE,
    TokenVerifier,
    hash_password,
    verify_password,
)
from app.main import create_app

SECRET = "unit-test-jwt-secret-that-is-at-least-32-bytes"


def settings(**overrides):
    return Settings(_env_file=None, auth_jwt_secret=SECRET, **overrides)


def make_token(secret=SECRET, **overrides):
    now = datetime.now(UTC)
    claims = {
        "sub": "ecis-dev-admin",
        "iss": LOCAL_ISSUER,
        "aud": TOKEN_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "token_use": "access",
    } | overrides
    return jwt.encode(claims, secret, algorithm=TOKEN_ALGORITHM)


def test_health_and_openapi():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get("/health", headers={"X-Request-ID": "test-health"})
        assert response.json() == {"status": "ok"}
        assert response.headers["X-Request-ID"] == "test-health"
        assert client.get("/api/v1/companies").status_code == 401
        schema = client.get("/openapi.json").json()
        assert "/api/v1/auth/login" in schema["paths"]
        assert "/api/v1/recommendations/generate" in schema["paths"]
        assert schema["paths"]["/api/v1/employees"]["get"]["security"]


def test_local_token_issue_and_verify():
    verifier = TokenVerifier(settings(auth_token_ttl_minutes=15))
    claims = verifier.verify(verifier.issue("ecis-dev-admin"))
    assert claims["sub"] == "ecis-dev-admin"
    assert claims["iss"] == LOCAL_ISSUER
    assert claims["aud"] == TOKEN_AUDIENCE
    assert claims["token_use"] == "access"
    assert claims["exp"] - claims["iat"] == 900
    assert verifier.ttl_seconds == 900


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://other.invalid"},
        {"aud": "another-api"},
        {"exp": datetime.now(UTC) - timedelta(minutes=5)},
        {"iat": datetime.now(UTC) + timedelta(hours=1)},
        {"token_use": "id"},
        {"token_use": None},
        {"sub": ""},
    ],
)
def test_invalid_claims(changes):
    with pytest.raises(AppError) as exc:
        TokenVerifier(settings()).verify(make_token(**changes))
    assert exc.value.status == 401


def test_invalid_or_tampered_tokens():
    verifier = TokenVerifier(settings())
    unsigned = jwt.encode({"sub": "admin"}, key="", algorithm="none")
    wrong_secret = make_token(secret="another-secret-that-is-at-least-32-bytes-long")
    for value in (unsigned, "invalid", wrong_secret, make_token()[:-10] + "AAAAAAAAAA"):
        with pytest.raises(AppError) as exc:
            verifier.verify(value)
        assert exc.value.status == 401


def test_password_hashing():
    encoded = hash_password("correct horse battery")
    assert encoded.startswith("scrypt$")
    assert "correct horse battery" not in encoded
    assert encoded != hash_password("correct horse battery")
    assert verify_password("correct horse battery", encoded)
    assert not verify_password("wrong password", encoded)
    assert not verify_password("correct horse battery", "malformed")
    assert not verify_password("correct horse battery", None)
    with pytest.raises(ValueError):
        hash_password("short")


def test_production_rejects_default_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+psycopg://ecis:strongpass@db:5432/ecis",
        )


def test_production_accepts_explicit_jwt_secret():
    config = Settings(
        _env_file=None,
        environment="production",
        auth_jwt_secret="p" * 32,
        database_url="postgresql+psycopg://ecis:strongpass@db:5432/ecis",
        cors_origins=["https://ecis.example.com"],
    )
    assert config.auth_jwt_secret.get_secret_value() != DEFAULT_JWT_SECRET


def test_short_jwt_secret_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_jwt_secret="too-short")


def test_deny_unknown_capability():
    with pytest.raises(AppError):
        require_capability("ADMIN", "unconfigured")
    with pytest.raises(AppError):
        require_capability("STAKEHOLDER", "write")
