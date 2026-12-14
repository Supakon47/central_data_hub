"""Sign-in, staff accounts and the audit log."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from ..admin_security import (
    MIN_PASSWORD_LENGTH,
    SHARED_PASSWORD_USER_ID,
    admin_access_configured,
    create_session_token,
    password_matches,
    verify_password,
)
from ..config import ADMIN_PASSWORD_HASH, ADMIN_SESSION_TTL_SECONDS, APP_ENV
from ..dependencies import AdminDep, CurrentUserDep, SessionDep, SignedInDep
from ..models import AuditLog, User
from ..schemas import AdminLogin, PasswordChange, PasswordReset, UserCreate, UserUpdate
from ..services.audit import add_audit
from ..services.login_limit import login_limiter
from ..services.users import (
    ROLE_LABELS,
    keep_an_administrator,
    normalise_username,
    password_hash_or_422,
    shared_password_allowed,
    user_summary,
)

router = APIRouter(tags=["admin"])

SESSION_COOKIE = "admin_session"
# Sessions shorter than this would sign staff out in the middle of a review.
MIN_SESSION_SECONDS = 900
LOGIN_FAILED = "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"


def set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(user_id),
        max_age=max(MIN_SESSION_SECONDS, ADMIN_SESSION_TTL_SECONDS),
        httponly=True,
        samesite="strict",
        secure=APP_ENV not in {"development", "test"},
    )


def get_user_or_404(session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="ไม่พบบัญชีผู้ใช้")
    return user


@router.get("/api/admin/session")
def admin_session_status(session: SessionDep, user: CurrentUserDep) -> dict:
    return {
        "configured": admin_access_configured(),
        "authenticated": user is not None,
        "user": None if user is None else {
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "role_label": ROLE_LABELS.get(user.role, user.role),
        },
        "shared_password_login": bool(ADMIN_PASSWORD_HASH) and shared_password_allowed(session),
        "min_password_length": MIN_PASSWORD_LENGTH,
    }


@router.post("/api/admin/login")
def admin_login(credentials: AdminLogin, response: Response, session: SessionDep) -> dict:
    if not admin_access_configured():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="ยังไม่ได้ตั้งค่าการเข้าสู่ระบบ")
    username = (credentials.username or "").strip().lower()
    wait_seconds = login_limiter.begin(username)
    if wait_seconds:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"ใส่รหัสผ่านผิดหลายครั้ง กรุณารอประมาณ {-(-wait_seconds // 60)} นาที แล้วลองใหม่",
            headers={"Retry-After": str(wait_seconds)},
        )
    if not username:
        if not shared_password_allowed(session):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="กรุณากรอกชื่อผู้ใช้")
        if not verify_password(credentials.password):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="รหัสผ่านไม่ถูกต้อง")
        login_limiter.succeeded(username)
        set_session_cookie(response, SHARED_PASSWORD_USER_ID)
        return {"authenticated": True}

    user = session.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not password_matches(credentials.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=LOGIN_FAILED)
    login_limiter.succeeded(username)
    user.last_login_at = datetime.now(UTC)
    session.commit()
    set_session_cookie(response, user.id)
    return {"authenticated": True}


@router.post("/api/admin/logout")
def admin_logout(response: Response) -> dict:
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict")
    return {"authenticated": False}


@router.post("/api/admin/me/password")
def change_own_password(payload: PasswordChange, session: SessionDep, user: SignedInDep) -> dict:
    if user.id is None:
        raise HTTPException(status_code=400, detail="รหัสผ่านร่วมเปลี่ยนได้ที่ไฟล์ .env เท่านั้น")
    account = get_user_or_404(session, user.id)
    if not password_matches(payload.current_password, account.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="รหัสผ่านปัจจุบันไม่ถูกต้อง")
    account.password_hash = password_hash_or_422(payload.new_password)
    add_audit(session, "change_own_password", account.id, None, None, entity_type="user", actor=user.username)
    session.commit()
    return {"changed": True}


@router.get("/api/admin/users")
def list_users(session: SessionDep, _: AdminDep) -> dict:
    users = session.scalars(select(User).order_by(User.is_active.desc(), User.username)).all()
    return {"items": [user_summary(account) for account in users], "roles": ROLE_LABELS}


@router.post("/api/admin/users", status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, session: SessionDep, user: AdminDep) -> dict:
    username = normalise_username(payload.username)
    if session.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="มีชื่อผู้ใช้นี้อยู่แล้ว")
    account = User(
        username=username,
        display_name=payload.display_name.strip(),
        role=payload.role,
        password_hash=password_hash_or_422(payload.password),
        is_active=True,
    )
    session.add(account)
    session.flush()
    add_audit(session, "create_user", account.id, None,
              {"username": username, "display_name": account.display_name, "role": account.role},
              entity_type="user", actor=user.username)
    session.commit()
    return user_summary(account)


@router.patch("/api/admin/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, session: SessionDep, user: AdminDep) -> dict:
    account = get_user_or_404(session, user_id)
    if account.id == user.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="ปิดบัญชีของตัวเองไม่ได้")
    keep_an_administrator(session, account, payload.role, payload.is_active)
    before = {"display_name": account.display_name, "role": account.role, "is_active": account.is_active}
    if payload.display_name is not None:
        account.display_name = payload.display_name.strip()
    if payload.role is not None:
        account.role = payload.role
    if payload.is_active is not None:
        account.is_active = payload.is_active
    after = {"display_name": account.display_name, "role": account.role, "is_active": account.is_active}
    add_audit(session, "update_user", account.id, before, after, entity_type="user", actor=user.username)
    session.commit()
    return user_summary(account)


@router.post("/api/admin/users/{user_id}/password")
def reset_user_password(user_id: int, payload: PasswordReset, session: SessionDep, user: AdminDep) -> dict:
    """Set a new password for someone who forgot theirs; tell them to change it after signing in."""
    account = get_user_or_404(session, user_id)
    account.password_hash = password_hash_or_422(payload.password)
    add_audit(session, "reset_user_password", account.id, None, {"username": account.username},
              entity_type="user", actor=user.username)
    session.commit()
    return {"reset": True}


@router.get("/api/admin/audit")
def admin_audit(session: SessionDep, _: AdminDep) -> dict:
    """The 20 most recent administrator changes."""
    items = session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(20)).all()
    return {"items": [{
        "id": item.id,
        "action": item.action,
        "entity_type": item.entity_type,
        "entity_id": item.entity_id,
        "actor": item.actor,
        "created_at": item.created_at,
        "before_data": item.before_data,
        "after_data": item.after_data,
    } for item in items]}
