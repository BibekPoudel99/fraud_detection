"""Test environment and shared fixtures (used by Bibek's, B's and C's tests).

The environment values exist only so Settings() validates; nothing connects to a real service
unless a test asks for `db_session` (needs TEST_DATABASE_URL, a THROWAWAY Postgres).

Endpoint tests that touch the database must use `make_client` (httpx.AsyncClient with an ASGI
transport), NOT fastapi.testclient.TestClient: TestClient runs the app in its own event loop,
and an asyncpg connection created in the test's loop cannot be used from another loop.
"""

import contextlib
import os

import httpx
import pytest

os.environ.setdefault("ENV", "dev")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/unused")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("SESSION_SECRET_KEY", "test-only-secret-key-with-more-than-32-chars")
os.environ.setdefault("INFERENCE_SERVICE_URL", "http://localhost:8001")
os.environ.setdefault("INTERNAL_API_TOKEN", "test-only-internal-token-with-more-than-32-chars")

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def db_session():
    """A session on a freshly created schema; all tables are dropped before and after.
    Skips (does not fail) when TEST_DATABASE_URL is not set."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL not set (needs a throwaway Postgres, see test_models_db.py)")
    assert "test" in TEST_DATABASE_URL.rsplit("/", 1)[-1].lower(), (
    "refusing to drop tables: the database name must contain 'test'"
    )
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models import Base

    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
def make_client(db_session):
    """Usage:
        async with make_client(CurrentUser(id=1, email="a@fraudmon.dev", role="admin")) as c:
            r = await c.get("/admin/users")
    `user=None` means anonymous. The database is `db_session`, so rows you add and commit in the
    test are visible to the app. Pass use_real_auth=True to skip the fake user and exercise the
    real session middleware (Member B's auth tests).
    """
    from app.db import get_db
    from app.deps import get_current_user
    from app.main import create_app

    @contextlib.asynccontextmanager
    async def _make(user=None, use_real_auth: bool = False):
        app = create_app()

        async def _db():
            yield db_session

        app.dependency_overrides[get_db] = _db
        if not use_real_auth:
            app.dependency_overrides[get_current_user] = lambda: user
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client

    return _make
