import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_csrf_untrusted_origin_blocked(alice_client: AsyncClient):
    """
    Verifies that state-changing requests (POST/PUT/DELETE) carrying an authenticated
    session cookie but originating from an untrusted Origin are rejected with HTTP 403.
    """
    payload = {
        "title": "Malicious CSRF Attack Attempt",
        "objective": "Unauthorized manipulation",
        "category": "general",
        "alternatives": [{"name": "Alt 1"}],
        "criteria": [{"name": "Crit 1", "weight": 100.0}],
    }

    res = await alice_client.post(
        "/api/v1/analyses",
        json=payload,
        headers={"Origin": "http://evil-attacker-site.com"}
    )
    assert res.status_code == 403
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "CSRF_VIOLATION"
    assert "evil-attacker-site.com" in body["error"]["message"]


@pytest.mark.anyio
async def test_csrf_trusted_origin_permitted(alice_client: AsyncClient):
    """
    Verifies that state-changing requests originating from a whitelisted frontend origin succeed.
    """
    payload = {
        "title": "Legitimate Frontend Creation",
        "objective": "Normal operator flow",
        "category": "general",
        "alternatives": [{"name": "Alt A"}, {"name": "Alt B"}],
        "criteria": [{"name": "Cost", "weight": 50.0}, {"name": "Benefit", "weight": 50.0}],
        "evidence": [{"title": "Sensor Feed", "source": "Radar", "sourceType": "dataset"}]
    }

    res = await alice_client.post(
        "/api/v1/analyses",
        json=payload,
        headers={"Origin": "http://localhost:5173"}
    )
    assert res.status_code == 201
    data = res.json()
    assert data["title"] == "Legitimate Frontend Creation"


@pytest.mark.anyio
async def test_csrf_null_origin_blocked(alice_client: AsyncClient):
    """
    Verifies that state-changing requests with Origin 'null' are rejected with HTTP 403.
    """
    payload = {
        "title": "Null Origin Attack Attempt",
        "objective": "Verify null origin rejection",
        "category": "general",
        "alternatives": [{"name": "A"}],
        "criteria": [{"name": "C", "weight": 100.0}],
    }
    res = await alice_client.post(
        "/api/v1/analyses",
        json=payload,
        headers={"Origin": "null"}
    )
    assert res.status_code == 403
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "CSRF_VIOLATION"

