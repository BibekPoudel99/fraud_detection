"""Admin user-management operations.

Routes own transaction commits. Service functions validate, mutate and flush.
"""

import asyncio
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import (
    AuditLog,
    InvestigationNote,
    Role,
    Transaction,
    User,
    WatchlistEntry,
)
from app.pagination import Page, PageParams, paginate
from app.services.passwords import hash_password


async def list_users(
    db: AsyncSession,
    params: PageParams,
    q: str | None = None,
    role: str | None = None,
    user_status: str | None = None,
) -> Page[User]:
    """Return a stable, filtered and server-paginated user list."""

    statement = (
        select(User)
        .join(Role, User.role_id == Role.id)
        .options(selectinload(User.role))
    )

    if q:
        statement = statement.where(User.email.ilike(f"%{q.strip()}%"))

    if role:
        statement = statement.where(Role.name == role)

    if user_status == "active":
        statement = statement.where(
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    elif user_status == "inactive":
        statement = statement.where(
            User.is_active.is_(False),
            User.deleted_at.is_(None),
        )
    elif user_status == "deleted":
        statement = statement.where(User.deleted_at.is_not(None))
    elif user_status is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Status must be active, inactive, or deleted",
        )

    statement = statement.order_by(User.email.asc(), User.id.asc())
    return await paginate(db, statement, params)


async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    role_name: str,
) -> User:
    """Create a user using an existing role and the shared password service."""

    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    role = await db.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid user role",
        )

    user = User(
        email=email,
        password_hash=await asyncio.to_thread(hash_password, password),
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def _get_user(db: AsyncSession, user_id: int) -> User:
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
    return user


async def _lock_active_admins(db: AsyncSession) -> list[int]:
    """Lock active admin rows while checking last-admin safety."""

    statement = (
        select(User.id)
        .join(Role, User.role_id == Role.id)
        .where(
            Role.name == RoleName.ADMIN.value,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
        .order_by(User.id)
        .with_for_update()
    )
    return list((await db.scalars(statement)).all())


async def _protect_admin_removal(
    db: AsyncSession,
    actor: CurrentUser,
    target: User,
    *,
    remains_active_admin: bool,
) -> None:
    """Prevent self-removal and removal of the final active administrator."""

    if target.id == actor.id and not remains_active_admin:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot deactivate or remove your own account",
        )

    was_active_admin = (
        target.role.name == RoleName.ADMIN.value
        and target.is_active
        and target.deleted_at is None
    )

    if was_active_admin and not remains_active_admin:
        active_admin_ids = await _lock_active_admins(db)
        if len(active_admin_ids) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active administrator cannot be removed",
            )


async def update_user(
    db: AsyncSession,
    actor: CurrentUser,
    user_id: int,
    *,
    role_name: str | None = None,
    is_active: bool | None = None,
    password: str | None = None,
) -> User:
    """Update role, activation state and/or password."""

    user = await _get_user(db, user_id)

    new_role = user.role
    if role_name is not None:
        new_role = await db.scalar(
            select(Role).where(Role.name == role_name)
        )
        if new_role is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid user role",
            )

    resulting_active = user.is_active if is_active is None else is_active
    resulting_deleted_at = user.deleted_at

    if resulting_active:
        resulting_deleted_at = None

    remains_active_admin = (
        new_role.name == RoleName.ADMIN.value
        and resulting_active
        and resulting_deleted_at is None
    )

    await _protect_admin_removal(
        db,
        actor,
        user,
        remains_active_admin=remains_active_admin,
    )

    if role_name is not None:
        user.role = new_role
        user.role_id = new_role.id

    if is_active is not None:
        user.is_active = is_active
        if is_active:
            user.deleted_at = None

    if password is not None:
        user.password_hash = await asyncio.to_thread(hash_password, password)

    await db.flush()
    await db.refresh(user)
    return user


async def _has_activity(db: AsyncSession, user_id: int) -> bool:
    """Check every user-linked record that prevents a hard delete."""

    activity_checks = (
        select(Transaction.transaction_id)
        .where(Transaction.owner_user_id == user_id)
        .limit(1),
        select(InvestigationNote.id)
        .where(InvestigationNote.author_user_id == user_id)
        .limit(1),
        select(WatchlistEntry.id)
        .where(WatchlistEntry.added_by_user_id == user_id)
        .limit(1),
        select(AuditLog.id)
        .where(AuditLog.actor_user_id == user_id)
        .limit(1),
    )

    for statement in activity_checks:
        if await db.scalar(statement) is not None:
            return True

    return False


async def delete_user(
    db: AsyncSession,
    actor: CurrentUser,
    user_id: int,
) -> str:
    """Hard-delete users without activity; otherwise retain a soft-deleted row.

    Returns 'deleted' or 'deactivated' so the Admin UI can explain the outcome.
    """

    user = await _get_user(db, user_id)

    remains_active_admin = False
    await _protect_admin_removal(
        db,
        actor,
        user,
        remains_active_admin=remains_active_admin,
    )

    if await _has_activity(db, user.id):
        user.is_active = False
        user.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        return "deactivated"

    await db.delete(user)
    await db.flush()
    return "deleted"
