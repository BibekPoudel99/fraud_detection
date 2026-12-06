"""core-api app factory.

Run from the core-api folder (PowerShell, .venv active):
    uvicorn app.main:create_app --factory --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import get_engine
from app.errors import register_exception_handlers
from app.routers import all_routers
from app.templating import STATIC_DIR


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    if get_engine.cache_info().currsize:  # only dispose an engine that was actually created
        await get_engine().dispose()


def create_app() -> FastAPI:
    get_settings()  # fail at startup, naming the variable, if a required setting is missing
    app = FastAPI(title="core-api", lifespan=lifespan)
    register_exception_handlers(app)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    for router in all_routers():
        app.include_router(router)
    return app
