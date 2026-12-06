"""Async SQLAlchemy engine and session. Created lazily, so importing this module needs no settings."""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine:
    # timeout: asyncpg connect timeout in seconds, so /health answers 503 quickly if Postgres is down.
    return create_async_engine(
        get_settings().database_url, pool_pre_ping=True, connect_args={"timeout": 5}
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency. Handlers commit explicitly; nothing is committed implicitly."""
    async with get_sessionmaker()() as session:
        yield session
