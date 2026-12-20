"""Authenticate Supabase access tokens and resolve PackProof permissions."""

from functools import lru_cache
from time import time
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import PyJWKClientConnectionError
from pydantic import BaseModel, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import select

from app.database import DatabaseSession, ErrorResponse
from app.models import Profile, Role, UserRole
from app.settings import AuthSettings

bearer = HTTPBearer(auto_error=False)
auth_responses = {
    401: {"model": ErrorResponse, "description": "Missing or invalid session"},
    403: {"model": ErrorResponse, "description": "Access denied"},
    503: {
        "model": ErrorResponse,
        "description": "Authentication or database unavailable",
    },
}
router = APIRouter(prefix="/api/v1/auth", tags=["Identity"], responses=auth_responses)


class Identity(BaseModel):
    user_id: UUID
    email: str


class CurrentUser(Identity):
    display_name: str
    role: Role


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
    )


@lru_cache(maxsize=1)
def signing_keys() -> tuple[str, jwt.PyJWKClient]:
    try:
        issuer = AuthSettings().issuer
    except ValidationError:
        raise HTTPException(503, "Authentication unavailable") from None
    return issuer, jwt.PyJWKClient(
        f"{issuer}/.well-known/jwks.json", lifespan=300, timeout=5
    )


def verify_identity(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Identity:
    if not credentials or len(credentials.credentials) > 16384:
        raise unauthorized()
    token = credentials.credentials
    try:
        # The header only selects a key from our own project's JWKS.
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "ES256" or not isinstance(header.get("kid"), str):
            raise unauthorized()
        issuer, keys = signing_keys()
        key = keys.get_signing_key(header["kid"])
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["ES256"],
            issuer=issuer,
            audience="authenticated",
            leeway=2,
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "session_id", "email"],
                "strict_aud": True,
            },
        )
        # Allow slightly different issuer clocks without extending token lifetime.
        if not isinstance(claims["exp"], int) or claims["exp"] <= time():
            raise unauthorized()
        if claims.get("role") != "authenticated" or claims.get("is_anonymous"):
            raise unauthorized()
        UUID(str(claims["session_id"]))
        return Identity(user_id=UUID(claims["sub"]), email=claims["email"])
    except SettingsError, OSError, PyJWKClientConnectionError:
        raise HTTPException(503, "Authentication unavailable") from None
    except jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError:
        raise unauthorized() from None


def current_user(
    identity: Annotated[Identity, Depends(verify_identity)], session: DatabaseSession
) -> CurrentUser:
    row = session.execute(
        select(Profile.display_name, UserRole.role)
        .join(UserRole, Profile.user_id == UserRole.user_id)
        .where(Profile.user_id == identity.user_id, Profile.active.is_(True))
    ).one_or_none()
    if row is None:
        raise HTTPException(403, "Access denied")
    return CurrentUser(
        **identity.model_dump(), display_name=row.display_name, role=row.role
    )


Authenticated = Annotated[CurrentUser, Depends(current_user)]


def require_roles(*allowed: Role):
    """Gate a route by role. Services must also check ownership and stage."""

    def check(user: Authenticated) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(403, "Access denied")
        return user

    return check


@router.get("/me")
def me(user: Authenticated) -> CurrentUser:
    """Return the verified identity and current database-backed role."""
    return user
