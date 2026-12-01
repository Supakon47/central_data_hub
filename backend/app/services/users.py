"""Staff accounts and their roles."""

import re

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..admin_security import hash_password
from ..models import User

ROLES = ("viewer", "reviewer", "admin")
ROLE_RANK = {role: rank for rank, role in enumerate(ROLES)}
ROLE_LABELS = {"admin": "ผู้ดูแลระบบ", "reviewer": "ผู้ตรวจข้อมูล", "viewer": "ผู้ดูอย่างเดียว"}
USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


def active_admin_count(session: Session) -> int:
    return session.scalar(
        select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))
    ) or 0


def shared_password_allowed(session: Session) -> bool:
    """The shared .env password is for setting up the first administrator account only."""
    return active_admin_count(session) == 0


def user_summary(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "role_label": ROLE_LABELS.get(user.role, user.role),
        "is_active": user.is_active,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
    }


def normalise_username(value: str) -> str:
    username = value.strip().lower()
    if not USERNAME_PATTERN.match(username):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="ชื่อผู้ใช้ต้องยาว 3–64 ตัว ใช้ได้เฉพาะ a-z, 0-9, จุด, ขีดกลาง และขีดล่าง",
        )
    return username


def password_hash_or_422(password: str) -> str:
    try:
        return hash_password(password)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error


def keep_an_administrator(session: Session, user: User, new_role: str | None, new_active: bool | None) -> None:
    """Refuse a change that would leave no active administrator account."""
    was_admin = user.role == "admin" and user.is_active
    stays_admin = (new_role or user.role) == "admin" and (user.is_active if new_active is None else new_active)
    if was_admin and not stays_admin and active_admin_count(session) <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ต้องมีผู้ดูแลระบบที่ใช้งานได้อย่างน้อย 1 บัญชี",
        )
