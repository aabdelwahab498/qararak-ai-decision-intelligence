import logging
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import hash_password
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Registration"])

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegistrationRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    displayName: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=12, max_length=128)


@router.post(
    "/api/v1/auth/register",
    status_code=status.HTTP_202_ACCEPTED,
)
async def register(
    body: RegistrationRequest,
    db: AsyncSession = Depends(get_db),
):
    username = body.username.strip().lower()
    display_name = body.displayName.strip()

    if not EMAIL_PATTERN.fullmatch(username):
        raise HTTPException(422, "A valid email address is required.")

    if not display_name:
        raise HTTPException(422, "Display name cannot be empty.")

    # Generic response prevents revealing whether an email exists.
    result = await db.execute(
        select(User.id).where(User.username == username)
    )

    if result.scalar_one_or_none() is not None:
        return {
            "status": "pending",
            "message": "If eligible, the registration request has been received.",
        }

    user = User(
        id="usr-" + uuid.uuid4().hex[:16],
        username=username,
        display_name=display_name,
        role=UserRole.ANALYST.value,
        hashed_password=hash_password(body.password),
        is_active=False,
        registration_status="pending",
    )

    db.add(user)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {
            "status": "pending",
            "message": "If eligible, the registration request has been received.",
        }

    logger.info("REGISTRATION_REQUEST_CREATED target=%s", user.id)

    return {
        "status": "pending",
        "message": "If eligible, the registration request has been received.",
    }
