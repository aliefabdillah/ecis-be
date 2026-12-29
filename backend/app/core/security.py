import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.core.exceptions import AppError

LOCAL_ISSUER = "local"
TOKEN_AUDIENCE = "ecis-api"
TOKEN_ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(salt)}${_encode(digest)}"


def verify_password(password: str, encoded: str | None) -> bool:
    if not encoded or len(password) > MAX_PASSWORD_LENGTH:
        return False
    try:
        scheme, n, r, p, salt, expected = encoded.split("$")
        if scheme != "scrypt" or (int(n), int(r), int(p)) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
            return False
        salt_bytes = _decode(salt)
        expected_bytes = _decode(expected)
    except (ValueError, TypeError):
        return False
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt_bytes,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=len(expected_bytes),
        )
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(actual, expected_bytes)


DUMMY_PASSWORD_HASH = hash_password("not-a-real-password-for-timing-only")


class TokenVerifier:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.secret = settings.auth_jwt_secret.get_secret_value()
        self.ttl_seconds = settings.auth_token_ttl_minutes * 60

    def issue(self, subject: str) -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": subject,
                "iss": LOCAL_ISSUER,
                "aud": TOKEN_AUDIENCE,
                "iat": now,
                "exp": now + timedelta(seconds=self.ttl_seconds),
                "token_use": "access",
            },
            self.secret,
            algorithm=TOKEN_ALGORITHM,
            headers={"typ": "at+jwt"},
        )

    def verify(self, token: str) -> dict:
        if len(token) > 16384:
            raise AppError(401, "INVALID_TOKEN", "Invalid access token")
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=[TOKEN_ALGORITHM],
                issuer=LOCAL_ISSUER,
                audience=TOKEN_AUDIENCE,
                options={"require": ["exp", "iat", "sub", "iss", "aud", "token_use"]},
                leeway=0,
            )
            if claims.get("token_use") != "access" or not claims["sub"]:
                raise jwt.InvalidTokenError()
            return claims
        except jwt.PyJWTError as exc:
            raise AppError(401, "INVALID_TOKEN", "Invalid access token") from exc
