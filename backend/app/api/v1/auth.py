import uuid
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    generate_opaque_session_token,
    hash_session_token,
    verify_password,
)
from app.models.session import Session
from app.models.user import User
from app.schemas.auth import LoginRequest, MeResponse, UserResponse

router = APIRouter(tags=["Authentication"])


@router.post("/api/v1/auth/login", response_model=UserResponse)
@router.post("/auth/login", response_model=UserResponse)
async def login(
    req: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db)
):
    """
    Authenticates operator with username and password.
    Issues a server-side session referenced by an opaque HttpOnly cookie.
    """
    stmt = select(User).where(User.username == req.username)
    result = await db.execute(stmt)
    user = result.scalars().first()

    if not user or not verify_password(req.password, user.hashed_password):
        raise UnauthorizedError("Invalid username or password.")

    if not user.is_active:
        raise UnauthorizedError("User account is inactive.")

    # 1. Generate opaque random session token
    raw_token = generate_opaque_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.SESSION_LIFETIME_SECONDS)

    # 2. Store session in PostgreSQL database
    session_id = f"ses-{uuid.uuid4().hex[:12]}"
    db_session = Session(
        id=session_id,
        token_hash=token_hash,
        user_id=user.id,
        created_at=now,
        last_activity_at=now,
        expires_at=expires_at,
        is_revoked=False,
    )
    db.add(db_session)
    await db.commit()

    # 3. Attach HttpOnly cookie to response
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=settings.COOKIE_HTTPONLY,
        samesite=settings.COOKIE_SAMESITE,
        secure=settings.COOKIE_SECURE,
        path=settings.COOKIE_PATH,
        max_age=settings.SESSION_LIFETIME_SECONDS,
    )

    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
    )


@router.post("/api/v1/auth/logout")
@router.post("/auth/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db)
):
    """
    Revokes the current server-side session in PostgreSQL and clears the cookie.
    """
    session_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if session_token:
        token_hash = hash_session_token(session_token)
        stmt = select(Session).where(Session.token_hash == token_hash)
        result = await db.execute(stmt)
        db_session = result.scalars().first()
        if db_session:
            db_session.is_revoked = True
            await db.commit()

    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path=settings.COOKIE_PATH)
    return {"message": "Successfully logged out."}


@router.get("/api/v1/auth/me", response_model=MeResponse)
@router.get("/api/v1/me", response_model=MeResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """
    Returns current authenticated operator identity.
    Derived strictly from verified server-side session context.
    """
    return MeResponse(
        id=current_user.id,
        username=current_user.username,
        display_name=current_user.display_name,
        role=current_user.role,
        authenticated=True,
    )
