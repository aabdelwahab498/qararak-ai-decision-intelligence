import hashlib
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.session import Session


@pytest.mark.anyio
async def test_unauthenticated_me_rejected(client: AsyncClient):
    """Verifies that requests without session cookies return HTTP 401 with unified error envelope."""
    response = await client.get("/api/v1/me")
    assert response.status_code == 401
    body = response.json()
    assert "error" in body
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert "session" in body["error"]["message"].lower()


@pytest.mark.anyio
async def test_login_and_me_flow(client: AsyncClient, db_session: AsyncSession):
    """
    Verifies:
    1. Valid credentials set an HttpOnly session cookie.
    2. Session is persisted in PostgreSQL with token_hash (SHA-256), NOT raw token.
    3. Subsequent /api/v1/me returns verified user profile.
    """
    login_res = await client.post(
        "/auth/login",
        json={"username": "analyst_alice", "password": "alice_pass_123"}
    )
    assert login_res.status_code == 200
    user_data = login_res.json()
    assert user_data["username"] == "analyst_alice"
    assert user_data["role"] == "analyst"

    # Verify cookie presence
    assert settings.SESSION_COOKIE_NAME in login_res.cookies
    raw_token = login_res.cookies[settings.SESSION_COOKIE_NAME]

    # Verify that raw token is NOT in the database, only its SHA-256 hash
    expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    stmt = select(Session).where(Session.token_hash == expected_hash)
    result = await db_session.execute(stmt)
    db_session_rec = result.scalars().first()
    assert db_session_rec is not None
    assert db_session_rec.is_revoked is False
    assert db_session_rec.token_hash != raw_token  # Proves token is hashed

    # Call /api/v1/me using the authenticated client
    me_res = await client.get("/api/v1/me")
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["username"] == "analyst_alice"
    assert me_data["displayName"] == "Alice Analyst"
    assert me_data["role"] == "analyst"
    assert me_data["authenticated"] is True


@pytest.mark.anyio
async def test_invalid_login_rejected(client: AsyncClient):
    """Verifies that invalid password returns 401 Unauthorized."""
    res = await client.post(
        "/auth/login",
        json={"username": "analyst_alice", "password": "wrong_password_999"}
    )
    assert res.status_code == 401
    body = res.json()
    assert body["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.anyio
async def test_logout_revokes_session(client: AsyncClient, db_session: AsyncSession):
    """Verifies that logout revokes session in DB and subsequent requests fail."""
    # Login
    login_res = await client.post(
        "/auth/login",
        json={"username": "reviewer_bob", "password": "bob_pass_123"}
    )
    assert login_res.status_code == 200
    raw_token = login_res.cookies[settings.SESSION_COOKIE_NAME]
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    # Successful call
    assert (await client.get("/api/v1/me")).status_code == 200

    # Logout
    logout_res = await client.post("/auth/logout")
    assert logout_res.status_code == 200

    # Verify in DB that is_revoked is True
    stmt = select(Session).where(Session.token_hash == token_hash)
    res = await db_session.execute(stmt)
    session_rec = res.scalars().first()
    assert session_rec.is_revoked is True

    # Next call must fail with 401
    post_logout_res = await client.get("/api/v1/me")
    assert post_logout_res.status_code == 401


@pytest.mark.anyio
async def test_role_authorization_blocked(alice_client: AsyncClient):
    """Verifies that an Analyst cannot call a Reviewer-only endpoint (HTTP 403)."""
    res = await alice_client.post(
        "/api/v1/analyses/anl-test-dummy/review",
        json={"decision": "approved", "comment": "Analyst trying to approve"}
    )
    assert res.status_code == 403
    body = res.json()
    assert body["error"]["code"] == "FORBIDDEN_ROLE"
    assert "analyst" in body["error"]["message"].lower()


@pytest.mark.anyio
async def test_bearer_only_authentication_rejected(client: AsyncClient):
    """
    SEC-02 Regression: Verifies that 'Authorization: Bearer <raw_token>' without a valid
    HttpOnly session cookie is strictly rejected with HTTP 401 UNAUTHORIZED under the
    approved cookie-only authentication model.
    """
    # 1. Login to obtain a valid session token
    login_res = await client.post(
        "/auth/login",
        json={"username": "analyst_alice", "password": "alice_pass_123"}
    )
    assert login_res.status_code == 200
    raw_token = login_res.cookies[settings.SESSION_COOKIE_NAME]

    # 2. Clear client cookies and pass only Authorization: Bearer header
    headers = {"Authorization": f"Bearer {raw_token}"}
    client.cookies.clear()
    res = await client.get("/api/v1/me", headers=headers)
    assert res.status_code == 401
    body = res.json()
    assert body["error"]["code"] == "UNAUTHORIZED"

    # 3. Also verify protected analysis endpoints reject Bearer-only requests with 401
    analyses_res = await client.get("/api/v1/analyses", headers=headers)
    assert analyses_res.status_code == 401
    assert analyses_res.json()["error"]["code"] == "UNAUTHORIZED"
