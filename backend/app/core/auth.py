"""Supabase Auth JWT verification without exposing secret keys."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Header
from jwt import PyJWKClient

from app.core.config import Settings, get_settings
from app.core.errors import LifeFormError


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str | None
    role: str


@lru_cache
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url)


def verify_supabase_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    """Validate a Supabase Auth access token via JWKS."""
    if not token:
        raise LifeFormError(401, "UNAUTHORIZED", "Missing bearer token.")
    try:
        jwk_client = _jwks_client(settings.supabase_jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience="authenticated",
            issuer=issuer,
        )
        sub = payload.get("sub")
        if not sub:
            raise LifeFormError(401, "UNAUTHORIZED", "Token missing subject claim.")
        return AuthenticatedUser(
            user_id=str(sub),
            email=payload.get("email"),
            role=str(payload.get("role", "authenticated")),
        )
    except LifeFormError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Authentication token expired.") from exc
    except jwt.PyJWTError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Invalid authentication token.") from exc


async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if not settings.require_auth and not authorization:
        return AuthenticatedUser(user_id="local-dev-user", email=None, role="local_dev")

    if not authorization or not authorization.lower().startswith("bearer "):
        raise LifeFormError(401, "UNAUTHORIZED", "Authorization Bearer token required.")

    token = authorization.split(" ", 1)[1].strip()
    return verify_supabase_jwt(token, settings)
