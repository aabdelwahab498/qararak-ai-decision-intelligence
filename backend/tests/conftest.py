import asyncio
import sys
import os
import pytest
import pytest_asyncio  # type: ignore # pyright: ignore[reportMissingImports]
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure selector loop policy on Windows for psycopg async
if sys.platform == "win32":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except Exception:
        pass

# Add backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
import socket
from sqlalchemy.pool import StaticPool
from app.models.base import Base

def _is_pg_available() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 5435), timeout=0.2):
            return True
    except (OSError, ConnectionRefusedError):
        return False

PG_AVAILABLE = _is_pg_available()

if PG_AVAILABLE:
    if "TEST_POSTGRES_ASYNC_URI" not in os.environ:
        os.environ["TEST_POSTGRES_ASYNC_URI"] = settings.POSTGRES_ASYNC_URI
    if "TEST_POSTGRES_PORT" not in os.environ:
        os.environ["TEST_POSTGRES_PORT"] = "5435"
else:
    # Ensure tests requiring live PostgreSQL skip cleanly instead of timing out
    os.environ.pop("TEST_POSTGRES_ASYNC_URI", None)

from app.core.security import hash_password, generate_opaque_session_token, hash_session_token
from app.core.database import async_engine, AsyncSessionLocal, get_db
from app.main import app
from app.models.user import User, UserRole
from app.models.session import Session
from datetime import datetime, timezone, timedelta

# Fallback in-memory database engine when PostgreSQL test container is offline
if not PG_AVAILABLE:
    sqlite_test_engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        echo=False,
    )
    SqliteSessionLocal = async_sessionmaker(
        bind=sqlite_test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    AsyncSessionLocal = SqliteSessionLocal

    async def _override_get_db():
        async with SqliteSessionLocal() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test session."""
    if sys.platform == "win32":
        loop = asyncio.SelectorEventLoop()
    else:
        loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def seed_test_database():
    """Seeds baseline test operators in the isolated test database."""
    try:
        if not PG_AVAILABLE:
            async with sqlite_test_engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        async with asyncio.timeout(3.0):
            async with AsyncSessionLocal() as session:
                # Check if users already exist
                res = await session.execute(select(User).where(User.username == "analyst_alice"))
                if not res.scalars().first():
                    users = [
                        User(
                            id="usr-test-admin",
                            username="admin_user",
                            display_name="Test Administrator",
                            role=UserRole.ADMINISTRATOR.value,
                            hashed_password=hash_password("admin_pass_123"),
                            is_active=True,
                        ),
                        User(
                            id="usr-test-alice",
                            username="analyst_alice",
                            display_name="Alice Analyst",
                            role=UserRole.ANALYST.value,
                            hashed_password=hash_password("alice_pass_123"),
                            is_active=True,
                        ),
                        User(
                            id="usr-test-bob",
                            username="reviewer_bob",
                            display_name="Bob Reviewer",
                            role=UserRole.REVIEWER.value,
                            hashed_password=hash_password("bob_pass_123"),
                            is_active=True,
                        ),
                        User(
                            id="usr-test-charlie",
                            username="reviewer_charlie",
                            display_name="Charlie Reviewer",
                            role=UserRole.REVIEWER.value,
                            hashed_password=hash_password("charlie_pass_123"),
                            is_active=True,
                        ),
                    ]
                    session.add_all(users)
                    await session.commit()
    except Exception:
        # Allow non-database / in-memory unit tests to proceed without hanging when DB is unavailable
        pass


@pytest_asyncio.fixture
async def db_session():
    """Provides a transactional database session for tests."""
    async with AsyncSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def client():
    """Provides an unauthenticated AsyncClient talking to the FastAPI ASGI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def alice_client(db_session: AsyncSession):
    """Provides an AsyncClient pre-authenticated as analyst_alice with a valid session cookie."""
    raw_token = generate_opaque_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    session = Session(
        id=f"ses-test-alice-{raw_token[:8]}",
        token_hash=token_hash,
        user_id="usr-test-alice",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=12),
        is_revoked=False,
    )
    db_session.add(session)
    await db_session.commit()

    transport = ASGITransport(app=app)
    cookies = {settings.SESSION_COOKIE_NAME: raw_token}
    async with AsyncClient(transport=transport, base_url="http://testserver", cookies=cookies) as ac:
        yield ac


@pytest_asyncio.fixture
async def bob_client(db_session: AsyncSession):
    """Provides an AsyncClient pre-authenticated as reviewer_bob with a valid session cookie."""
    raw_token = generate_opaque_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    session = Session(
        id=f"ses-test-bob-{raw_token[:8]}",
        token_hash=token_hash,
        user_id="usr-test-bob",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=12),
        is_revoked=False,
    )
    db_session.add(session)
    await db_session.commit()

    transport = ASGITransport(app=app)
    cookies = {settings.SESSION_COOKIE_NAME: raw_token}
    async with AsyncClient(transport=transport, base_url="http://testserver", cookies=cookies) as ac:
        yield ac


@pytest_asyncio.fixture
async def charlie_client(db_session: AsyncSession):
    """Provides an AsyncClient pre-authenticated as reviewer_charlie with a valid session cookie."""
    raw_token = generate_opaque_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    session = Session(
        id=f"ses-test-charlie-{raw_token[:8]}",
        token_hash=token_hash,
        user_id="usr-test-charlie",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=12),
        is_revoked=False,
    )
    db_session.add(session)
    await db_session.commit()

    transport = ASGITransport(app=app)
    cookies = {settings.SESSION_COOKIE_NAME: raw_token}
    async with AsyncClient(transport=transport, base_url="http://testserver", cookies=cookies) as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_client(db_session: AsyncSession):
    """Provides an AsyncClient pre-authenticated as admin_user with a valid session cookie."""
    raw_token = generate_opaque_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    session = Session(
        id=f"ses-test-admin-{raw_token[:8]}",
        token_hash=token_hash,
        user_id="usr-test-admin",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=12),
        is_revoked=False,
    )
    db_session.add(session)
    await db_session.commit()

    transport = ASGITransport(app=app)
    cookies = {settings.SESSION_COOKIE_NAME: raw_token}
    async with AsyncClient(transport=transport, base_url="http://testserver", cookies=cookies) as ac:
        yield ac
