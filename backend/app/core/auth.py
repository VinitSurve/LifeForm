"""Authentication JWT verification supporting Supabase Auth and AWS Cognito."""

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
    provider: str = "supabase"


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
            provider="supabase",
        )
    except LifeFormError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Authentication token expired.") from exc
    except jwt.PyJWTError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Invalid authentication token.") from exc


def verify_cognito_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    """Validate an AWS Cognito User Pool ID or Access JWT via JWKS."""
    if not token:
        raise LifeFormError(401, "UNAUTHORIZED", "Missing bearer token.")
    jwks_url = settings.resolved_cognito_jwks_url
    issuer = settings.resolved_cognito_issuer
    if not jwks_url or not issuer or not settings.cognito_app_client_id:
        raise LifeFormError(
            503,
            "AUTH_PROVIDER_NOT_CONFIGURED",
            "AWS Cognito User Pool configuration is incomplete.",
        )

    try:
        jwk_client = _jwks_client(jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"verify_aud": False},
        )
        token_use = payload.get("token_use")
        if token_use == "id":
            aud = payload.get("aud")
            if aud != settings.cognito_app_client_id:
                raise LifeFormError(401, "UNAUTHORIZED", "Cognito ID token audience mismatch.")
        elif token_use == "access":
            client_id = payload.get("client_id")
            if client_id != settings.cognito_app_client_id:
                raise LifeFormError(401, "UNAUTHORIZED", "Cognito access token client_id mismatch.")
        else:
            raise LifeFormError(401, "UNAUTHORIZED", "Unsupported Cognito token_use claim.")

        sub = payload.get("sub")
        if not sub:
            raise LifeFormError(401, "UNAUTHORIZED", "Cognito token missing subject claim.")
        return AuthenticatedUser(
            user_id=str(sub),
            email=payload.get("email"),
            role="authenticated",
            provider="cognito",
        )
    except LifeFormError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Authentication token expired.") from exc
    except jwt.PyJWTError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Invalid Cognito authentication token.") from exc


def verify_access_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    """Route JWT verification cleanly across supabase, cognito, or dual migration mode."""
    mode = settings.auth_provider.lower().strip()
    if mode == "cognito":
        return verify_cognito_jwt(token, settings)
    if mode == "dual":
        try:
            unverified = jwt.decode(token, options={"verify_signature": False})
        except jwt.PyJWTError as exc:
            raise LifeFormError(401, "UNAUTHORIZED", "Invalid authentication token.") from exc
        iss = str(unverified.get("iss", ""))
        cognito_issuer = settings.resolved_cognito_issuer
        if cognito_issuer and iss == cognito_issuer:
            return verify_cognito_jwt(token, settings)
        return verify_supabase_jwt(token, settings)
    return verify_supabase_jwt(token, settings)


async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if not settings.require_auth and not authorization:
        return AuthenticatedUser(user_id="local-dev-user", email=None, role="local_dev", provider="local")

    if not authorization or not authorization.lower().startswith("bearer "):
        raise LifeFormError(401, "UNAUTHORIZED", "Authorization Bearer token required.")

    token = authorization.split(" ", 1)[1].strip()
    return verify_access_jwt(token, settings)
