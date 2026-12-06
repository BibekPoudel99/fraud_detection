from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    """200 when the database answers a trivial query, 503 otherwise (used by compose healthchecks)."""
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # any failure to reach the database means not healthy
        return JSONResponse({"status": "unavailable", "database": "down"}, status_code=503)
    return {"status": "ok", "database": "up"}
