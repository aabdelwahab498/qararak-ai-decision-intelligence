from urllib.parse import urlparse
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.exceptions import AppException, CsrfViolationError


class CsrfProtectionMiddleware(BaseHTTPMiddleware):
    """
    Defense-in-depth CSRF protection middleware.
    For state-changing HTTP requests carrying session cookies, validates that
    the Origin (or Referer) header matches the allowed frontend origins whitelist.
    """
    async def dispatch(self, request: Request, call_next):
        # Only inspect state-changing mutating methods
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            # Check if a session cookie is attached to this request
            if settings.SESSION_COOKIE_NAME in request.cookies:
                origin = request.headers.get("origin")
                referer = request.headers.get("referer")

                target_host = origin
                if not target_host and referer:
                    parsed = urlparse(referer)
                    target_host = f"{parsed.scheme}://{parsed.netloc}"

                # Reject untrusted origins or null origin
                if target_host in ("null", "") or (target_host and target_host not in settings.ALLOWED_ORIGINS):
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_VIOLATION",
                                "message": f"CSRF protection: Untrusted Origin '{target_host}' rejected for state-changing request.",
                                "details": {"origin": target_host}
                            }
                        }
                    )

                # In production, require an explicit trusted Origin/Referer on cookie-authenticated mutations
                if not target_host and settings.ENVIRONMENT == "production":
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_VIOLATION",
                                "message": "CSRF protection: State-changing request with session cookie must provide a valid Origin or Referer header in production.",
                                "details": {"origin": None}
                            }
                        }
                    )

        return await call_next(request)


def register_exception_handlers(app: FastAPI) -> None:
    """
    Registers global exception handlers to ensure that ALL HTTP errors and validation
    exceptions return the exact documented unified error envelope:
    {
      "error": {
        "code": "...",
        "message": "...",
        "details": { ... }
      }
    }
    Prevents FastAPI's default {"detail": ...} envelope from ever leaking to the client.
    """

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details if exc.details else None
                }
            }
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        # Format Pydantic errors into readable structure
        formatted_errors = []
        for err in exc.errors():
            loc = " -> ".join(str(l) for l in err.get("loc", []))
            formatted_errors.append({"field": loc, "issue": err.get("msg")})

        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "The backend rejected the submitted data due to validation constraints.",
                    "details": {"validationErrors": formatted_errors}
                }
            }
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        code_map = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
            500: "INTERNAL_SERVER_ERROR",
        }
        code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
        msg = exc.detail if isinstance(exc.detail, str) else "An HTTP error occurred."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": code,
                    "message": msg,
                    "details": exc.detail if not isinstance(exc.detail, str) else None
                }
            }
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected server error occurred.",
                    "details": {"errorType": type(exc).__name__} if settings.DEBUG else None
                }
            }
        )
