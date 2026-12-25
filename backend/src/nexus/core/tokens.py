import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from jwt import InvalidTokenError

from nexus.platform.config import Settings
from nexus.platform.errors import AuthenticationError

ALGORITHM = "HS256"
ISSUER = "nexus-ai"
AUDIENCE = "nexus-api"


def hash_jti(jti: str) -> str:
    return hashlib.sha256(jti.encode("ascii")).hexdigest()


def create_token(
    *,
    settings: Settings,
    user_id: UUID,
    session_id: UUID,
    token_type: str,
    lifetime: timedelta,
    jti: str | None = None,
) -> tuple[str, str, datetime]:
    now = datetime.now(UTC)
    token_id = jti or secrets.token_urlsafe(32)
    expires_at = now + lifetime
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": token_id,
        "typ": token_type,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "nbf": now,
        "exp": expires_at,
    }
    encoded = jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)
    return encoded, token_id, expires_at


def decode_token(token: str, settings: Settings, expected_type: str) -> dict[str, object]:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["sub", "sid", "jti", "typ", "iat", "nbf", "exp"]},
        )
        if claims.get("typ") != expected_type or not isinstance(claims.get("jti"), str):
            raise InvalidTokenError("Invalid token claims")
        UUID(claims["sub"])
        UUID(claims["sid"])
        return claims
    except (InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise AuthenticationError from exc
