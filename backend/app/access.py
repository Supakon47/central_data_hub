"""Nothing but the sign-in page is open: every other path needs a signed-in account.

The check runs before routing and refuses by default, so a new endpoint, the stored
images under /media and the API documentation are covered without being listed here.
What a signed-in account may change is still decided per route (dependencies.py).
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .admin_security import admin_access_configured
from .config import SESSION_COOKIE
from .database import SessionLocal
from .dependencies import user_for_token

# The page shell holds no records; it loads them through the API after sign-in.
PUBLIC_PATHS = frozenset({
    "/",
    "/api/health",
    "/api/admin/session",
    "/api/admin/login",
    "/api/admin/logout",
})
PUBLIC_PREFIX = "/assets/"


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIX)


def _signed_in(token: str | None) -> bool:
    with SessionLocal() as session:
        return user_for_token(session, token) is not None


async def require_sign_in(request: Request, call_next):
    path = request.url.path
    if not is_public(path):
        if not admin_access_configured():
            return JSONResponse(
                {"detail": "ยังไม่ได้ตั้งค่าการเข้าสู่ระบบ"}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        token = request.cookies.get(SESSION_COOKIE)
        # No cookie means no database work for strangers.
        if not token or not await run_in_threadpool(_signed_in, token):
            return JSONResponse(
                {"detail": "ต้องเข้าสู่ระบบ"}, status_code=status.HTTP_401_UNAUTHORIZED,
                headers={"Cache-Control": "no-store"},
            )
    response = await call_next(request)
    if path == "/" or path.startswith((PUBLIC_PREFIX, "/api/")):
        # Always the current frontend files, and no records left in a shared computer's cache.
        response.headers["Cache-Control"] = "no-store, max-age=0"
    elif path.startswith("/media/"):
        # The browser may keep an image but must ask again, so signing out also closes images.
        response.headers["Cache-Control"] = "private, no-cache"
    return response
