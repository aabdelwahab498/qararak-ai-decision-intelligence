import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.middleware import CsrfProtectionMiddleware, register_exception_handlers
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, async_engine
from app.core.security import hash_password
from app.models.user import User, UserRole


async def seed_initial_users(session: AsyncSession):
    """Seeds baseline operator accounts if the users table is empty."""
    result = await session.execute(select(User).limit(1))
    if result.scalars().first() is None:
        initial_users = [
            User(
                id="usr-admin-01",
                username="admin",
                display_name="System Administrator",
                role=UserRole.ADMINISTRATOR.value,
                hashed_password=hash_password("admin_secret_pass_123"),
                is_active=True,
            ),
            User(
                id="usr-analyst-alice",
                username="analyst_alice",
                display_name="Alice (Lead Analyst)",
                role=UserRole.ANALYST.value,
                hashed_password=hash_password("alice_secret_pass_123"),
                is_active=True,
            ),
            User(
                id="usr-reviewer-bob",
                username="reviewer_bob",
                display_name="Bob (Oversight Reviewer)",
                role=UserRole.REVIEWER.value,
                hashed_password=hash_password("bob_secret_pass_123"),
                is_active=True,
            ),
            User(
                id="usr-reviewer-charlie",
                username="reviewer_charlie",
                display_name="Charlie (Secondary Reviewer)",
                role=UserRole.REVIEWER.value,
                hashed_password=hash_password("charlie_secret_pass_123"),
                is_active=True,
            ),
        ]
        session.add_all(initial_users)
        await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle management."""
    # 1. Startup: Verify DB connectivity and seed initial users if necessary
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1;"))
            if settings.ENVIRONMENT != "production":
                await seed_initial_users(session)
            else:
                print("[INFO] Production environment: skipping automated default user seeding.")
    except Exception as e:
        print(f"[WARNING] Database initialization check: {e}")

    # 2. Startup: Start background orchestrator worker only when enabled
    worker = None
    if os.getenv("ENABLE_ORCHESTRATOR_WORKER", "false").lower() == "true":
        try:
            from app.api.deps import get_workflow_worker
            worker = get_workflow_worker()
            worker.start_polling_loop(poll_interval=1.0)
        except Exception as e:
            print(f"[WARNING] Orchestrator worker startup: {e}")
    else:
        print("[INFO] Orchestrator worker disabled by deployment configuration.")

    yield

    # 3. Shutdown: Gracefully stop worker and cancel in-flight tasks cleanly
    if worker:
        try:
            await worker.shutdown(timeout=5.0)
        except Exception as e:
            print(f"[WARNING] Orchestrator worker shutdown: {e}")

    # 4. Shutdown: Dispose engine connection pool
    await async_engine.dispose()


def create_app() -> FastAPI:
    """Application factory for FastAPI backend."""
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        docs_url="/docs" if settings.DEBUG or settings.ENVIRONMENT != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # 1. Register CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 2. Register CSRF Origin Protection Middleware
    app.add_middleware(CsrfProtectionMiddleware)

    # 3. Register Unified Error Envelope Exception Handlers
    register_exception_handlers(app)

    # 4. Mount API Routes
    app.include_router(api_router)

    return app


app = create_app()
