from app.api.v1.research_library import router as research_library_router
from app.api.v1.registration import router as registration_router
from app.api.v1.admin_users import router as admin_users_router
from fastapi import APIRouter
from app.api.v1.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.analyses import router as analyses_router
from app.api.v1.agents import router as agents_router
from app.api.v1.orchestrator import router as orchestrator_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(analyses_router)
api_router.include_router(agents_router)
api_router.include_router(orchestrator_router)

api_router.include_router(admin_users_router)

api_router.include_router(registration_router)
api_router.include_router(research_library_router)
