"""Admin-only JSON API for user management."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.pagination import PageParams, page_params
from app.services.users import create_user, delete_user, list_users, update_user


router = APIRouter(prefix="/admin/users", tags=["admin users"])


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=8, max_length=72)
    role: str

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

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        allowed = {item.value for item in RoleName}
        if value not in allowed:
            raise ValueError("Invalid user role")
        return value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str | None = None
    is_active: bool | None = None
    password: SecretStr | None = Field(default=None, min_length=8, max_length=72)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str | None) -> str | None:
        if value is not None and value not in {item.value for item in RoleName}:
            raise ValueError("Invalid user role")
        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value().encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes")
        return value


def _user_payload(user) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role.name,
        "is_active": user.is_active,
        "deleted_at": user.deleted_at,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


@router.get("")
async def get_users(
    q: str | None = Query(default=None, max_length=254),
    role: str | None = Query(default=None),
    user_status: str | None = Query(default=None, alias="status"),
    params: PageParams = Depends(page_params),
    db: AsyncSession = Depends(get_db),
    admin: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    """Search and paginate user accounts."""

    if role is not None and role not in {item.value for item in RoleName}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid user role",
        )

    result = await list_users(
        db,
        params,
        q=q,
        role=role,
        user_status=user_status,
    )

    return {
        "items": [_user_payload(item) for item in result.items],
        "total": result.total,
        "page": result.page,
        "page_size": result.page_size,
        "pages": result.pages,
        "has_prev": result.has_prev,
        "has_next": result.has_next,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_user(
    payload: UserCreate,
    db: AsyncSession = Depends(get_db),
    admin: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    """Create an account with a securely hashed password."""

    try:
        user = await create_user(
            db,
            email=payload.email,
            password=payload.password.get_secret_value(),
            role_name=payload.role,
        )
        await db.commit()
        await db.refresh(user, attribute_names=["role"])
        return _user_payload(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )
    except Exception:
        await db.rollback()
        raise


@router.get("/{user_id}")
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    """Retrieve one account."""

    from sqlalchemy import select
    from sqlalchemy.orm import joinedload
    from app.models import User

    user = await db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.id == user_id)
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    return _user_payload(user)


@router.patch("/{user_id}")
async def patch_user(
    user_id: int,
    payload: UserUpdate,
    db: AsyncSession = Depends(get_db),
    admin: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    """Update role, activation state, or password."""

    if not payload.model_fields_set.intersection({"role", "is_active", "password"}):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one user field must be provided for update",
        )

    password = (
        payload.password.get_secret_value()
        if payload.password is not None
        else None
    )

    try:
        user = await update_user(
            db,
            admin,
            user_id,
            role_name=payload.role,
            is_active=payload.is_active,
            password=password,
        )
        await db.commit()
        await db.refresh(user, attribute_names=["role"])
        return _user_payload(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The requested user update conflicts with an existing record",
        )
    except Exception:
        await db.rollback()
        raise


@router.delete("/{user_id}")
async def remove_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    """Hard-delete an account without activity; otherwise soft-delete it."""

    try:
        outcome = await delete_user(db, admin, user_id)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    if outcome == "deactivated":
        return {
            "outcome": "deactivated",
            "message": "Account deactivated, record retained.",
        }

    return {
        "outcome": "deleted",
        "message": "Account permanently deleted.",
    }
