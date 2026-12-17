"""Authenticated prediction WebSocket and bounded in-process fan-out."""

import asyncio
import json
import logging
from dataclasses import dataclass

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.constants import RoleName, SESSION_COOKIE_NAME
from app.db import get_sessionmaker
from app.models.user import User
from app.session import SESSION_ID_PATTERN, SESSION_KEY_PREFIX


logger = logging.getLogger(__name__)
router = APIRouter(tags=["live predictions"])
MAX_QUEUED_MESSAGES = 100
SEND_TIMEOUT_SECONDS = 1.0


@dataclass
class _Client:
    queue: asyncio.Queue
    sender: asyncio.Task | None


class PredictionSocketManager:
    def __init__(self) -> None:
        self._clients: dict[WebSocket, _Client] = {}

    async def connect(self, websocket: WebSocket) -> None:
        queue = asyncio.Queue(maxsize=MAX_QUEUED_MESSAGES)
        sender = asyncio.create_task(self._send_loop(websocket, queue))
        self._clients[websocket] = _Client(queue=queue, sender=sender)

    def publish(self, message: dict) -> None:
        for websocket, client in list(self._clients.items()):
            try:
                client.queue.put_nowait(message)
            except asyncio.QueueFull:
                logger.warning("Dropping slow prediction WebSocket client")
                self._clients.pop(websocket, None)
                if client.sender is not None:
                    client.sender.cancel()
                asyncio.create_task(self._close_slow_client(websocket))

    async def disconnect(self, websocket: WebSocket) -> None:
        client = self._clients.pop(websocket, None)
        if (
            client is not None
            and client.sender is not None
            and client.sender is not asyncio.current_task()
        ):
            client.sender.cancel()
            try:
                await client.sender
            except asyncio.CancelledError:
                pass

    async def _close_slow_client(self, websocket: WebSocket) -> None:
        try:
            await websocket.close(code=1013)
        except (RuntimeError, WebSocketDisconnect):
            pass

    async def _send_loop(
        self,
        websocket: WebSocket,
        queue: asyncio.Queue,
    ) -> None:
        close_code = None
        try:
            while True:
                message = await queue.get()
                await asyncio.wait_for(
                    websocket.send_json(message),
                    timeout=SEND_TIMEOUT_SECONDS,
                )
        except asyncio.CancelledError:
            return
        except WebSocketDisconnect:
            pass
        except asyncio.TimeoutError:
            logger.warning("Prediction WebSocket send timed out")
            close_code = 1013
        except Exception:
            logger.exception("Prediction WebSocket send failed")
            close_code = 1011
        finally:
            current = self._clients.get(websocket)
            if (
                current is not None
                and current.sender is asyncio.current_task()
            ):
                self._clients.pop(websocket, None)
            if close_code is not None:
                try:
                    await websocket.close(code=close_code)
                except (RuntimeError, WebSocketDisconnect):
                    pass


prediction_sockets = PredictionSocketManager()


async def _authorized_websocket_session(websocket: WebSocket) -> bool:
    session_id = websocket.cookies.get(SESSION_COOKIE_NAME)
    if session_id is None or not SESSION_ID_PATTERN.fullmatch(session_id):
        return False

    redis = getattr(websocket.app.state, "redis", None)
    if redis is None:
        return False
    try:
        value = await redis.get(f"{SESSION_KEY_PREFIX}{session_id}")
    except RedisError:
        logger.exception("Redis lookup failed for prediction WebSocket")
        return False
    if value is None:
        return False

    try:
        session_data = json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    if (
        not isinstance(session_data, dict)
        or set(session_data) != {"user_id", "email", "role"}
        or isinstance(session_data["user_id"], bool)
        or not isinstance(session_data["user_id"], int)
        or not isinstance(session_data["email"], str)
        or not isinstance(session_data["role"], str)
    ):
        return False

    try:
        async with get_sessionmaker()() as db:
            user = await db.scalar(
                select(User)
                .options(joinedload(User.role))
                .where(
                    User.id == session_data["user_id"],
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
    except SQLAlchemyError:
        logger.exception("Database lookup failed for prediction WebSocket")
        return False

    return (
        user is not None
        and user.email == session_data["email"]
        and user.role.name == session_data["role"]
        and user.role.name
        in {RoleName.ADMIN.value, RoleName.FRAUD_ANALYST.value}
    )


@router.websocket("/ws/predictions")
async def prediction_feed(websocket: WebSocket) -> None:
    await websocket.accept()
    if not await _authorized_websocket_session(websocket):
        await websocket.close(code=1008)
        return

    await prediction_sockets.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await prediction_sockets.disconnect(websocket)
