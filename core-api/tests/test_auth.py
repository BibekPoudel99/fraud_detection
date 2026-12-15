"""Authentication endpoint and Redis session integration tests."""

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

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = str(value)
        return True

    async def expire(self, key, seconds):
        return key in self.data

    async def delete(self, key):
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
        "/api/auth/register",
        json={
            "email": "  CUSTOMER@EXAMPLE.COM ",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 201
    assert response.json()["email"] == "customer@example.com"
    assert response.json()["role"] == RoleName.CUSTOMER.value

    user = await db_session.scalar(
        select(User).where(User.email == "customer@example.com")
    )
    assert user is not None
    assert user.password_hash != "StrongPassword123!"


@pytest.mark.anyio
async def test_registration_rejects_privileged_role(auth_client):
    client, _ = auth_client

    response = await client.post(
        "/api/auth/register",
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
        "/api/auth/register",
        json={
            "email": "session@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    login = await client.post(
        "/api/auth/login",
        json={
            "email": "session@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert login.status_code == 200
    assert login.json()["email"] == "session@example.com"

    session_cookie = client.cookies.get("session")
    assert session_cookie is not None
    assert len(session_cookie) >= 40

    session_key = f"auth:session:{session_cookie}"
    assert fake_redis.data.get(session_key) == str(login.json()["id"])

    cookie = login.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    me_response = await client.get("/api/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["email"] == "session@example.com"
    refreshed_cookie = me_response.headers.get("set-cookie", "").lower()
    assert "max-age=1800" in refreshed_cookie
    assert "httponly" in refreshed_cookie
    assert "samesite=lax" in refreshed_cookie

    blocked_logout = await client.post(
        "/api/auth/logout",
        headers={"Origin": "https://attacker.example"},
    )
    assert blocked_logout.status_code == 403
    assert session_key in fake_redis.data

    missing_origin_logout = await client.post("/api/auth/logout")
    assert missing_origin_logout.status_code == 403
    assert session_key in fake_redis.data

    logout = await client.post(
        "/api/auth/logout",
        headers={"Origin": "http://localhost:8080"},
    )
    assert logout.status_code == 204
    assert session_key not in fake_redis.data
    logout_cookie = logout.headers.get("set-cookie", "").lower()
    assert "max-age=0" in logout_cookie
    assert "max-age=1800" not in logout_cookie

    me_after_logout = await client.get("/api/auth/me")
    assert me_after_logout.status_code == 401


@pytest.mark.anyio
async def test_login_rejects_wrong_password(auth_client):
    client, _ = auth_client

    registration = await client.post(
        "/api/auth/register",
        json={
            "email": "wrong-password@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert registration.status_code == 201

    response = await client.post(
        "/api/auth/login",
        json={
            "email": "wrong-password@example.com",
            "password": "IncorrectPassword123!",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_me_rejects_anonymous_user(auth_client):
    client, _ = auth_client

    response = await client.get("/api/auth/me")

    assert response.status_code == 401

@pytest.mark.anyio
async def test_malformed_session_cookie_is_cleared(auth_client):
    client, _ = auth_client

    client.cookies.set("session", "invalid-cookie")

    response = await client.get("/api/auth/me")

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

    response = await client.get("/api/auth/me")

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

    response = await client.get("/api/auth/me")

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

    fake_redis.data[session_key] = "123"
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

    response = await client.get("/api/auth/me")

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication service unavailable"