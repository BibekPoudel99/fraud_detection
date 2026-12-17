"""Tests for investigation-note and watchlist APIs."""

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import InvestigationNote, Role, Transaction, User, WatchlistEntry


async def add_user(db_session, role_name: RoleName, email: str) -> CurrentUser:
    role = await db_session.scalar(select(Role).where(Role.name == role_name.value))
    if role is None:
        role = Role(name=role_name.value)
        db_session.add(role)
        await db_session.flush()
    user = User(
        email=email,
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(user)
    await db_session.flush()
    return CurrentUser(id=user.id, email=user.email, role=role_name.value)


async def add_transaction(db_session, transaction_id: str) -> None:
    db_session.add(
        Transaction(
            transaction_id=transaction_id,
            type="TRANSFER",
            amount=10,
            name_dest="DEST_1",
            source="replay",
        )
    )
    await db_session.flush()


@pytest.mark.anyio
async def test_notes_are_searchable_paginated_and_analysts_only_see_their_own(
    make_client, db_session
):
    analyst = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "casework-analyst@example.com"
    )
    other_analyst = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "casework-other@example.com"
    )
    await add_transaction(db_session, "casework-tx-1")
    await add_transaction(db_session, "casework-tx-2")
    db_session.add_all(
        [
            InvestigationNote(
                transaction_id="casework-tx-1",
                author_user_id=analyst.id,
                body="Verified transfer",
            ),
            InvestigationNote(
                transaction_id="casework-tx-2",
                author_user_id=other_analyst.id,
                body="Different analyst note",
            ),
        ]
    )
    await db_session.commit()

    async with make_client(analyst) as client:
        own_notes = await client.get(
            "/api/notes", params={"q": "Verified", "page_size": 1}
        )
        create = await client.post(
            "/api/notes",
            json={
                "transaction_id": "casework-tx-1",
                "body": "  Follow-up complete  ",
            },
        )

    assert own_notes.status_code == 200
    assert own_notes.json()["total"] == 1
    assert own_notes.json()["items"][0]["body"] == "Verified transfer"
    assert create.status_code == 201
    assert create.json()["body"] == "Follow-up complete"


@pytest.mark.anyio
async def test_analyst_can_edit_delete_own_note_but_not_another_analysts(
    make_client, db_session
):
    analyst = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "casework-owner@example.com"
    )
    other = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "casework-nonowner@example.com"
    )
    await add_transaction(db_session, "casework-owner-tx")
    owned_note = InvestigationNote(
        transaction_id="casework-owner-tx",
        author_user_id=analyst.id,
        body="Owned note",
    )
    other_note = InvestigationNote(
        transaction_id="casework-owner-tx",
        author_user_id=other.id,
        body="Other note",
    )
    db_session.add_all([owned_note, other_note])
    await db_session.commit()

    async with make_client(analyst) as client:
        edit_own = await client.patch(
            f"/api/notes/{owned_note.id}", json={"body": "Updated"}
        )
        edit_other = await client.patch(
            f"/api/notes/{other_note.id}", json={"body": "Not allowed"}
        )
        delete_own = await client.delete(f"/api/notes/{owned_note.id}")

    assert edit_own.status_code == 200
    assert edit_own.json()["body"] == "Updated"
    assert edit_other.status_code == 403
    assert delete_own.status_code == 204
    assert await db_session.get(InvestigationNote, owned_note.id) is None


@pytest.mark.anyio
async def test_watchlist_create_filter_update_and_delete(make_client, db_session):
    analyst = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "watchlist-analyst@example.com"
    )

    async with make_client(analyst) as client:
        created = await client.post(
            "/api/watchlist",
            json={
                "account": "  ACCOUNT_001 ",
                "status": "UNDER_REVIEW",
                "reason": "  Verify ownership  ",
            },
        )
        filtered = await client.get(
            "/api/watchlist",
            params={"account": "ACCOUNT", "status": "UNDER_REVIEW"},
        )
        updated = await client.patch(
            f"/api/watchlist/{created.json()['id']}",
            json={"status": "CLEARED", "reason": None},
        )
        deleted = await client.delete(f"/api/watchlist/{created.json()['id']}")

    assert created.status_code == 201
    assert created.json()["account"] == "ACCOUNT_001"
    assert created.json()["reason"] == "Verify ownership"
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert updated.status_code == 200
    assert updated.json()["status"] == "CLEARED"
    assert updated.json()["reason"] is None
    assert deleted.status_code == 204
    assert await db_session.scalar(select(WatchlistEntry.id)) is None


@pytest.mark.anyio
async def test_watchlist_rejects_invalid_status_and_date_range(make_client, db_session):
    analyst = await add_user(
        db_session, RoleName.FRAUD_ANALYST, "watchlist-validation@example.com"
    )
    async with make_client(analyst) as client:
        invalid_status = await client.post(
            "/api/watchlist",
            json={"account": "ACCOUNT_002", "status": "UNKNOWN"},
        )
        invalid_dates = await client.get(
            "/api/watchlist",
            params={"date_from": "2025-02-01", "date_to": "2025-01-01"},
        )
    assert invalid_status.status_code == 422
    assert invalid_dates.status_code == 422
