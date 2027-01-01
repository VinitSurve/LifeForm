"""Amazon Cognito User Pool API access-token verification via JWKS (RS256)."""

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
    provider: str = "cognito"
    scopes: tuple[str, ...] = ()


@lru_cache
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url)


def verify_cognito_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    """Validate an AWS Cognito User Pool OAuth 2.0 ACCESS token via JWKS.

    API authorization requires `token_use="access"`, valid `RS256` signature,
    exact `iss`, matching `client_id`, unexpired `exp`, and required scopes.
    ID tokens (`token_use="id"`) are rejected at API boundaries and reserved for
    client-side identity display only.
    """
    if not token or token.count(".") != 2:
        raise LifeFormError(401, "UNAUTHORIZED", "Invalid authentication token.")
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
        if token_use != "access":
            raise LifeFormError(
                401,
                "UNAUTHORIZED",
                "API requests require a Cognito access token (token_use=access).",
            )
        if payload.get("client_id") != settings.cognito_app_client_id:
            raise LifeFormError(401, "UNAUTHORIZED", "Cognito access token client_id mismatch.")

        raw_scope = str(payload.get("scope", "") or "")
        granted_scopes = tuple(s for s in raw_scope.split() if s)
        required_groups = [
            [alt.strip() for alt in req.split("|") if alt.strip()]
            for req in settings.cognito_required_scopes.split()
            if req.strip()
        ]
        if required_groups and not all(any(alt in granted_scopes for alt in group) for group in required_groups):
            raise LifeFormError(403, "FORBIDDEN", "Cognito access token lacks required OAuth scopes.")

        sub = payload.get("sub")
        if not sub:
            raise LifeFormError(401, "UNAUTHORIZED", "Cognito token missing subject claim.")
        return AuthenticatedUser(
            user_id=str(sub),
            email=None,
            role="authenticated",
            provider="cognito",
            scopes=granted_scopes,
        )
    except LifeFormError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Authentication token expired.") from exc
    except jwt.PyJWTError as exc:
        raise LifeFormError(401, "UNAUTHORIZED", "Invalid Cognito authentication token.") from exc


async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if not settings.require_auth and not authorization:
        return AuthenticatedUser(user_id="local-dev-user", email=None, role="local_dev", provider="local")

    if not authorization or not authorization.lower().startswith("bearer "):
        raise LifeFormError(401, "UNAUTHORIZED", "Authorization Bearer token required.")

    token = authorization.split(" ", 1)[1].strip()
    return verify_cognito_jwt(token, settings)
