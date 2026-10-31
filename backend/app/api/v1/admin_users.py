import logging
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_role
from app.core.database import get_db
from app.core.security import hash_password
from app.models.session import Session
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/admin/users",
    tags=["Administration - Users"],
)

Role = Literal["administrator", "analyst", "reviewer"]
RegistrationStatus = Literal["pending", "approved", "rejected"]


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    displayName: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=12, max_length=128)
    role: Role = "analyst"


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    isActive: bool | None = None
    registrationStatus: RegistrationStatus | None = None


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "displayName": user.display_name,
        "role": user.role,
        "isActive": user.is_active,
        "registrationStatus": user.registration_status,
        "createdAt": user.created_at.isoformat() if user.created_at else None,
    }


admin_only = require_role(UserRole.ADMINISTRATOR.value)


@router.get("")
async def list_users(
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(admin_only),
):
    result = await db.execute(
        select(User).order_by(User.created_at.desc())
    )
    users = result.scalars().all()
    return {
        "items": [serialize_user(user) for user in users],
        "total": len(users),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(admin_only),
):
    username = body.username.strip().lower()
    display_name = body.displayName.strip()

    if len(username) < 3 or not display_name:
        raise HTTPException(422, "Invalid username or display name.")

    existing = await db.scalar(
        select(User.id).where(User.username == username)
    )
    if existing:
        raise HTTPException(409, "Username already exists.")

    user = User(
        id="usr-" + uuid.uuid4().hex[:16],
        username=username,
        display_name=display_name,
        role=body.role,
        hashed_password=hash_password(body.password),
        is_active=True,
        registration_status="approved",
    )

    db.add(user)

    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Username already exists.")

    logger.info(
        "ADMIN_USER_CREATED actor=%s target=%s role=%s",
        actor.id, user.id, user.role,
    )
    return serialize_user(user)


@router.patch("/{user_id}")
async def update_user(
    user_id: str,
    body: UpdateUserRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(admin_only),
):
    if not body.model_fields_set:
        raise HTTPException(422, "No changes provided.")

    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(404, "User not found.")

    next_role = body.role if body.role is not None else user.role
    next_active = (
        body.isActive if body.isActive is not None else user.is_active
    )
    next_status = (
        body.registrationStatus
        if body.registrationStatus is not None
        else user.registration_status
    )

    if next_status != user.registration_status:
        if next_status not in ("approved", "rejected"):
            raise HTTPException(422, "Invalid registration transition.")
        if user.registration_status == "approved":
            raise HTTPException(
                409, "Approved accounts cannot be changed to registration requests."
            )

        # Approval activates; rejection disables the account.
        next_active = next_status == "approved"

    # Public applicants cannot obtain administrator privileges through approval.
    if user.registration_status in ("pending", "rejected") and (
        next_role == UserRole.ADMINISTRATOR.value
    ):
        raise HTTPException(
            403, "Applicant accounts cannot be approved as administrators."
        )

    if next_status != "approved" and next_active:
        raise HTTPException(
            409, "Pending or rejected accounts cannot be activated."
        )

    if user.id == actor.id and (
        next_role != UserRole.ADMINISTRATOR.value or not next_active
    ):
        raise HTTPException(
            403, "You cannot disable or demote your own admin account."
        )

    if user.role == UserRole.ADMINISTRATOR.value and (
        next_role != UserRole.ADMINISTRATOR.value or not next_active
    ):
        admins = await db.scalar(
            select(User.id).where(
                User.role == UserRole.ADMINISTRATOR.value,
                User.is_active.is_(True),
                User.id != user.id,
            ).limit(1)
        )
        if admins is None:
            raise HTTPException(
                409, "Cannot disable the last active administrator."
            )

    old_role, old_active = user.role, user.is_active
    old_status = user.registration_status

    changed = (
        old_role != next_role
        or old_active != next_active
        or old_status != next_status
    )

    user.role = next_role
    user.is_active = next_active
    user.registration_status = next_status

    if changed:
        await db.execute(
            update(Session)
            .where(Session.user_id == user.id)
            .values(is_revoked=True)
        )

    await db.commit()
    await db.refresh(user)

    if changed:
        logger.info(
            "ADMIN_USER_UPDATED actor=%s target=%s role=%s active=%s registration_status=%s",
            actor.id, user.id, user.role, user.is_active, user.registration_status,
        )

    return serialize_user(user)
