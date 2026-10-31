import sys
import os
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Ensure compatible Windows event loop for Psycopg async if running on Windows
if sys.platform == "win32":
    import asyncio
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except Exception:
        pass


class Settings(BaseSettings):
    """
    Central application configuration loaded via Pydantic Settings.
    Reads environment variables and .env file with safe isolated defaults.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    PROJECT_NAME: str = "AI Decision Intelligence Backend"
    VERSION: str = "0.1.0-phase1"
    ENVIRONMENT: str = Field(default="development", description="'development', 'testing', or 'production'")
    DEBUG: bool = False

    # Server settings
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"

    # PostgreSQL Database URL for SQLAlchemy AsyncEngine
    # Points strictly to the authorized isolated container on port 5435
    POSTGRES_ASYNC_URI: str = Field(
        default="postgresql+psycopg_async://127.0.0.1:5435/orchestrator_disposable_test_db",
        description="Async PostgreSQL connection URI using psycopg3"
    )
    POSTGRES_SYNC_URI: str = Field(
        default="postgresql+psycopg://127.0.0.1:5435/orchestrator_disposable_test_db",
        description="Sync PostgreSQL connection URI for Alembic migrations"
    )
    POSTGRES_RAW_URI: str = Field(
        default="postgresql://127.0.0.1:5435/orchestrator_disposable_test_db",
        description="Standard PostgreSQL connection URI for psycopg and LangGraph PostgresSaver"
    )

    # Session and Cookie Configuration
    SESSION_COOKIE_NAME: str = "session_id"
    SESSION_LIFETIME_SECONDS: int = 43200  # 12 hours absolute
    SESSION_IDLE_TIMEOUT_SECONDS: int = 1800  # 30 minutes idle timeout
    COOKIE_SECURE: bool = False  # Set to True in production (HTTPS)
    COOKIE_HTTPONLY: bool = True
    COOKIE_SAMESITE: str = "lax"
    COOKIE_PATH: str = "/"

    # CORS and CSRF Protection: Whitelist of allowed frontend origins
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
    ]

    # Secret key for CSRF token / HMAC operations (fallback for local dev)
    SECRET_KEY: str = Field(
        default="isolated-poc-dev-secret-key-32-chars-long-min!!",
        description="Secret key for server operations"
    )


settings = Settings()

