"""Tests for customer transaction submission and ownership."""

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import FraudPrediction, Role, Transaction, User
from app.services.transactions import get_owned_transaction


async def create_test_user(db_session, role_name, email):
    role = await db_session.scalar(
        select(Role).where(Role.name == role_name.value)
    )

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

    return CurrentUser(
        id=user.id,
        email=user.email,
        role=role_name.value,
    )


VALID_PAYLOAD = {
    "type": "TRANSFER",
    "amount": 2500.00,
    "name_dest": "ACCOUNT_123",
}


@pytest.mark.anyio
async def test_customer_can_submit_transaction(make_client, db_session):
    customer = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "customer-submit@example.com",
    )

    async with make_client(customer) as client:
        response = await client.post(
            "/api/transactions",
            json=VALID_PAYLOAD,
        )

    assert response.status_code == 201

    body = response.json()
    assert body["transaction_id"].startswith("customer:")
    assert body["source"] == "customer_submit"
    assert body["scoring_status"] == "NOT_SCORED"
    assert body["prediction"] is None

    transaction = await db_session.get(
        Transaction,
        body["transaction_id"],
    )

    assert transaction is not None
    assert transaction.owner_user_id == customer.id
    assert transaction.step is None
    assert transaction.name_orig is None
    assert transaction.oldbalance_org is None
    assert transaction.newbalance_orig is None
    assert transaction.oldbalance_dest is None
    assert transaction.newbalance_dest is None

    prediction = await db_session.scalar(
        select(FraudPrediction).where(
            FraudPrediction.transaction_id == body["transaction_id"]
        )
    )
    assert prediction is None


@pytest.mark.anyio
async def test_admin_can_submit_transaction(make_client, db_session):
    admin = await create_test_user(
        db_session,
        RoleName.ADMIN,
        "admin-submit@example.com",
    )

    async with make_client(admin) as client:
        response = await client.post(
            "/api/transactions",
            json=VALID_PAYLOAD,
        )

    assert response.status_code == 201

    transaction = await db_session.get(
        Transaction,
        response.json()["transaction_id"],
    )
    assert transaction is not None
    assert transaction.owner_user_id == admin.id


@pytest.mark.anyio
async def test_analyst_cannot_submit_transaction(make_client, db_session):
    analyst = await create_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "analyst-submit@example.com",
    )

    async with make_client(analyst) as client:
        response = await client.post(
            "/api/transactions",
            json=VALID_PAYLOAD,
        )

    assert response.status_code == 403


@pytest.mark.anyio
async def test_anonymous_user_cannot_submit_transaction(make_client):
    async with make_client() as client:
        response = await client.post(
            "/api/transactions",
            json=VALID_PAYLOAD,
        )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_customer_can_only_see_own_transactions(
    make_client,
    db_session,
):
    customer_one = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "customer-one@example.com",
    )
    customer_two = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "customer-two@example.com",
    )

    async with make_client(customer_one) as client:
        first = await client.post(
            "/api/transactions",
            json=VALID_PAYLOAD,
        )

    async with make_client(customer_two) as client:
        second = await client.post(
            "/api/transactions",
            json={
                "type": "PAYMENT",
                "amount": 700.0,
                "name_dest": "ACCOUNT_456",
            },
        )

    assert first.status_code == 201
    assert second.status_code == 201

    async with make_client(customer_one) as client:
        response = await client.get("/api/transactions/mine")

    assert response.status_code == 200

    body = response.json()
    transaction_ids = {
        item["transaction_id"] for item in body["items"]
    }

    assert first.json()["transaction_id"] in transaction_ids
    assert second.json()["transaction_id"] not in transaction_ids


@pytest.mark.anyio
async def test_analyst_cannot_access_customer_transaction_history(
    make_client,
    db_session,
):
    analyst = await create_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "analyst-history@example.com",
    )

    async with make_client(analyst) as client:
        response = await client.get("/api/transactions/mine")

    assert response.status_code == 403


@pytest.mark.anyio
async def test_invalid_transaction_amount_is_rejected(
    make_client,
    db_session,
):
    customer = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "invalid-amount@example.com",
    )

    payload = {**VALID_PAYLOAD, "amount": 0}

    async with make_client(customer) as client:
        response = await client.post(
            "/api/transactions",
            json=payload,
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_invalid_transaction_type_is_rejected(
    make_client,
    db_session,
):
    customer = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "invalid-type@example.com",
    )

    payload = {**VALID_PAYLOAD, "type": "UNKNOWN"}

    async with make_client(customer) as client:
        response = await client.post(
            "/api/transactions",
            json=payload,
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_customer_cannot_inject_owner_or_source(
    make_client,
    db_session,
):
    customer = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "injection@example.com",
    )

    payload = {
        **VALID_PAYLOAD,
        "owner_user_id": 999,
        "source": "replay",
    }

    async with make_client(customer) as client:
        response = await client.post(
            "/api/transactions",
            json=payload,
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_customer_can_fetch_own_transaction_with_ownership_helper(db_session):
    customer = await create_test_user(
        db_session, RoleName.CUSTOMER, "owned-helper@example.com"
    )
    transaction = Transaction(
        transaction_id="owned-helper-transaction",
        type="TRANSFER",
        amount=100.0,
        name_dest="DEST_OWNED",
        source="customer_submit",
        owner_user_id=customer.id,
    )
    db_session.add(transaction)
    await db_session.flush()

    result = await get_owned_transaction(
        db_session, customer, transaction.transaction_id
    )

    assert result.transaction_id == transaction.transaction_id
    assert result.owner_user_id == customer.id


@pytest.mark.anyio
async def test_customer_cannot_fetch_another_customers_transaction(db_session):
    customer_one = await create_test_user(
        db_session, RoleName.CUSTOMER, "owner-one-helper@example.com"
    )
    customer_two = await create_test_user(
        db_session, RoleName.CUSTOMER, "owner-two-helper@example.com"
    )
    transaction = Transaction(
        transaction_id="other-owner-transaction",
        type="TRANSFER",
        amount=100.0,
        name_dest="DEST_OTHER",
        source="customer_submit",
        owner_user_id=customer_two.id,
    )
    db_session.add(transaction)
    await db_session.flush()

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await get_owned_transaction(
            db_session, customer_one, transaction.transaction_id
        )

    assert exc.value.status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role_name,email",
    [
        (RoleName.ADMIN, "admin-helper@example.com"),
        (RoleName.FRAUD_ANALYST, "analyst-helper@example.com"),
    ],
)
async def test_staff_can_fetch_any_transaction_with_ownership_helper(
    db_session, role_name, email
):
    staff = await create_test_user(db_session, role_name, email)
    customer = await create_test_user(
        db_session, RoleName.CUSTOMER, f"owner-{role_name.value}@example.com"
    )
    transaction = Transaction(
        transaction_id=f"staff-access-{role_name.value}",
        type="TRANSFER",
        amount=100.0,
        name_dest="DEST_STAFF",
        source="customer_submit",
        owner_user_id=customer.id,
    )
    db_session.add(transaction)
    await db_session.flush()

    result = await get_owned_transaction(
        db_session, staff, transaction.transaction_id
    )

    assert result.transaction_id == transaction.transaction_id


@pytest.mark.anyio
async def test_ownership_helper_returns_404_for_missing_transaction(db_session):
    customer = await create_test_user(
        db_session, RoleName.CUSTOMER, "missing-helper@example.com"
    )

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await get_owned_transaction(
            db_session, customer, "transaction-does-not-exist"
        )

    assert exc.value.status_code == 404
