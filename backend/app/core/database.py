from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from app.core.config import settings

# Create asynchronous SQLAlchemy engine connected to isolated PostgreSQL container
async_engine: AsyncEngine = create_async_engine(
    settings.POSTGRES_ASYNC_URI,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    pool_size=3,
    max_overflow=2,
)

# Async session factory
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields an isolated async database session per request.
    Ensures safe rollback on unhandled exceptions and automatic session closure.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
