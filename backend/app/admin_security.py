"""Small, dependency-free password and signed-session helpers.

Passwords are stored as PBKDF2 hashes. A session is a signed token holding the
user's id; the user (and their current role) is looked up on every request, so
deactivating an account or changing its role takes effect immediately.
A token with user id 0 comes from the older shared administrator password.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time

from .config import ADMIN_PASSWORD_HASH, ADMIN_SESSION_SECRET, ADMIN_SESSION_TTL_SECONDS

HASH_ALGORITHM = "pbkdf2_sha256"
HASH_ITERATIONS = 310_000
MIN_PASSWORD_LENGTH = 12
SHARED_PASSWORD_USER_ID = 0


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"รหัสผ่านต้องมีความยาวอย่างน้อย {MIN_PASSWORD_LENGTH} ตัวอักษร")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, HASH_ITERATIONS)
    return f"{HASH_ALGORITHM}${HASH_ITERATIONS}${_b64encode(salt)}${_b64encode(digest)}"


def password_matches(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iteration_text, salt_text, digest_text = stored_hash.split("$", 3)
        if algorithm != HASH_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _b64decode(salt_text), int(iteration_text)
        )
        return hmac.compare_digest(digest, _b64decode(digest_text))
    except (TypeError, ValueError):
        return False


def verify_password(password: str) -> bool:
    """Check the shared administrator password from .env."""
    return bool(ADMIN_PASSWORD_HASH) and password_matches(password, ADMIN_PASSWORD_HASH)


def admin_access_configured() -> bool:
    """Sign-in works once a session secret is set (accounts or the shared password)."""
    return len(ADMIN_SESSION_SECRET) >= 32


def _sign(encoded: str) -> bytes:
    return hmac.new(ADMIN_SESSION_SECRET.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()


def create_session_token(user_id: int = SHARED_PASSWORD_USER_ID) -> str:
    if not admin_access_configured():
        raise RuntimeError("ยังไม่ได้ตั้งค่า ADMIN_SESSION_SECRET")
    payload = {"purpose": "admin", "uid": user_id, "exp": int(time.time()) + max(900, ADMIN_SESSION_TTL_SECONDS)}
    encoded = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{encoded}.{_b64encode(_sign(encoded))}"


def session_user_id(token: str | None) -> int | None:
    """The user id in a valid, unexpired token; 0 for the shared password; None if invalid."""
    if not token or not admin_access_configured():
        return None
    try:
        encoded, signature_text = token.split(".", 1)
        if not hmac.compare_digest(_sign(encoded), _b64decode(signature_text)):
            return None
        payload = json.loads(_b64decode(encoded))
        if payload.get("purpose") != "admin" or int(payload.get("exp", 0)) < int(time.time()):
            return None
        return int(payload.get("uid", SHARED_PASSWORD_USER_ID))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def valid_session_token(token: str | None) -> bool:
    return session_user_id(token) is not None
