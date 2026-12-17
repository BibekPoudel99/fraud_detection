"""Prediction WebSocket access and non-blocking fan-out tests."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.constants import SESSION_COOKIE_NAME
from app.ws import _Client, PredictionSocketManager, router


class FakeRedis:
    def __init__(self, value):
        self.value = value

    async def get(self, key):
        return self.value


class FakeSession:
    def __init__(self, role):
        self.role = role

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return False

    async def scalar(self, statement):
        return SimpleNamespace(
            id=5,
            email="user@example.com",
            role=SimpleNamespace(name=self.role),
        )


class FakeWebSocket:
    def __init__(self):
        self.messages = []
        self.closed = []

    async def send_json(self, message):
        self.messages.append(message)

    async def close(self, code):
        self.closed.append(code)


def _client_app():
    app = FastAPI()
    app.include_router(router)
    return app


@pytest.mark.parametrize(
    ("role", "expected_close"),
    [
        (None, 1008),
        ("customer", 1008),
        ("fraud_analyst", None),
        ("admin", None),
    ],
)
def test_websocket_access_matrix(
    monkeypatch,
    role,
    expected_close,
):
    app = _client_app()
    if role is not None:
        app.state.redis = FakeRedis(
            json.dumps(
                {
                    "user_id": 5,
                    "email": "user@example.com",
                    "role": role,
                }
            )
        )
        monkeypatch.setattr(
            "app.ws.get_sessionmaker",
            lambda: lambda: FakeSession(role),
        )

    with TestClient(app) as client:
        if role is not None:
            client.cookies.set(SESSION_COOKIE_NAME, "a" * 40)
        with client.websocket_connect("/ws/predictions") as websocket:
            if expected_close is not None:
                with pytest.raises(WebSocketDisconnect) as error:
                    websocket.receive_text()
                assert error.value.code == expected_close



def test_socket_manager_enqueues_without_waiting_for_delivery():
    manager = PredictionSocketManager()
    websocket = FakeWebSocket()
    queue = asyncio.Queue(maxsize=10)
    manager._clients[websocket] = _Client(
        queue=queue,
        sender=None,
    )
    message = {"type": "prediction", "id": 1}

    manager.publish(message)
    assert queue.get_nowait() == message
