"""Central Data Hub web application: wires the routers, static files and background sync."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .access import require_sign_in
from .automatic_sync import automatic_sync_loop
from .config import APP_NAME, AUTO_SYNC_POLL_SECONDS, FRONTEND_DIR, IMAGE_STORAGE_DIR
from .db_upgrade import upgrade_database
from .routers import (
    admin_auth,
    admin_records,
    admin_sources,
    dashboard,
    locations,
    movements,
    quality,
    records,
    system,
)
from .services.google import automatic_sync_available


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Bring the schema up to date (Alembic) before serving any request.
    upgrade_database()
    task = None
    if automatic_sync_available():
        task = asyncio.create_task(automatic_sync_loop(AUTO_SYNC_POLL_SECONDS))
    yield
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title=APP_NAME, version="0.1.0", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")
app.mount("/media", StaticFiles(directory=IMAGE_STORAGE_DIR), name="media")


app.middleware("http")(require_sign_in)

for module in (system, records, movements, dashboard, quality, locations, admin_auth, admin_sources, admin_records):
    app.include_router(module.router)
