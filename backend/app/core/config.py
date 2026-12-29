from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "development-only-change-me-jwt-secret-32bytes"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://ecis:configure-me@localhost:5432/ecis"
    )
    auth_jwt_secret: SecretStr = SecretStr(DEFAULT_JWT_SECRET)
    auth_token_ttl_minutes: int = Field(default=480, ge=1, le=10080)
    cors_origins: list[str] = []
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    log_level: str = "INFO"

    @field_validator("auth_jwt_secret")
    @classmethod
    def strong_jwt_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("AUTH_JWT_SECRET must be at least 32 bytes")
        return value

    @model_validator(mode="after")
    def production_settings(self):
        if "*" in self.cors_origins or "*" in self.trusted_hosts:
            raise ValueError("Explicit origins and trusted hosts are required")
        for origin in self.cors_origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("CORS origins must be absolute HTTP(S) origins")
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                raise ValueError("CORS origins cannot contain a path, query or fragment")
        if self.environment == "production":
            for origin in self.cors_origins:
                parsed = urlparse(origin)
                if parsed.scheme != "https" or parsed.hostname in {"localhost", "127.0.0.1"}:
                    raise ValueError("Production browser origins require HTTPS")
            secret = self.auth_jwt_secret.get_secret_value()
            if any(
                marker in secret for marker in ("change-me", "development-only", "replace-with")
            ):
                raise ValueError("Configure a unique production AUTH_JWT_SECRET")
            if "configure-me" in self.database_url.get_secret_value():
                raise ValueError("Configure production database credentials")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
