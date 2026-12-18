"""Admin Users CRUD API and service acceptance tests."""
import asyncio
import os

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services import users as users_service
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import (AuditLog, FraudPrediction, InvestigationNote, ModelVersion, Role, Transaction, User, WatchlistEntry)
from app.services.passwords import verify_password


ADMIN = CurrentUser(id=900, email="admin@test.local", role="admin")
ANALYST = CurrentUser(id=901, email="analyst@test.local", role="fraud_analyst")
CUSTOMER = CurrentUser(id=902, email="customer@test.local", role="customer")


async def seed_roles(db):
    roles = {}
    for role_name in RoleName:
        role = await db.scalar(select(Role).where(Role.name == role_name.value))
        if role is None:
            role = Role(name=role_name.value)
            db.add(role)
            await db.flush()
        roles[role_name.value] = role
    return roles


async def add_user(db, email, role_name="customer", *, active=True, deleted_at=None):
    roles = await seed_roles(db)
    user = User(
        email=email,
        password_hash="test-only-password-hash",
        role_id=roles[role_name].id,
        is_active=active,
        deleted_at=deleted_at,
    )
    db.add(user)
    await db.flush()
    return user


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "path", "kwargs", "expected_admin"),
    [
        ("GET", "/admin/users", {}, 200),
        (
            "POST",
            "/admin/users",
            {"json": {
                "email": "route-create@test.local",
                "password": "StrongPassword123!",
                "role": "customer",
            }},
            201,
        ),
        ("GET", "/admin/users/999999", {}, 404),
        ("PATCH", "/admin/users/999999", {"json": {"is_active": False}}, 404),
        ("DELETE", "/admin/users/999999", {}, 404),
    ],
)
@pytest.mark.parametrize(
    ("actor", "expected"),
    [
        (None, 401),
        (CUSTOMER, 403),
        (ANALYST, 403),
        (ADMIN, None),
    ],
)
async def test_all_users_routes_are_admin_only(
    make_client,
    db_session,
    method,
    path,
    kwargs,
    expected_admin,
    actor,
    expected,
):
    await seed_roles(db_session)

    async with make_client(actor) as client:
        response = await client.request(method, path, **kwargs)

    expected_status = expected_admin if actor == ADMIN else expected
    assert response.status_code == expected_status, response.text


@pytest.mark.anyio
async def test_list_users_search_role_status_and_pagination(
    make_client,
    db_session,
):
    await add_user(db_session, "alpha-customer@test.local", "customer")
    await add_user(db_session, "beta-customer@test.local", "customer")
    await add_user(db_session, "gamma-analyst@test.local", "fraud_analyst")
    await add_user(
        db_session,
        "inactive-customer@test.local",
        "customer",
        active=False,
    )
    await db_session.commit()

    async with make_client(ADMIN) as client:
        search = await client.get(
            "/admin/users",
            params={"q": "alpha", "status": "active"},
        )
        role_filter = await client.get(
            "/admin/users",
            params={"role": "fraud_analyst"},
        )
        inactive_filter = await client.get(
            "/admin/users",
            params={"status": "inactive"},
        )
        page_one = await client.get(
            "/admin/users",
            params={"page": 1, "page_size": 1},
        )
        page_two = await client.get(
            "/admin/users",
            params={"page": 2, "page_size": 1},
        )

    assert search.status_code == 200
    assert [item["email"] for item in search.json()["items"]] == [
        "alpha-customer@test.local"
    ]

    assert role_filter.status_code == 200
    assert all(item["role"] == "fraud_analyst" for item in role_filter.json()["items"])

    assert inactive_filter.status_code == 200
    assert all(item["is_active"] is False for item in inactive_filter.json()["items"])

    assert page_one.status_code == 200
    assert page_two.status_code == 200
    assert page_one.json()["page"] == 1
    assert page_two.json()["page"] == 2
    assert len(page_one.json()["items"]) == 1
    assert len(page_two.json()["items"]) == 1
    assert page_one.json()["items"][0]["email"] < page_two.json()["items"][0]["email"]


@pytest.mark.anyio
async def test_list_users_rejects_invalid_filters(make_client, db_session):
    await seed_roles(db_session)

    async with make_client(ADMIN) as client:
        bad_status = await client.get("/admin/users", params={"status": "unknown"})
        bad_role = await client.get("/admin/users", params={"role": "superuser"})

    assert bad_status.status_code == 422
    assert bad_role.status_code == 422


@pytest.mark.anyio
async def test_create_user_normalizes_email_and_hashes_password(
    make_client,
    db_session,
):
    await seed_roles(db_session)

    async with make_client(ADMIN) as client:
        response = await client.post(
            "/admin/users",
            json={
                "email": "  NEW.USER@EXAMPLE.COM ",
                "password": "StrongPassword123!",
                "role": "customer",
            },
        )

    assert response.status_code == 201, response.text
    assert response.json()["email"] == "new.user@example.com"
    assert response.json()["role"] == "customer"
    assert response.json()["is_active"] is True

    user = await db_session.scalar(
        select(User).where(User.email == "new.user@example.com")
    )
    assert user is not None
    assert user.password_hash != "StrongPassword123!"
    assert verify_password("StrongPassword123!", user.password_hash)


@pytest.mark.anyio
async def test_create_user_rejects_duplicate_email(make_client, db_session):
    await add_user(db_session, "existing@test.local")

    async with make_client(ADMIN) as client:
        response = await client.post(
            "/admin/users",
            json={
                "email": "existing@test.local",
                "password": "StrongPassword123!",
                "role": "customer",
            },
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "Email already registered"


@pytest.mark.anyio
async def test_create_user_rejects_invalid_payload(make_client, db_session):
    await seed_roles(db_session)

    async with make_client(ADMIN) as client:
        invalid_role = await client.post(
            "/admin/users",
            json={
                "email": "invalid-role@test.local",
                "password": "StrongPassword123!",
                "role": "root",
            },
        )
        short_password = await client.post(
            "/admin/users",
            json={
                "email": "short-password@test.local",
                "password": "short",
                "role": "customer",
            },
        )
        extra_field = await client.post(
            "/admin/users",
            json={
                "email": "extra-field@test.local",
                "password": "StrongPassword123!",
                "role": "customer",
                "is_admin": True,
            },
        )

    assert invalid_role.status_code == 422
    assert short_password.status_code == 422
    assert extra_field.status_code == 422


@pytest.mark.anyio
async def test_get_user_returns_account(make_client, db_session):
    user = await add_user(db_session, "detail@test.local")
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.get(f"/admin/users/{user.id}")

    assert response.status_code == 200
    assert response.json()["id"] == user.id
    assert response.json()["email"] == user.email


@pytest.mark.anyio
async def test_update_user_role_activation_and_password(
    make_client,
    db_session,
):
    user = await add_user(db_session, "update@test.local")
    await db_session.commit()

    async with make_client(ADMIN) as client:
        role_response = await client.patch(
            f"/admin/users/{user.id}",
            json={"role": "fraud_analyst"},
        )
        password_response = await client.patch(
            f"/admin/users/{user.id}",
            json={"password": "NewStrongPassword123!"},
        )
        deactivate_response = await client.patch(
            f"/admin/users/{user.id}",
            json={"is_active": False},
        )

    assert role_response.status_code == 200, role_response.text
    assert role_response.json()["role"] == "fraud_analyst"

    assert password_response.status_code == 200, password_response.text
    refreshed = await db_session.get(User, user.id)
    assert refreshed is not None
    assert verify_password("NewStrongPassword123!", refreshed.password_hash)

    assert deactivate_response.status_code == 200, deactivate_response.text
    assert deactivate_response.json()["is_active"] is False


@pytest.mark.anyio
async def test_update_user_rejects_invalid_role(make_client, db_session):
    user = await add_user(db_session, "bad-role-update@test.local")
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.patch(
            f"/admin/users/{user.id}",
            json={"role": "superuser"},
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_admin_cannot_deactivate_own_account(make_client, db_session):
    admin = await add_user(db_session, "self-admin@test.local", "admin")
    await db_session.commit()
    actor = CurrentUser(id=admin.id, email=admin.email, role="admin")

    async with make_client(actor) as client:
        response = await client.patch(
            f"/admin/users/{admin.id}",
            json={"is_active": False},
        )

    assert response.status_code == 409
    assert "own account" in response.json()["detail"]


@pytest.mark.anyio
async def test_admin_cannot_delete_own_account(make_client, db_session):
    admin = await add_user(db_session, "self-delete@test.local", "admin")
    await db_session.commit()
    actor = CurrentUser(id=admin.id, email=admin.email, role="admin")

    async with make_client(actor) as client:
        response = await client.delete(f"/admin/users/{admin.id}")

    assert response.status_code == 409


@pytest.mark.anyio
async def test_last_active_admin_cannot_be_removed(make_client, db_session):
    last_admin = await add_user(db_session, "last-admin@test.local", "admin")
    last_admin_id = last_admin.id
    await db_session.commit()

    # Simulate an Admin dependency whose identity is not the target account.
    # This isolates the last-active-admin guard from the separate self-removal guard.
    synthetic_actor = CurrentUser(
        id=999999,
        email="other-admin@test.local",
        role="admin",
    )

    async with make_client(synthetic_actor) as client:
        response = await client.delete(f"/admin/users/{last_admin_id}")

    assert response.status_code == 409
    assert "last active administrator" in response.json()["detail"]

    retained = await db_session.get(User, last_admin_id)
    assert retained is not None
    assert retained.is_active is True


@pytest.mark.anyio
async def test_delete_user_without_activity_hard_deletes(
    make_client,
    db_session,
):
    target = await add_user(db_session, "hard-delete@test.local")
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.delete(f"/admin/users/{target.id}")

    assert response.status_code == 200
    assert response.json()["outcome"] == "deleted"

    deleted = await db_session.get(User, target.id)
    assert deleted is None


@pytest.mark.anyio
async def test_delete_user_with_transaction_soft_deletes(
    make_client,
    db_session,
):
    target = await add_user(db_session, "soft-delete@test.local")
    await db_session.flush()

    transaction = Transaction(
        transaction_id="USER-DELETE-ACTIVITY-001",
        type="TRANSFER",
        amount=250.0,
        name_dest="DESTINATION_ACCOUNT",
        source="customer_submit",
        owner_user_id=target.id,
    )
    db_session.add(transaction)
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.delete(f"/admin/users/{target.id}")

    assert response.status_code == 200
    assert response.json()["outcome"] == "deactivated"
    assert "record retained" in response.json()["message"]

    retained = await db_session.get(User, target.id)
    assert retained is not None
    assert retained.is_active is False
    assert retained.deleted_at is not None

    # The original email remains reserved after soft deletion.
    async with make_client(ADMIN) as client:
        duplicate = await client.post(
            "/admin/users",
            json={
                "email": "soft-delete@test.local",
                "password": "StrongPassword123!",
                "role": "customer",
            },
        )

    assert duplicate.status_code == 409


@pytest.mark.anyio
async def test_deleted_status_filter_includes_soft_deleted_users(
    make_client,
    db_session,
):
    target = await add_user(
        db_session,
        "already-deleted@test.local",
        active=False,
        deleted_at=datetime.now(timezone.utc),
    )
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.get(
            "/admin/users",
            params={"status": "deleted"},
        )

    assert response.status_code == 200
    assert target.id in {item["id"] for item in response.json()["items"]}

@pytest.mark.anyio
async def test_update_user_rejects_empty_patch(make_client, db_session):
    user = await add_user(db_session, "empty-patch@test.local")
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.patch(f"/admin/users/{user.id}", json={})

    assert response.status_code == 422


@pytest.mark.anyio
async def test_last_active_admin_cannot_be_demoted(make_client, db_session):
    last_admin = await add_user(
        db_session,
        "last-admin-demotion@test.local",
        "admin",
    )
    last_admin_id = last_admin.id
    await db_session.commit()

    synthetic_actor = CurrentUser(
        id=999999,
        email="other-admin@test.local",
        role="admin",
    )

    async with make_client(synthetic_actor) as client:
        response = await client.patch(
            f"/admin/users/{last_admin_id}",
            json={"role": "customer"},
        )

    assert response.status_code == 409
    assert "last active administrator" in response.json()["detail"]

    retained = await db_session.get(User, last_admin_id)
    assert retained is not None
    assert retained.role.name == "admin"
    assert retained.is_active is True


@pytest.mark.anyio
async def test_delete_user_with_investigation_note_soft_deletes(
    make_client,
    db_session,
):
    target = await add_user(db_session, "note-author@test.local")
    transaction = Transaction(
        transaction_id="USER-DELETE-NOTE-001",
        type="TRANSFER",
        amount=100.0,
        name_dest="NOTE_DEST",
        source="customer_submit",
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    db_session.add(
        InvestigationNote(
            transaction_id=transaction.transaction_id,
            author_user_id=target.id,
            body="Investigation note retained for audit context.",
        )
    )
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.delete(f"/admin/users/{target.id}")

    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "deactivated"

    retained = await db_session.get(User, target.id)
    assert retained is not None
    assert retained.is_active is False
    assert retained.deleted_at is not None


@pytest.mark.anyio
async def test_delete_user_with_watchlist_entry_soft_deletes(
    make_client,
    db_session,
):
    target = await add_user(db_session, "watchlist-author@test.local")

    db_session.add(
        WatchlistEntry(
            account="WATCHLIST-DELETE-001",
            status="ACTIVE",
            reason="Test activity retention",
            added_by_user_id=target.id,
        )
    )
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.delete(f"/admin/users/{target.id}")

    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "deactivated"

    retained = await db_session.get(User, target.id)
    assert retained is not None
    assert retained.is_active is False
    assert retained.deleted_at is not None


@pytest.mark.anyio
async def test_delete_user_with_audit_log_soft_deletes(
    make_client,
    db_session,
):
    target = await add_user(db_session, "audit-actor@test.local")

    model_version = ModelVersion(
        version="user-delete-test-v1",
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version="1.0.0",
        threshold_review=0.50,
        threshold_high_risk=0.90,
        metrics=None,
        artifact_path="test-artifact",
    )
    db_session.add(model_version)

    transaction = Transaction(
        transaction_id="USER-DELETE-AUDIT-001",
        type="TRANSFER",
        amount=100.0,
        name_dest="AUDIT_DEST",
        source="customer_submit",
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    from datetime import datetime, timezone

    prediction = FraudPrediction(
        transaction_id=transaction.transaction_id,
        model_version=model_version.version,
        fraud_probability=0.80,
        risk_tier="REVIEW",
        threshold_review=0.50,
        threshold_high_risk=0.90,
        features={},
        inference_ms=1.0,
        event_ingested_at=datetime.now(timezone.utc),
        decision_written_at=datetime.now(timezone.utc),
    )
    db_session.add(prediction)
    await db_session.flush()

    db_session.add(
        AuditLog(
            prediction_id=prediction.id,
            actor_user_id=target.id,
            review_status="CONFIRMED_FRAUD",
        )
    )
    await db_session.commit()

    async with make_client(ADMIN) as client:
        response = await client.delete(f"/admin/users/{target.id}")

    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "deactivated"

    retained = await db_session.get(User, target.id)
    assert retained is not None
    assert retained.is_active is False
    assert retained.deleted_at is not None


@pytest.mark.anyio
async def test_concurrent_admin_removal_cannot_remove_all_admins(
    db_session,
    monkeypatch,
):
    database_url = os.environ["TEST_DATABASE_URL"]

    # Create two active administrators.
    admin_a = await add_user(
        db_session, "concurrent-admin-a@test.local", "admin"
    )
    admin_b = await add_user(
        db_session, "concurrent-admin-b@test.local", "admin"
    )

    admin_a_id = admin_a.id
    admin_b_id = admin_b.id
    await db_session.commit()

    # Both operations must reach the locking function before either proceeds.
    original_lock = users_service._lock_active_admins
    arrived = 0
    arrival_lock = asyncio.Lock()
    both_arrived = asyncio.Event()

    async def synchronized_lock(db):
        nonlocal arrived

        async with arrival_lock:
            arrived += 1
            if arrived == 2:
                both_arrived.set()

        await both_arrived.wait()
        return await original_lock(db)

    monkeypatch.setattr(
        users_service,
        "_lock_active_admins",
        synchronized_lock,
    )

    # Independent sessions are essential for real database concurrency.
    engine = create_async_engine(database_url)
    session_factory = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    actor = CurrentUser(
        id=999999,
        email="external-admin@test.local",
        role="admin",
    )

    async def remove_admin(admin_id):
        async with session_factory() as session:
            try:
                result = await users_service.delete_user(
                    session, actor, admin_id
                )
                await session.commit()
                return ("success", result)

            except HTTPException as exc:
                await session.rollback()
                return ("rejected", exc.status_code, exc.detail)

            except Exception:
                await session.rollback()
                raise

    try:
        results = await asyncio.gather(
            remove_admin(admin_a_id),
            remove_admin(admin_b_id),
        )

        # Exactly one removal should succeed.
        assert sum(result[0] == "success" for result in results) == 1
        assert sum(result[0] == "rejected" for result in results) == 1

        rejected = next(
            result for result in results if result[0] == "rejected"
        )
        assert rejected[1] == 409
        assert "last active administrator" in rejected[2]

        # The database must retain exactly one active administrator.
        async with session_factory() as session:
            remaining_admins = await session.scalars(
                select(User.id)
                .join(Role, User.role_id == Role.id)
                .where(
                    Role.name == "admin",
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )

            assert len(list(remaining_admins)) == 1

    finally:
        await engine.dispose()