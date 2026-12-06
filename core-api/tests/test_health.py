"""/health with a stubbed database session: 200 when the query works, 503 when it raises."""

from fastapi.testclient import TestClient

from app.db import get_db
from app.main import create_app


class OkSession:
    async def execute(self, *_args, **_kwargs):
        return None


class BrokenSession:
    async def execute(self, *_args, **_kwargs):
        raise ConnectionError("database is down")


def client_with(session) -> TestClient:
    app = create_app()

    async def override():
        yield session

    app.dependency_overrides[get_db] = override
    return TestClient(app)


def test_health_ok():
    r = client_with(OkSession()).get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "up"


def test_health_503_when_database_is_down():
    r = client_with(BrokenSession()).get("/health")
    assert r.status_code == 503
