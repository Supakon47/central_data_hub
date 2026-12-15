"""Prepare the slow whole-table results before anyone asks for them.

Placements, filter choices and the dashboard are computed from every record and
then reused until the data changes (services/cache.py). Without this loop the
first visitor after a start or an edit would wait for that computation.
"""

import asyncio
import logging
import time

from .database import SessionLocal
from .routers.dashboard import dashboard
from .routers.quality import data_completeness
from .routers.records import filter_options
from .services.cache import records_version
from .services.placement import Placements

LOGGER = logging.getLogger("uvicorn.error")


def current_version() -> tuple:
    with SessionLocal() as session:
        return records_version(session)


def prepare_results() -> None:
    """Compute what the first page needs, the slowest first."""
    started = time.monotonic()
    with SessionLocal() as session:
        Placements(session)
        filter_options(session)
        dashboard(session)
        data_completeness(session)
    LOGGER.info("Prepared page data in %.1f seconds", time.monotonic() - started)


async def warm_up_loop(poll_seconds: int) -> None:
    """Prepare once at the start, then again after each change to the data."""
    prepared: tuple | None = None
    previous: tuple | None = None
    while True:
        try:
            version = await asyncio.to_thread(current_version)
            # Wait until the data has settled, so an import does not recompute after every batch.
            if version != prepared and (prepared is None or version == previous):
                await asyncio.to_thread(prepare_results)
                prepared = version
            previous = version
        except Exception:
            LOGGER.exception("Could not prepare page data; pages will compute it when opened")
        await asyncio.sleep(poll_seconds)
