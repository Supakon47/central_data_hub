"""FastAPI dependencies shared by the routers: database session and signed-in user."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .admin_security import SHARED_PASSWORD_USER_ID, admin_access_configured, session_user_id
from .config import SESSION_COOKIE
from .database import get_session
from .models import User
from .services.users import ROLE_RANK, shared_password_allowed

SessionDep = Annotated[Session, Depends(get_session)]
"""A database session that is closed after the request."""

SHARED_PASSWORD_USERNAME = "local-admin"


@dataclass(frozen=True)
class CurrentUser:
    id: int | None
    username: str
    display_name: str
    role: str

    def can(self, minimum_role: str) -> bool:
        return ROLE_RANK.get(self.role, -1) >= ROLE_RANK[minimum_role]


def user_for_token(session: Session, token: str | None) -> CurrentUser | None:
    """The account a session cookie belongs to, or None. Accounts are re-read on every request."""
    user_id = session_user_id(token)
    if user_id is None:
        return None
    if user_id == SHARED_PASSWORD_USER_ID:
        # The shared .env password only works until the first administrator account exists.
        if not shared_password_allowed(session):
            return None
        return CurrentUser(None, SHARED_PASSWORD_USERNAME, "ผู้ดูแล (รหัสผ่านร่วม)", "admin")
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return CurrentUser(user.id, user.username, user.display_name, user.role)


def current_user(request: Request, session: SessionDep) -> CurrentUser | None:
    return user_for_token(session, request.cookies.get(SESSION_COOKIE))


CurrentUserDep = Annotated[CurrentUser | None, Depends(current_user)]


def require_role(minimum_role: str):
    def dependency(user: CurrentUserDep) -> CurrentUser:
        if not admin_access_configured():
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="ยังไม่ได้ตั้งค่าการเข้าสู่ระบบ")
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="ต้องเข้าสู่ระบบ")
        if not user.can(minimum_role):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="บัญชีนี้ไม่มีสิทธิ์ทำรายการนี้")
        return user

    return dependency


AdminDep = Annotated[CurrentUser, Depends(require_role("admin"))]
"""Only administrators: data sources, record edits, image uploads, user accounts."""

ReviewerDep = Annotated[CurrentUser, Depends(require_role("reviewer"))]
"""Reviewers and administrators: location-match decisions and data-quality issues."""

SignedInDep = Annotated[CurrentUser, Depends(require_role("viewer"))]
"""Any signed-in account."""
