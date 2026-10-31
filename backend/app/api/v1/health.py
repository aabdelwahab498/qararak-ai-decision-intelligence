from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/api/v1/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """
    Service health check.
    Verifies that FastAPI is running and verifies active connectivity to PostgreSQL.
    """
    db_status = "connected"
    try:
        await db.execute(text("SELECT 1;"))
    except Exception as e:
        db_status = f"unreachable: {str(e)}"

    return {
        "status": "ok",
        "service": "ai-decision-intelligence-backend",
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "database": db_status
    }
