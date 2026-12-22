from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@asynccontextmanager
async def http_client(api):
    async with (
        LifespanManager(api),
        AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as http,
    ):
        yield http


@pytest.fixture
async def client():
    api = create_app(Settings(_env_file=None))

    @api.get("/test")
    def probe(number: int):
        raise RuntimeError("private content")

    async with http_client(api) as http:
        yield http


@pytest.mark.parametrize("path", ["/health", "/api/health"])
async def test_health_without_credentials(client, path):
    response = await client.get(path)
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "twiggy-genie",
        "version": "0.1.0",
    }
    assert UUID(response.headers["x-request-id"]).version == 4


async def test_unconfigured(client):
    response = await client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unconfigured"}


async def test_database_probe_and_cleanup(monkeypatch):
    engine = MagicMock()
    engine.dispose = AsyncMock()
    connection = AsyncMock()
    engine.connect.return_value.__aenter__.return_value = connection
    monkeypatch.setattr("app.main.create_engine", lambda url: engine)
    async with http_client(
        create_app(Settings(_env_file=None, database_url="postgresql://localhost/test"))
    ) as client:
        assert (await client.get("/api/ready")).json() == {
            "status": "ready",
            "database": "ok",
        }
        connection.execute.assert_awaited_once()
        connection.execute.side_effect = ConnectionError("private content")
        response = await client.get("/api/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready", "database": "unavailable"}
    engine.dispose.assert_awaited_once()


async def test_errors(client):
    result = await client.get("/test?number=bad", headers={"X-Request-ID": "test-1"})
    assert result.status_code == 422
    assert result.headers["x-request-id"] == "test-1"
    assert result.json() == {
        "request_id": "test-1",
        "error": {"code": "VALIDATION_ERROR", "message": "Invalid request"},
    }
    result = await client.get("/test?number=1")
    assert result.status_code == 500
    assert "private content" not in result.text
    assert result.json()["request_id"] == result.headers["x-request-id"]
    blocked = await client.post("/health")
    assert blocked.status_code == 405 and "GET" in blocked.headers["allow"]


async def test_cors(client):
    origin = "http://localhost:3000"
    result = await client.get("/health", headers={"Origin": origin})
    assert result.headers["access-control-allow-origin"] == origin
    assert (
        "access-control-allow-origin"
        not in (
            await client.get("/health", headers={"Origin": "https://other.example"})
        ).headers
    )
