"""Authenticated, single-process WebSocket push for new fraud predictions."""

import asyncio
import json

from fastapi import APIRouter, WebSocket
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.constants import RoleName, SESSION_COOKIE_NAME
from app.db import get_sessionmaker
from app.models import User
from app.session import SESSION_ID_PATTERN, SESSION_KEY_PREFIX


router = APIRouter(tags=["websocket"])

CLIENT_SEND_TIMEOUT_SECONDS = 1.0
ALLOWED_ROLES = {
    RoleName.ADMIN.value,
    RoleName.FRAUD_ANALYST.value,
}


class PredictionConnectionManager:
    """Manage connected clients within one core-api process."""

    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()
        self._delivery_tasks: set[asyncio.Task] = set()

    async def connect(self, websocket: WebSocket) -> None:
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)

    async def _send_one(
        self,
        websocket: WebSocket,
        message: dict,
    ) -> bool:
        try:
            await asyncio.wait_for(
                websocket.send_json(message),
                timeout=CLIENT_SEND_TIMEOUT_SECONDS,
            )
            return True
        except Exception:
            return False

    async def _broadcast(self, message: dict) -> None:
        connections = tuple(self.active_connections)

        if not connections:
            return

        results = await asyncio.gather(
            *(
                self._send_one(connection, message)
                for connection in connections
            ),
            return_exceptions=True,
        )

        for connection, result in zip(connections, results):
            if result is not True:
                self.disconnect(connection)

    def broadcast(self, message: dict) -> None:
        """Schedule delivery without waiting for connected clients."""
        if not self.active_connections:
            return

        task = asyncio.create_task(self._broadcast(message))
        self._delivery_tasks.add(task)
        task.add_done_callback(self._delivery_tasks.discard)


manager = PredictionConnectionManager()


async def _valid_session_user(websocket: WebSocket) -> User | None:
    """Resolve a live, active Admin/Analyst from the opaque Redis cookie."""

    session_id = websocket.cookies.get(SESSION_COOKIE_NAME)

    if (
        session_id is None
        or not SESSION_ID_PATTERN.fullmatch(session_id)
    ):
        return None

    redis = getattr(websocket.app.state, "redis", None)

    if redis is None:
        return None

    session_key = f"{SESSION_KEY_PREFIX}{session_id}"

    try:
        stored_session = await redis.get(session_key)

        if stored_session is None:
            return None

        session_data = json.loads(stored_session)

        if (
            not isinstance(session_data, dict)
            or set(session_data) != {"user_id", "email", "role"}
            or isinstance(session_data["user_id"], bool)
            or not isinstance(session_data["user_id"], int)
            or not isinstance(session_data["email"], str)
            or not isinstance(session_data["role"], str)
            or session_data["role"] not in ALLOWED_ROLES
        ):
            return None

        async with get_sessionmaker()() as db:
            user = await db.scalar(
                select(User).where(
                    User.id == session_data["user_id"],
                    User.email == session_data["email"],
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )

        if (
            user is None
            or user.role.name != session_data["role"]
            or user.role.name not in ALLOWED_ROLES
        ):
            return None

        timeout = getattr(
            websocket.app.state,
            "session_idle_timeout_seconds",
            None,
        )

        if timeout is not None:
            await redis.expire(session_key, timeout)

        return user

    except (
        RedisError,
        SQLAlchemyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ):
        return None


@router.websocket("/ws/predictions")
async def prediction_socket(websocket: WebSocket) -> None:
    """Stream new committed predictions to authenticated staff clients."""

    await websocket.accept()

    user = await _valid_session_user(websocket)

    if user is None:
        await websocket.close(
            code=1008,
            reason="Valid Admin or Fraud Analyst session required",
        )
        return

    await manager.connect(websocket)

    try:
        # Keep the connection alive until the browser disconnects.
        while True:
            await websocket.receive_text()
    except Exception:
        manager.disconnect(websocket)
