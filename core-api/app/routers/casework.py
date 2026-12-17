"""Investigation notes and account watchlist APIs."""

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import WATCHLIST_STATUSES, RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.casework import InvestigationNote, WatchlistEntry
from app.models.transaction import Transaction
from app.models.user import User
from app.pagination import PageParams, page_params


router = APIRouter(prefix="/api", tags=["casework"])
CASEWORK_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("transaction_id", "body")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be empty")
        return value


class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=5000)

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Note cannot be empty")
        return value


class WatchlistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account: str = Field(min_length=1, max_length=64)
    status: str = "ACTIVE"
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("account")
    @classmethod
    def strip_account(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Account cannot be empty")
        return value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in WATCHLIST_STATUSES:
            raise ValueError("Invalid watchlist status")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class WatchlistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account: str | None = Field(default=None, min_length=1, max_length=64)
    status: str | None = None
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("account")
    @classmethod
    def strip_account(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Account cannot be empty")
        return value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is not None and value not in WATCHLIST_STATUSES:
            raise ValueError("Invalid watchlist status")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


async def _get_note(db: AsyncSession, note_id: int) -> InvestigationNote:
    note = await db.get(InvestigationNote, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Note not found")
    return note


def _note_payload(note: InvestigationNote, author_email: str) -> dict:
    return {
        "id": note.id,
        "transaction_id": note.transaction_id,
        "author_user_id": note.author_user_id,
        "author_email": author_email,
        "body": note.body,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
    }


async def _get_watchlist_entry(
    db: AsyncSession, entry_id: int
) -> WatchlistEntry:
    entry = await db.get(WatchlistEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Watchlist entry not found")
    return entry


def _watchlist_payload(entry: WatchlistEntry, added_by_email: str) -> dict:
    return {
        "id": entry.id,
        "account": entry.account,
        "status": entry.status,
        "reason": entry.reason,
        "added_by_user_id": entry.added_by_user_id,
        "added_by_email": added_by_email,
        "created_at": entry.created_at,
        "updated_at": entry.updated_at,
    }


@router.get("/notes")
async def list_notes(
    q: str | None = Query(default=None, max_length=200),
    transaction_id: str | None = Query(default=None, max_length=64),
    author_email: str | None = Query(default=None, max_length=254),
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    statement = (
        select(InvestigationNote, User.email)
        .join(User, User.id == InvestigationNote.author_user_id)
    )
    if user.role != RoleName.ADMIN.value:
        statement = statement.where(InvestigationNote.author_user_id == user.id)
    elif author_email:
        statement = statement.where(User.email.ilike(f"%{author_email.strip()}%"))
    if q:
        statement = statement.where(
            InvestigationNote.body.contains(q.strip(), autoescape=True)
        )
    if transaction_id:
        statement = statement.where(
            InvestigationNote.transaction_id.startswith(
                transaction_id.strip(), autoescape=True
            )
        )

    page_statement = statement.order_by(
        InvestigationNote.created_at.desc(), InvestigationNote.id.desc()
    )
    total = await db.scalar(
        select(func.count()).select_from(page_statement.order_by(None).subquery())
    )
    rows = (
        await db.execute(
            page_statement.limit(params.page_size).offset(params.offset)
        )
    ).all()
    return {
        "items": [_note_payload(note, email) for note, email in rows],
        "total": total or 0,
        "page": params.page,
        "page_size": params.page_size,
        "pages": max(1, ((total or 0) + params.page_size - 1) // params.page_size),
        "has_prev": params.page > 1,
        "has_next": params.page < max(
            1, ((total or 0) + params.page_size - 1) // params.page_size
        ),
    }


@router.post("/notes", status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreate,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    transaction_exists = await db.scalar(
        select(Transaction.transaction_id).where(
            Transaction.transaction_id == payload.transaction_id
        )
    )
    if transaction_exists is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transaction not found")

    note = InvestigationNote(
        transaction_id=payload.transaction_id,
        author_user_id=user.id,
        body=payload.body,
    )
    db.add(note)
    try:
        await db.commit()
        await db.refresh(note)
    except Exception:
        await db.rollback()
        raise
    return _note_payload(note, user.email)


@router.patch("/notes/{note_id}")
async def update_note(
    note_id: int,
    payload: NoteUpdate,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    note = await _get_note(db, note_id)
    if user.role != RoleName.ADMIN.value and note.author_user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may edit only your own notes")
    author_email = user.email
    if note.author_user_id != user.id:
        author_email = await db.scalar(
            select(User.email).where(User.id == note.author_user_id)
        )
    note.body = payload.body
    try:
        await db.commit()
        await db.refresh(note)
    except Exception:
        await db.rollback()
        raise
    return _note_payload(note, author_email or "")


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: int,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    note = await _get_note(db, note_id)
    if user.role != RoleName.ADMIN.value and note.author_user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may delete only your own notes")
    try:
        await db.delete(note)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/watchlist")
async def list_watchlist(
    account: str | None = Query(default=None, max_length=64),
    entry_status: str | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    if entry_status is not None and entry_status not in WATCHLIST_STATUSES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid watchlist status")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "date_from must not be after date_to")

    statement = select(WatchlistEntry, User.email).join(
        User, User.id == WatchlistEntry.added_by_user_id
    )
    if account:
        statement = statement.where(
            WatchlistEntry.account.contains(account.strip(), autoescape=True)
        )
    if entry_status:
        statement = statement.where(WatchlistEntry.status == entry_status)
    if date_from:
        statement = statement.where(
            WatchlistEntry.created_at >= datetime.combine(
                date_from, time.min, tzinfo=timezone.utc
            )
        )
    if date_to:
        statement = statement.where(
            WatchlistEntry.created_at < datetime.combine(
                date_to + timedelta(days=1), time.min, tzinfo=timezone.utc
            )
        )

    ordered = statement.order_by(
        WatchlistEntry.created_at.desc(), WatchlistEntry.id.desc()
    )
    total = await db.scalar(
        select(func.count()).select_from(ordered.order_by(None).subquery())
    )
    rows = (
        await db.execute(ordered.limit(params.page_size).offset(params.offset))
    ).all()
    pages = max(1, ((total or 0) + params.page_size - 1) // params.page_size)
    return {
        "items": [_watchlist_payload(entry, email) for entry, email in rows],
        "total": total or 0,
        "page": params.page,
        "page_size": params.page_size,
        "pages": pages,
        "has_prev": params.page > 1,
        "has_next": params.page < pages,
    }


@router.post("/watchlist", status_code=status.HTTP_201_CREATED)
async def create_watchlist_entry(
    payload: WatchlistCreate,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    entry = WatchlistEntry(
        account=payload.account,
        status=payload.status,
        reason=payload.reason,
        added_by_user_id=user.id,
    )
    db.add(entry)
    try:
        await db.commit()
        await db.refresh(entry)
    except Exception:
        await db.rollback()
        raise
    return _watchlist_payload(entry, user.email)


@router.patch("/watchlist/{entry_id}")
async def update_watchlist_entry(
    entry_id: int,
    payload: WatchlistUpdate,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    if not payload.model_fields_set:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "At least one watchlist field must be provided",
        )
    entry = await _get_watchlist_entry(db, entry_id)
    if payload.account is not None:
        entry.account = payload.account
    if payload.status is not None:
        entry.status = payload.status
    if "reason" in payload.model_fields_set:
        entry.reason = payload.reason
    try:
        await db.commit()
        await db.refresh(entry)
    except Exception:
        await db.rollback()
        raise
    email = await db.scalar(
        select(User.email).where(User.id == entry.added_by_user_id)
    )
    return _watchlist_payload(entry, email or "")


@router.delete("/watchlist/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_watchlist_entry(
    entry_id: int,
    user: CurrentUser = Depends(require_role(*CASEWORK_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    entry = await _get_watchlist_entry(db, entry_id)
    try:
        await db.delete(entry)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)
