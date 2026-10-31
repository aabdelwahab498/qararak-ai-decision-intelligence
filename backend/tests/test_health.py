import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_health_endpoint(client: AsyncClient):
    """Verifies that the /health endpoint returns 200 OK and database connectivity."""
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "ai-decision-intelligence-backend"
    assert data["database"] == "connected"


@pytest.mark.anyio
async def test_api_v1_health_endpoint(client: AsyncClient):
    """Verifies that the /api/v1/health endpoint also returns 200 OK."""
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
