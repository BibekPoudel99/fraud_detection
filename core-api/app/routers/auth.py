"""Customer registration and server-side Redis session authentication."""

import asyncio
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.constants import RoleName, SESSION_COOKIE_NAME
from app.db import get_db
from app.deps import CurrentUser, require_user
from app.models import Role, User
from app.services.passwords import hash_password, verify_password
from redis.exceptions import RedisError

from app.session import SESSION_ID_PATTERN, SESSION_KEY_PREFIX


router = APIRouter(prefix="/auth", tags=["authentication"])
identity_router = APIRouter(tags=["authentication"])

# Used for unknown, inactive, or soft-deleted accounts to reduce login
# timing differences. This hash is not associated with a real user.
DUMMY_PASSWORD_HASH = "$2b$12$vBa1uDzF/oPLCS6bkFzne.uC.KdpIj48YhwAmLBJKqDAG1Iie/LNa"


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()

        if (
            "@" not in value
            or value.startswith("@")
            or value.endswith("@")
            or any(character.isspace() for character in value)
        ):
            raise ValueError("Enter a valid email address")

        local, domain = value.rsplit("@", 1)

        if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise ValueError("Enter a valid email address")

        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes")
        return value


class RegistrationCredentials(Credentials):
    pass


class LoginCredentials(Credentials):
    pass



def _set_session_cookie(response: Response, session_id: str) -> None:
    settings = get_settings()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=settings.session_idle_timeout_seconds,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=get_settings().session_cookie_secure,
        samesite="lax",
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegistrationCredentials,
    db: AsyncSession = Depends(get_db),
):
    """Create a customer account. Public registration cannot assign privileged roles."""

    existing = await db.scalar(
        select(User.id).where(User.email == payload.email)
    )

    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    customer_role = await db.scalar(
        select(Role).where(Role.name == RoleName.CUSTOMER.value)
    )

    if customer_role is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Customer registration is temporarily unavailable",
        )

    password_hash = await asyncio.to_thread(
        hash_password,
        payload.password.get_secret_value(),
    )

    user = User(
        email=payload.email,
        password_hash=password_hash,
        role_id=customer_role.id,
    )

    db.add(user)

    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": RoleName.CUSTOMER.value,
        }
    }


@router.post("/login")
async def login(
    payload: LoginCredentials,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Verify credentials and issue a fresh opaque Redis session."""

    user = await db.scalar(
        select(User).where(
            User.email == payload.email,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )

    password_hash = (
        user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    )

    password_valid = await asyncio.to_thread(
        verify_password,
        payload.password.get_secret_value(),
        password_hash,
    )

    if user is None or not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    redis = getattr(request.app.state, "redis", None)

    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session service unavailable",
        )

    # Remove a previous session only if its ID has the expected format.
    old_session_id = request.cookies.get(SESSION_COOKIE_NAME)

    try:
        if old_session_id and SESSION_ID_PATTERN.fullmatch(old_session_id):
            await redis.delete(f"{SESSION_KEY_PREFIX}{old_session_id}")

        # Generate a completely new ID to prevent session fixation.
        session_id = secrets.token_urlsafe(32)
        session_key = f"{SESSION_KEY_PREFIX}{session_id}"

        session_payload = {
            "user_id": user.id,
            "email": user.email,
            "role": user.role.name,
        }

        await redis.set(
            session_key,
            json.dumps(session_payload, separators=(",", ":")),
            ex=get_settings().session_idle_timeout_seconds,
        )
    except RedisError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session service unavailable",
        )

    _set_session_cookie(response, session_id)

    role = user.role.name
    redirects = {
        RoleName.ADMIN.value: "/admin",
        RoleName.FRAUD_ANALYST.value: "/analyst",
        RoleName.CUSTOMER.value: "/customer",
    }

    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": role,
        },
        "redirect": redirects[role],
    }


@identity_router.get("/whoami")
async def whoami(user: CurrentUser = Depends(require_user)):
    """Return the identity resolved by Redis session middleware."""

    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
    }


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response):
    """Delete the current Redis session and expire the browser cookie."""

    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    redis = getattr(request.app.state, "redis", None)

    if session_id and redis is not None:
        if SESSION_ID_PATTERN.fullmatch(session_id):
            try:
                await redis.delete(f"{SESSION_KEY_PREFIX}{session_id}")
            except RedisError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Session service unavailable",
                )

    _clear_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
