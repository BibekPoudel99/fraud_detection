
from types import SimpleNamespace

import httpx
import pytest

from app.main import create_app


ALLOWED_ORIGIN = "http://localhost:5500"
REJECTED_ORIGIN = "https://attacker.example"


@pytest.fixture
def cors_app(monkeypatch):
    import app.main

    monkeypatch.setattr(
        app.main,
        "get_settings",
        lambda: SimpleNamespace(
            cors_allowed_origins=(ALLOWED_ORIGIN,)
        ),
    )

    return create_app()


@pytest.mark.anyio
async def test_preflight_allows_configured_origin_and_credentials(cors_app):
    transport = httpx.ASGITransport(app=cors_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.options(
            "/api/auth/logout",
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].lower()


@pytest.mark.anyio
async def test_preflight_rejects_unconfigured_origin(cors_app):
    transport = httpx.ASGITransport(app=cors_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.options(
            "/api/auth/logout",
            headers={
                "Origin": REJECTED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.anyio
async def test_preflight_rejects_unconfigured_method(cors_app):
    transport = httpx.ASGITransport(app=cors_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.options(
            "/api/auth/logout",
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "TRACE",
            },
        )

    assert response.status_code == 400
