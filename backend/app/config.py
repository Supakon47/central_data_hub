import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/data_hub.db")
APP_ENV = os.getenv("APP_ENV", "development")
# Set on the trial copy (port 8001) so its pages say it is not the real system.
TRIAL_SITE = os.getenv("TRIAL_SITE") == "1"
APP_NAME = os.getenv("APP_NAME", "Central Data Hub")
PAGE_SIZE_DEFAULT = int(os.getenv("PAGE_SIZE_DEFAULT", "25"))
PAGE_SIZE_MAX = int(os.getenv("PAGE_SIZE_MAX", "100"))
FRONTEND_DIR = PROJECT_ROOT / "frontend"
IMAGE_STORAGE_DIR = Path(os.getenv("IMAGE_STORAGE_DIR", str(PROJECT_ROOT / "data" / "images")))
IMAGE_STORAGE_DIR.mkdir(parents=True, exist_ok=True)


def env_flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# Google Sheets is deliberately opt-in. Credentials are read only by the
# server-side sync service, never sent by or exposed to a browser request.
GOOGLE_SHEETS_ENABLED = env_flag("GOOGLE_SHEETS_ENABLED")
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
GOOGLE_SHEETS_WEB_SYNC_ENABLED = env_flag("GOOGLE_SHEETS_WEB_SYNC_ENABLED")
GOOGLE_SHEETS_AUTO_SYNC_ENABLED = env_flag("GOOGLE_SHEETS_AUTO_SYNC_ENABLED")
AUTO_SYNC_POLL_SECONDS = max(30, int(os.getenv("AUTO_SYNC_POLL_SECONDS", "60")))
# How often to check whether the slow page data must be prepared again; 0 turns preparing off.
WARM_UP_POLL_SECONDS = max(0, int(os.getenv("WARM_UP_POLL_SECONDS", "5")))

# Local administrator access. Keep these in .env (which is gitignored), never
# in source control. The password value is a one-way PBKDF2 hash.
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "").strip()
ADMIN_SESSION_SECRET = os.getenv("ADMIN_SESSION_SECRET", "").strip()
ADMIN_SESSION_TTL_SECONDS = int(os.getenv("ADMIN_SESSION_TTL_SECONDS", "28800"))
# Browsers share cookies between ports of one host, so the trial site needs its own name.
SESSION_COOKIE = os.getenv("SESSION_COOKIE_NAME", "admin_session")
