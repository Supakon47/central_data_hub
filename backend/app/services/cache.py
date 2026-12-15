"""Reuse whole-table computations until the underlying data changes."""

import threading
from collections import defaultdict
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import DataSource, Record, SourceSheetConfig

_RESULT_CACHE: dict[str, tuple[tuple, object]] = {}
# One lock per result: requests arriving together wait for one computation instead of each repeating it.
_LOCKS: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def records_version(session: Session) -> tuple:
    """A cheap fingerprint that changes whenever records, sources or sheet roles change."""
    records = session.execute(
        select(func.count(Record.id), func.max(Record.id), func.max(Record.updated_at))
    ).one()
    sources = session.execute(select(func.count(DataSource.id), func.max(DataSource.updated_at))).one()
    sheets = session.execute(
        select(func.count(SourceSheetConfig.id), func.max(SourceSheetConfig.updated_at))
    ).one()
    return (*records, *sources, *sheets)


def cached_for_records[T](session: Session, name: str, compute: Callable[[], T]) -> T:
    """Return the cached result of ``compute`` while no record or source has changed.

    Callers must treat the returned value as read-only, since it is shared.
    """
    version = records_version(session)
    hit = _RESULT_CACHE.get(name)
    if hit is not None and hit[0] == version:
        return hit[1]  # type: ignore[return-value]
    with _LOCKS[name]:
        # Someone else may have finished it, for this or a newer version, while this call waited.
        version = records_version(session)
        hit = _RESULT_CACHE.get(name)
        if hit is not None and hit[0] == version:
            return hit[1]  # type: ignore[return-value]
        value = compute()
        _RESULT_CACHE[name] = (version, value)
    return value
