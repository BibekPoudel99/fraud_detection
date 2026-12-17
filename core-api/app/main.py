
"""core-api app factory.

Run from the core-api folder:
    uvicorn app.main:create_app --factory --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis

from app.config import get_settings
from app.db import get_engine
from app.errors import register_exception_handlers
from app.internal_auth_middleware import InternalPredictionAuthMiddleware
from app.routers import all_routers
from app.session import RedisSessionMiddleware
from app.templating import STATIC_DIR
from app.ws import router as websocket_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=5,
        socket_connect_timeout=5,
    )

    try:
        await redis.ping()
        app.state.redis = redis
        app.state.session_idle_timeout_seconds = (
            settings.session_idle_timeout_seconds
        )

        yield
    finally:
        await redis.aclose()

        if get_engine.cache_info().currsize:
            await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="core-api", lifespan=lifespan)

    # Add session middleware first. CORS is added afterwards so it is
    # the outermost middleware and can handle browser preflight requests.
    app.add_middleware(RedisSessionMiddleware)
    app.add_middleware(InternalPredictionAuthMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_credentials=True,
        allow_methods=[
            "GET",
            "HEAD",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ],
        allow_headers=["Content-Type"],
    )

    register_exception_handlers(app)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    for router in all_routers():
        app.include_router(router)
    app.include_router(websocket_router)

    return app
