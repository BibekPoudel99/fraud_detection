"""Authentication endpoint and Redis session integration tests."""

import json
from datetime import datetime, timezone

import httpx
import pytest

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.constants import RoleName
from app.db import get_db
from app.main import create_app
from app.models import Role, User


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.ttls = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = str(value)
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def expire(self, key, seconds):
        if key not in self.data:
            return False
        self.ttls[key] = seconds
        return True

    async def delete(self, key):
        self.ttls.pop(key, None)
        return int(self.data.pop(key, None) is not None)

@pytest.fixture
async def auth_client(db_session, monkeypatch):
    import app.session as session_module

    app = create_app()
    fake_redis = FakeRedis()

    app.state.redis = fake_redis
    app.state.session_idle_timeout_seconds = 1800

    # Make session middleware use the disposable test database.
    test_sessionmaker = async_sessionmaker(
        bind=db_session.bind,
        expire_on_commit=False,
    )
    monkeypatch.setattr(
        session_module,
        "get_sessionmaker",
        lambda: test_sessionmaker,
    )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db

    # Seed roles required by registration and authorization.
    for role_name in (
        RoleName.ADMIN.value,
        RoleName.FRAUD_ANALYST.value,
        RoleName.CUSTOMER.value,
    ):
        existing = await db_session.scalar(
            select(Role).where(Role.name == role_name)
        )
        if existing is None:
            db_session.add(Role(name=role_name))

    await db_session.commit()

    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        yield client, fake_redis


@pytest.mark.anyio
async def test_register_creates_customer_account(auth_client, db_session):
    client, _ = auth_client

    response = await client.post(
        "/auth/register",
        json={
            "email": "  CUSTOMER@EXAMPLE.COM ",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "customer@example.com"
    assert response.json()["user"]["role"] == RoleName.CUSTOMER.value

    user = await db_session.scalar(
        select(User).where(User.email == "customer@example.com")
    )
    assert user is not None
    assert user.password_hash != "StrongPassword123!"


@pytest.mark.anyio
async def test_duplicate_registration_returns_contract_response(auth_client):
    client, _ = auth_client
    payload = {
        "email": "duplicate@example.com",
        "password": "StrongPassword123!",
    }

    first = await client.post("/auth/register", json=payload)
    assert first.status_code == 201
    assert "set-cookie" not in first.headers

    duplicate = await client.post("/auth/register", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Email already registered"}
    assert "set-cookie" not in duplicate.headers


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("role_name", "expected_redirect"),
    [
        (RoleName.ADMIN.value, "/admin"),
        (RoleName.FRAUD_ANALYST.value, "/analyst"),
    ],
)
async def test_privileged_role_login_redirects(
    auth_client,
    db_session,
    role_name,
    expected_redirect,
):
    client, _ = auth_client
    email = f"{role_name.replace('_', '-')}-redirect@example.com"

    registration = await client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    user = await db_session.scalar(
        select(User).where(User.email == email)
    )
    role = await db_session.scalar(
        select(Role).where(Role.name == role_name)
    )
    assert user is not None
    assert role is not None

    # Update both the database relationship and the in-memory ORM state.
    user.role = role
    await db_session.commit()

    login = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )

    assert login.status_code == 200
    assert login.json()["user"]["role"] == role_name
    assert login.json()["redirect"] == expected_redirect


@pytest.mark.anyio
async def test_registration_rejects_privileged_role(auth_client):
    client, _ = auth_client

    response = await client.post(
        "/auth/register",
        json={
            "email": "attacker@example.com",
            "password": "StrongPassword123!",
            "role": "admin",
        },
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_login_me_and_logout(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "session@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": "session@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert login.status_code == 200
    assert login.json()["user"] == {
        "id": login.json()["user"]["id"],
        "email": "session@example.com",
        "role": RoleName.CUSTOMER.value,
    }
    assert login.json()["redirect"] == "/customer"

    session_cookie = client.cookies.get("session")
    assert session_cookie is not None
    assert len(session_cookie) >= 40

    session_key = f"auth:session:{session_cookie}"
    stored_session = json.loads(fake_redis.data[session_key])
    assert stored_session == {
        "user_id": login.json()["user"]["id"],
        "email": "session@example.com",
        "role": RoleName.CUSTOMER.value,
    }

    cookie = login.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    me_response = await client.get("/whoami")
    assert me_response.status_code == 200
    assert me_response.json() == {
        "id": login.json()["user"]["id"],
        "email": "session@example.com",
        "role": RoleName.CUSTOMER.value,
    }
    refreshed_cookie = me_response.headers.get("set-cookie", "").lower()
    assert "max-age=1800" in refreshed_cookie
    assert "httponly" in refreshed_cookie
    assert "samesite=lax" in refreshed_cookie

    blocked_logout = await client.post(
        "/auth/logout",
        headers={"Origin": "https://attacker.example"},
    )
    assert blocked_logout.status_code == 403
    assert session_key in fake_redis.data

    logout = await client.post(
        "/auth/logout",
        headers={"Origin": "http://test"},
    )
    assert logout.status_code == 204
    assert session_key not in fake_redis.data
    logout_cookie = logout.headers.get("set-cookie", "").lower()
    assert "max-age=0" in logout_cookie
    assert "max-age=1800" not in logout_cookie

    me_after_logout = await client.get("/whoami")
    assert me_after_logout.status_code == 401


@pytest.mark.anyio
async def test_login_rejects_wrong_password(auth_client):
    client, _ = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "wrong-password@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    response = await client.post(
        "/auth/login",
        json={
            "email": "wrong-password@example.com",
            "password": "IncorrectPassword123!",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_unknown_email_uses_dummy_password_hash(
    auth_client,
    monkeypatch,
):
    import app.routers.auth as auth_module

    client, _ = auth_client
    calls = []
    original_verify = auth_module.verify_password

    def verify_spy(password, password_hash):
        calls.append(password_hash)
        return original_verify(password, password_hash)

    monkeypatch.setattr(auth_module, "verify_password", verify_spy)

    response = await client.post(
        "/auth/login",
        json={
            "email": "unknown-account@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}
    assert calls == [auth_module.DUMMY_PASSWORD_HASH]


@pytest.mark.anyio
async def test_unknown_email_and_wrong_password_have_identical_responses(
    auth_client,
):
    client, _ = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "comparison@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    wrong_password = await client.post(
        "/auth/login",
        json={
            "email": "comparison@example.com",
            "password": "IncorrectPassword123!",
        },
    )

    unknown_email = await client.post(
        "/auth/login",
        json={
            "email": "missing-account@example.com",
            "password": "IncorrectPassword123!",
        },
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()

@pytest.mark.anyio
async def test_me_rejects_anonymous_user(auth_client):
    client, _ = auth_client

    response = await client.get("/whoami")

    assert response.status_code == 401

@pytest.mark.anyio
async def test_malformed_session_cookie_is_cleared(auth_client):
    client, _ = auth_client

    client.cookies.set("session", "invalid-cookie")

    response = await client.get("/whoami")

    assert response.status_code == 401
    assert "session=" in response.headers.get("set-cookie", "").lower()
    assert "max-age=0" in response.headers.get("set-cookie", "").lower()


@pytest.mark.anyio
async def test_invalid_redis_session_record_is_deleted(auth_client):
    client, fake_redis = auth_client

    session_id = "A" * 43
    session_key = f"auth:session:{session_id}"

    fake_redis.data[session_key] = "not-a-user-id"
    client.cookies.set("session", session_id)

    response = await client.get("/whoami")

    assert response.status_code == 401
    assert session_key not in fake_redis.data
    assert "max-age=0" in response.headers.get("set-cookie", "").lower()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "session_payload",
    [
        "{malformed-json",
        "null",
        "[]",
        '{"user_id": true, "email": "test@example.com", "role": "customer"}',
        '{"user_id": 123, "email": 456, "role": "customer"}',
        '{"user_id": 123, "email": "test@example.com", "role": "customer", "extra": true}',
    ],
)
async def test_malformed_redis_session_payload_is_rejected_and_deleted(
    auth_client,
    session_payload,
):
    client, fake_redis = auth_client

    session_id = "D" * 43
    session_key = f"auth:session:{session_id}"

    fake_redis.data[session_key] = session_payload
    client.cookies.set("session", session_id)

    response = await client.get("/whoami")

    assert response.status_code == 401
    assert session_key not in fake_redis.data
    assert "max-age=0" in response.headers.get("set-cookie", "").lower()


@pytest.mark.anyio
async def test_redis_failure_returns_503(auth_client, monkeypatch):
    from redis.exceptions import RedisError

    client, fake_redis = auth_client

    session_id = "B" * 43
    client.cookies.set("session", session_id)

    async def failing_get(key):
        raise RedisError("simulated Redis outage")

    monkeypatch.setattr(fake_redis, "get", failing_get)

    response = await client.get("/whoami")

    assert response.status_code == 503
    assert response.json()["detail"] == "Session service unavailable"


@pytest.mark.anyio
async def test_database_failure_during_session_lookup_returns_503(
    auth_client, monkeypatch
):
    from contextlib import asynccontextmanager

    from sqlalchemy.exc import OperationalError

    import app.session as session_module

    client, fake_redis = auth_client

    session_id = "C" * 43
    session_key = f"auth:session:{session_id}"

    fake_redis.data[session_key] = '{"user_id":123,"email":"db-outage@example.com","role":"customer"}'
    client.cookies.set("session", session_id)

    class BrokenDatabaseSession:
        async def scalar(self, statement):
            raise OperationalError(
                "SELECT",
                {},
                Exception("simulated database outage"),
            )

    @asynccontextmanager
    async def broken_session_context():
        yield BrokenDatabaseSession()

    monkeypatch.setattr(
        session_module,
        "get_sessionmaker",
        lambda: broken_session_context,
    )

    response = await client.get("/whoami")

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication service unavailable"

@pytest.mark.anyio
async def test_logout_rejects_missing_origin_for_session_cookie(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "no-origin@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": "no-origin@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200

    session_id = client.cookies.get("session")
    session_key = f"auth:session:{session_id}"
    assert session_key in fake_redis.data

    blocked = await client.post("/auth/logout")
    assert blocked.status_code == 403
    assert blocked.json() == {
        "detail": "Origin header required for session-authenticated request"
    }
    assert session_key in fake_redis.data

    # A same-origin logout remains valid and revokes the server-side session.
    response = await client.post(
        "/auth/logout",
        headers={"Origin": "http://test"},
    )
    assert response.status_code == 204
    assert session_key not in fake_redis.data

    me_response = await client.get("/whoami")
    assert me_response.status_code == 401






@pytest.mark.anyio
async def test_login_rotates_previous_session_id(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "rotation@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    first_login = await client.post(
        "/auth/login",
        json={
            "email": "rotation@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert first_login.status_code == 200

    old_session_id = client.cookies.get("session")
    old_session_key = f"auth:session:{old_session_id}"
    assert old_session_key in fake_redis.data

    second_login = await client.post(
        "/auth/login",
        headers={"Origin": "http://test"},
        json={
            "email": "rotation@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert second_login.status_code == 200

    new_session_id = client.cookies.get("session")
    new_session_key = f"auth:session:{new_session_id}"

    assert new_session_id != old_session_id
    assert old_session_key not in fake_redis.data
    assert new_session_key in fake_redis.data

    response = await client.get("/whoami")
    assert response.status_code == 200


@pytest.mark.anyio
async def test_expired_redis_session_is_rejected_and_cookie_cleared(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "expired-session@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": "expired-session@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200

    session_id = client.cookies.get("session")
    session_key = f"auth:session:{session_id}"

    # Simulate Redis expiring the session before the next request.
    await fake_redis.delete(session_key)

    response = await client.get("/whoami")

    assert response.status_code == 401
    assert "session=" in response.headers.get("set-cookie", "").lower()
    assert "max-age=0" in response.headers.get("set-cookie", "").lower()


@pytest.mark.anyio
async def test_logout_cookie_replay_is_rejected(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "logout-replay@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": "logout-replay@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200

    old_session_id = client.cookies.get("session")
    old_session_key = f"auth:session:{old_session_id}"

    logout = await client.post("/auth/logout", headers={"Origin": "http://test"})
    assert logout.status_code == 204
    assert old_session_key not in fake_redis.data

    # Replay the old browser cookie after logout.
    client.cookies.set("session", old_session_id)

    replay = await client.get("/whoami")

    assert replay.status_code == 401
    assert old_session_key not in fake_redis.data
    assert "max-age=0" in replay.headers.get("set-cookie", "").lower()


@pytest.mark.anyio
async def test_authenticated_request_renews_redis_idle_ttl(auth_client):
    client, fake_redis = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": "ttl-renewal@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": "ttl-renewal@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200

    session_id = client.cookies.get("session")
    session_key = f"auth:session:{session_id}"

    assert fake_redis.ttls[session_key] == 1800

    response = await client.get("/whoami")

    assert response.status_code == 200
    assert fake_redis.ttls[session_key] == 1800




@pytest.mark.anyio
@pytest.mark.parametrize("account_state", ["inactive", "soft_deleted"])
async def test_login_rejects_inactive_and_soft_deleted_accounts(
    auth_client,
    db_session,
    account_state,
):
    client, _ = auth_client

    registration = await client.post(
        "/auth/register",
        json={
            "email": f"{account_state}@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    user = await db_session.scalar(
        select(User).where(User.email == f"{account_state}@example.com")
    )
    assert user is not None

    if account_state == "inactive":
        user.is_active = False
    else:
        user.deleted_at = datetime.now(timezone.utc)

    await db_session.commit()

    response = await client.post(
        "/auth/login",
        json={
            "email": f"{account_state}@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}
    assert client.cookies.get("session") is None



@pytest.mark.anyio
@pytest.mark.parametrize("account_state", ["inactive", "soft_deleted"])
async def test_existing_session_is_invalidated_when_account_becomes_unavailable(
    auth_client,
    db_session,
    account_state,
):
    client, fake_redis = auth_client
    email = f"session-{account_state}@example.com"

    registration = await client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200

    session_id = client.cookies.get("session")
    assert session_id is not None

    session_key = f"auth:session:{session_id}"
    assert session_key in fake_redis.data

    user = await db_session.scalar(
        select(User).where(User.email == email)
    )
    assert user is not None

    if account_state == "inactive":
        user.is_active = False
    else:
        user.deleted_at = datetime.now(timezone.utc)

    await db_session.commit()

    response = await client.get("/whoami")

    assert response.status_code == 401
    assert session_key not in fake_redis.data
    assert client.cookies.get("session") is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "password",
    [
        "Short7!",
        "A" * 73,
        ("é" * 36) + "a",
    ],
)
async def test_registration_enforces_password_boundaries(
    auth_client,
    password,
):
    client, _ = auth_client

    response = await client.post(
        "/auth/register",
        json={
            "email": "invalid-password@example.com",
            "password": password,
        },
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_registration_accepts_password_at_72_byte_limit(auth_client):
    client, _ = auth_client

    response = await client.post(
        "/auth/register",
        json={
            "email": "boundary-password@example.com",
            "password": "A" * 72,
        },
    )

    assert response.status_code == 201


@pytest.mark.anyio
async def test_real_redis_session_lifecycle(db_session, monkeypatch):
    """Verify login, TTL renewal, real expiry, logout, and replay against local Redis."""
    import asyncio
    import secrets

    from redis.asyncio import Redis
    from sqlalchemy.ext.asyncio import async_sessionmaker

    import app.session as session_module
    from app.db import get_db

    redis = Redis.from_url(
        "redis://localhost:6379/15",
        decode_responses=True,
        socket_connect_timeout=5,
    )

    session_key = None
    client = None

    try:
        assert await redis.ping()

        app = create_app()
        app.state.redis = redis
        app.state.session_idle_timeout_seconds = 1800

        test_sessionmaker = async_sessionmaker(
            bind=db_session.bind,
            expire_on_commit=False,
        )
        monkeypatch.setattr(
            session_module,
            "get_sessionmaker",
            lambda: test_sessionmaker,
        )

        async def override_db():
            yield db_session

        app.dependency_overrides[get_db] = override_db

        for role_name in (
            RoleName.ADMIN.value,
            RoleName.FRAUD_ANALYST.value,
            RoleName.CUSTOMER.value,
        ):
            existing = await db_session.scalar(
                select(Role).where(Role.name == role_name)
            )
            if existing is None:
                db_session.add(Role(name=role_name))

        await db_session.commit()

        transport = httpx.ASGITransport(app=app)
        client = httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        )

        email = f"redis-integration-{secrets.token_hex(8)}@example.com"
        password = "StrongPassword123!"

        registration = await client.post(
            "/auth/register",
            json={"email": email, "password": password},
        )
        assert registration.status_code == 201

        login = await client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        assert login.status_code == 200

        session_id = client.cookies.get("session")
        assert session_id is not None
        session_key = f"auth:session:{session_id}"

        stored = await redis.get(session_key)
        assert stored is not None

        import json
        payload = json.loads(stored)
        assert payload["email"] == email
        assert payload["role"] == RoleName.CUSTOMER.value

        initial_ttl = await redis.ttl(session_key)
        assert 0 < initial_ttl <= 1800

        # Shorten the TTL, then verify an authenticated request renews it.
        assert await redis.expire(session_key, 1200)

        me = await client.get("/whoami")
        assert me.status_code == 200
        assert me.json()["email"] == email

        renewed_ttl = await redis.ttl(session_key)
        assert renewed_ttl > 1200

        # Prove that Redis itself expires an idle session.
        assert await redis.expire(session_key, 2)
        await asyncio.sleep(2.2)

        assert await redis.exists(session_key) == 0

        expired_session = await client.get("/whoami")
        assert expired_session.status_code == 401

        # Log in again so logout and cookie-replay behavior remain covered.
        second_login = await client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        assert second_login.status_code == 200

        second_session_id = client.cookies.get("session")
        assert second_session_id is not None
        assert second_session_id != session_id

        session_id = second_session_id
        session_key = f"auth:session:{session_id}"
        assert await redis.exists(session_key) == 1

        logout = await client.post("/auth/logout", headers={"Origin": "http://test"})
        assert logout.status_code == 204
        assert await redis.exists(session_key) == 0

        # Replay the logged-out cookie.
        client.cookies.set("session", session_id)
        replay = await client.get("/whoami")

        assert replay.status_code == 401
        assert await redis.exists(session_key) == 0

    finally:
        if client is not None:
            await client.aclose()
        if session_key is not None:
            await redis.delete(session_key)
        await redis.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("secure_flag", "idle_timeout"),
    [
        (True, 1800),
        (False, 900),
    ],
)
async def test_login_cookie_security_and_timeout_follow_configuration(
    auth_client,
    monkeypatch,
    secure_flag,
    idle_timeout,
):
    from types import SimpleNamespace
    import app.routers.auth as auth_module

    client, fake_redis = auth_client

    email = f"cookie-config-{secure_flag}-{idle_timeout}@example.com"

    registration = await client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    monkeypatch.setattr(
        auth_module,
        "get_settings",
        lambda: SimpleNamespace(
            session_idle_timeout_seconds=idle_timeout,
            session_cookie_secure=secure_flag,
        ),
    )

    login = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )

    assert login.status_code == 200

    cookie = login.headers.get("set-cookie", "").lower()
    assert f"max-age={idle_timeout}" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert ("; secure" in cookie) is secure_flag

    session_id = client.cookies.get("session")
    assert session_id is not None

    session_key = f"auth:session:{session_id}"
    assert fake_redis.ttls[session_key] == idle_timeout


@pytest.mark.anyio
async def test_csrf_rejects_foreign_origin_for_anonymous_auth_requests(auth_client):
    client, _ = auth_client

    # Missing Origin remains allowed for a non-browser client.
    registration = await client.post(
        "/auth/register",
        json={
            "email": "csrf-anonymous@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    # A foreign Origin must be rejected even without an authenticated session.
    blocked_login = await client.post(
        "/auth/login",
        headers={"Origin": "https://attacker.example"},
        json={
            "email": "csrf-anonymous@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert blocked_login.status_code == 403
    assert blocked_login.json() == {"detail": "Cross-origin request rejected"}

    blocked_registration = await client.post(
        "/auth/register",
        headers={"Origin": "https://attacker.example"},
        json={
            "email": "csrf-blocked@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert blocked_registration.status_code == 403

    # A request from the ASGI client's own origin remains allowed.
    allowed_registration = await client.post(
        "/auth/register",
        headers={"Origin": "http://test"},
        json={
            "email": "csrf-same-origin@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert allowed_registration.status_code == 201

# ---------------------------------------------------------------------------
# B10: CSRF coverage for every registered state-changing HTTP operation
# ---------------------------------------------------------------------------

INTERNAL_TOKEN_MUTATION_ROUTES = {
    ("POST", "/internal/predictions"),
    ("POST", "/internal/nepse/analysis"),
}

CSRF_MUTATION_ROUTES = {
    ("POST", "/auth/register"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),

    ("POST", "/api/batch-uploads"),

    ("POST", "/api/reviews/{prediction_id}/decision"),
    ("POST", "/api/reviews/{prediction_id}/notes"),

    ("POST", "/api/transactions"),

    ("POST", "/admin/users"),
    ("PATCH", "/admin/users/{user_id}"),
    ("DELETE", "/admin/users/{user_id}"),
}


def test_csrf_inventory_covers_every_state_changing_http_route():
    from fastapi.routing import APIRoute

    app = create_app()

    def registered_api_routes(routes):
        for route in routes:
            if isinstance(route, APIRoute):
                yield route
            elif hasattr(route, "routes"):
                yield from registered_api_routes(route.routes)
            elif hasattr(route, "original_router"):
                yield from registered_api_routes(route.original_router.routes)

    all_mutations = {
        (method, route.path)
        for route in registered_api_routes(app.routes)
        for method in (route.methods or set())
        if method in {"POST", "PUT", "PATCH", "DELETE"}
    }

    actual_internal = {
        route for route in all_mutations
        if route[1].startswith("/internal/")
    }
    actual_browser = all_mutations - actual_internal

    assert actual_browser == CSRF_MUTATION_ROUTES, (
        "Browser CSRF inventory is incomplete or stale. "
        f"Missing from tests: {sorted(actual_browser - CSRF_MUTATION_ROUTES)}; "
        f"No longer registered: {sorted(CSRF_MUTATION_ROUTES - actual_browser)}"
    )
    assert actual_internal == INTERNAL_TOKEN_MUTATION_ROUTES, (
        "Internal-token mutation inventory is incomplete or stale. "
        f"Missing from tests: {sorted(actual_internal - INTERNAL_TOKEN_MUTATION_ROUTES)}; "
        f"No longer registered: {sorted(INTERNAL_TOKEN_MUTATION_ROUTES - actual_internal)}"
    )


@pytest.mark.anyio
async def test_csrf_policy_covers_every_browser_mutation_route(auth_client):
    client, fake_redis = auth_client

    # Obtain a real, valid browser session using the existing auth flow.
    registration = await client.post(
        "/auth/register",
        json={
            "email": "csrf-route-coverage@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201, registration.text

    login = await client.post(
        "/auth/login",
        json={
            "email": "csrf-route-coverage@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200, login.text

    session_id = client.cookies.get("session")
    assert session_id is not None

    session_key = f"auth:session:{session_id}"
    assert session_key in fake_redis.data

    # Use concrete paths for parameterized endpoints.
    mutation_paths = [
        ("POST", "/auth/register"),
        ("POST", "/auth/login"),
        ("POST", "/api/batch-uploads"),
        ("POST", "/api/reviews/1/decision"),
        ("POST", "/api/reviews/1/notes"),
        ("POST", "/api/transactions"),
        ("POST", "/admin/users"),
        ("PATCH", "/admin/users/999999"),
        ("DELETE", "/admin/users/999999"),
        # Keep logout last because the same-origin request revokes the session.
        ("POST", "/auth/logout"),
    ]

    import re

    tested_mutations = set()
    for method, concrete_path in mutation_paths:
        route_template = re.sub(
            r"^(/api/reviews/)\d+(/(?:decision|notes))$",
            r"\1{prediction_id}\2",
            concrete_path,
        )
        route_template = re.sub(
            r"^(/admin/users/)\d+$",
            r"\1{user_id}",
            route_template,
        )
        tested_mutations.add((method, route_template))

    assert tested_mutations == CSRF_MUTATION_ROUTES, (
        "CSRF behavior test paths differ from the registered browser "
        "mutation inventory. "
        f"Not exercised: "
        f"{sorted(CSRF_MUTATION_ROUTES - tested_mutations)}; "
        f"Unexpected: "
        f"{sorted(tested_mutations - CSRF_MUTATION_ROUTES)}"
    )
    assert len(mutation_paths) == len(tested_mutations), (
        "CSRF behavior test contains duplicate mutation paths."
    )

    for method, path in mutation_paths:
        # A browser session cookie without Origin must be rejected.
        missing_origin = await client.request(method, path)

        assert missing_origin.status_code == 403, (
            f"{method} {path} accepted a session cookie without Origin: "
            f"{missing_origin.status_code} {missing_origin.text}"
        )
        assert missing_origin.json()["detail"] == (
            "Origin header required for session-authenticated request"
        )

        # A foreign Origin must also be rejected.
        foreign_origin = await client.request(
            method,
            path,
            headers={"Origin": "https://attacker.example"},
        )

        assert foreign_origin.status_code == 403, (
            f"{method} {path} accepted a foreign Origin: "
            f"{foreign_origin.status_code} {foreign_origin.text}"
        )
        assert foreign_origin.json()["detail"] == (
            "Cross-origin request rejected"
        )

        # Same-origin requests must pass the CSRF middleware.
        # A later endpoint-level 401/403/422 is acceptable here.
        same_origin = await client.request(
            method,
            path,
            headers={"Origin": "http://test"},
        )

        detail = (
            same_origin.json().get("detail")
            if same_origin.headers.get("content-type", "").startswith(
                "application/json"
            )
            else None
        )

        assert not (
            isinstance(detail, str)
            and detail in {
                "Origin header required for session-authenticated request",
                "Cross-origin request rejected",
            }
        ), (
            f"{method} {path} was incorrectly blocked by CSRF despite "
            f"a same-origin header: {same_origin.status_code} "
            f"{same_origin.text}"
        )

    # The same-origin logout above should have revoked the session.
    assert session_key not in fake_redis.data
