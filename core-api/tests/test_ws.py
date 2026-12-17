"""Isolated tests for authenticated prediction WebSockets."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app.ws as ws
from app.constants import RoleName, SESSION_COOKIE_NAME
from app.main import create_app
from app.session import SESSION_KEY_PREFIX


SESSION_ID = "A" * 40


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.ttls = {}

    async def get(self, key):
        return self.data.get(key)

    async def expire(self, key, seconds):
        self.ttls[key] = seconds
        return True


class FakeDatabase:
    def __init__(self, state):
        self.state = state

    async def scalar(self, statement):
        return self.state["user"]


class FakeSessionContext:
    def __init__(self, state):
        self.db = FakeDatabase(state)

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeSessionFactory:
    def __init__(self, state):
        self.state = state

    def __call__(self):
        return FakeSessionContext(self.state)


@pytest.fixture
def websocket_environment(monkeypatch):
    app = create_app()
    redis = FakeRedis()
    state = {"user": None}

    @asynccontextmanager
    async def no_lifespan(application):
        yield

    # Prevent TestClient from connecting to real Redis/PostgreSQL.
    app.router.lifespan_context = no_lifespan
    app.state.redis = redis
    app.state.session_idle_timeout_seconds = 1800

    monkeypatch.setattr(
        ws,
        "get_sessionmaker",
        lambda: FakeSessionFactory(state),
    )

    ws.manager.active_connections.clear()

    yield app, redis, state

    ws.manager.active_connections.clear()


def seed_session(redis, role):
    redis.data[f"{SESSION_KEY_PREFIX}{SESSION_ID}"] = json.dumps({
        "user_id": 17,
        "email": "websocket.test@example.com",
        "role": role,
    })


def make_user(role):
    return SimpleNamespace(
        id=17,
        email="websocket.test@example.com",
        role=SimpleNamespace(name=role),
    )


def test_anonymous_websocket_is_closed_with_policy_violation(
    websocket_environment,
):
    app, redis, state = websocket_environment

    with TestClient(app) as client:
        with client.websocket_connect("/ws/predictions") as socket:
            with pytest.raises(WebSocketDisconnect) as exc:
                socket.receive_text()

    assert exc.value.code == 1008
    assert not ws.manager.active_connections


def test_customer_websocket_is_rejected(
    websocket_environment,
):
    app, redis, state = websocket_environment
    seed_session(redis, RoleName.CUSTOMER.value)

    with TestClient(app) as client:
        with client.websocket_connect(
            "/ws/predictions",
            headers={
                "cookie": f"{SESSION_COOKIE_NAME}={SESSION_ID}"
            },
        ) as socket:
            with pytest.raises(WebSocketDisconnect) as exc:
                socket.receive_text()

    assert exc.value.code == 1008
    assert not ws.manager.active_connections


@pytest.mark.parametrize(
    "role",
    [
        RoleName.ADMIN.value,
        RoleName.FRAUD_ANALYST.value,
    ],
)
def test_admin_and_analyst_websockets_can_connect_and_disconnect(
    role,
    websocket_environment,
):
    app, redis, state = websocket_environment
    seed_session(redis, role)
    state["user"] = make_user(role)

    with TestClient(app) as client:
        with client.websocket_connect(
            "/ws/predictions",
            headers={
                "cookie": f"{SESSION_COOKIE_NAME}={SESSION_ID}"
            },
        ):
            # The manager stores the server-side WebSocket object,
            # not the client-side WebSocketTestSession wrapper.
            assert len(ws.manager.active_connections) == 1
            assert redis.ttls[
                f"{SESSION_KEY_PREFIX}{SESSION_ID}"
            ] == 1800

        assert len(ws.manager.active_connections) == 0


@pytest.mark.anyio
async def test_slow_websocket_client_is_dropped_without_blocking_broadcast(
    monkeypatch,
):
    class SlowSocket:
        async def send_json(self, message):
            await asyncio.sleep(1)

    slow_socket = SlowSocket()
    ws.manager.active_connections.clear()
    ws.manager.active_connections.add(slow_socket)

    monkeypatch.setattr(ws, "CLIENT_SEND_TIMEOUT_SECONDS", 0.01)

    try:
        # broadcast() must schedule delivery and return immediately.
        result = ws.manager.broadcast({
            "type": "prediction",
            "id": 1,
        })
        assert result is None

        await asyncio.sleep(0.05)

        assert slow_socket not in ws.manager.active_connections
    finally:
        ws.manager.active_connections.clear()
        for task in tuple(ws.manager._delivery_tasks):
            task.cancel()
        if ws.manager._delivery_tasks:
            await asyncio.gather(
                *tuple(ws.manager._delivery_tasks),
                return_exceptions=True,
            )

@pytest.mark.anyio
async def test_concurrent_clients_receive_broadcast_and_failed_client_is_isolated():
    class ConcurrentSocket:
        def __init__(self, barrier, state):
            self.barrier = barrier
            self.state = state
            self.messages = []

        async def send_json(self, message):
            self.state["started"] += 1

            if self.state["started"] >= 2:
                self.barrier.set()

            await asyncio.wait_for(self.barrier.wait(), timeout=0.5)
            self.messages.append(message)

    class FailingSocket:
        async def send_json(self, message):
            raise RuntimeError("Simulated disconnected client")

    ws.manager.active_connections.clear()

    barrier = asyncio.Event()
    state = {"started": 0}
    first = ConcurrentSocket(barrier, state)
    second = ConcurrentSocket(barrier, state)
    failing = FailingSocket()

    ws.manager.active_connections.update({first, second, failing})

    event = {
        "type": "prediction",
        "id": 42,
        "transaction_id": "paysim:concurrent-test",
        "risk_tier": "HIGH_RISK",
        "fraud_probability": 0.97,
        "model_version": "test-model",
        "source": "replay",
        "decision_written_at": "2026-12-16T15:00:00+00:00",
    }

    try:
        await ws.manager._broadcast(event)

        assert state["started"] == 2
        assert first.messages == [event]
        assert second.messages == [event]

        # A failed client must not affect successful recipients.
        assert first in ws.manager.active_connections
        assert second in ws.manager.active_connections
        assert failing not in ws.manager.active_connections
    finally:
        ws.manager.active_connections.clear()
