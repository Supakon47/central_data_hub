"""Slow results are computed once and prepared ahead of the first visitor."""

import asyncio
import contextlib
import threading
import time

from app import warm_up
from app.database import SessionLocal
from app.services import cache
from app.services.cache import cached_for_records


def test_visitors_arriving_together_share_one_computation():
    calls = []

    def compute():
        calls.append(1)
        time.sleep(0.2)
        return "result"

    results = []

    def visit():
        with SessionLocal() as session:
            results.append(cached_for_records(session, "shared", compute))

    threads = [threading.Thread(target=visit) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == ["result"] * 4
    assert len(calls) == 1


def test_a_failed_computation_does_not_block_the_next_one(session):
    def fail():
        raise ValueError("no")

    with contextlib.suppress(ValueError):
        cached_for_records(session, "flaky", fail)
    assert cached_for_records(session, "flaky", lambda: 1) == 1


def test_preparing_fills_what_the_first_page_needs():
    warm_up.prepare_results()
    assert {"location_index", "placements", "filter_options", "dashboard::"} <= set(cache._RESULT_CACHE)


def test_loop_prepares_at_start_and_after_data_settles(monkeypatch):
    versions = iter([(1,), (1,), (2,), (3,), (3,), (3,)])
    prepared_at = []
    seen = []

    def next_version():
        try:
            seen.append(next(versions))
        except StopIteration:
            raise asyncio.CancelledError from None
        return seen[-1]

    monkeypatch.setattr(warm_up, "current_version", next_version)
    monkeypatch.setattr(warm_up, "prepare_results", lambda: prepared_at.append(len(seen)))
    with contextlib.suppress(asyncio.CancelledError):
        asyncio.run(warm_up.warm_up_loop(0))
    # At the start, then only once version 3 has been seen twice in a row.
    assert prepared_at == [1, 5]
