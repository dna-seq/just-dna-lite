"""Two warm worker processes that build the PRS results views (the results grid and the trait summary).

prs-ui builds them as methods on the state. On the event loop they froze the server for everyone; in a
thread of the web process they froze it worse on the demo server (whale, 2026-12-16: /ping never came
back within 85 s and the watchdog restarted the app). In a process of their own they cannot: no shared
interpreter lock, no Polars call in the web process.

A pool apart from ``webui.compute.pool`` because a build needs ``webui.state``, whose import takes
several seconds: these workers do it once at server start, with the PRS catalog, and the grid-query workers never do.
"""

from __future__ import annotations

import asyncio
import hashlib
import multiprocessing
import pickle
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any

from webui.compute.pool import DEFAULT_TIMEOUT_SEC, ComputeTimeout, kill_pool_workers

WORKERS = 2

#: Finished builds kept for the next visitor who opens the same results (a public demo's two genomes).
REMEMBERED_BUILDS = 8
#: Fields that differ between visitors or moments and that no builder reads. A field missing here only
#: costs a rebuild; one listed here wrongly would show an outdated view, so list only what is certain.
NOT_AN_INPUT = frozenset({
    "status_message", "prs_progress", "prs_computing", "prs_compute_token", "prs_summary_building",
    "_prs_view_generation", "_prs_summary_generation",
})

_remembered: OrderedDict[str, bytes] = OrderedDict()

_pool: ProcessPoolExecutor | None = None


def _warm_child() -> None:
    from webui.state import warm_prs_catalog

    warm_prs_catalog(resolve_aliases=False)


def _ready() -> None:
    """Nothing: submitting it makes the executor start its workers."""


def _render_in_worker(values: dict[str, Any], summary: bool, chart: bool) -> dict[str, Any]:
    from webui.state import PRSState, _ensure_prs_catalog_cache_current, _render_prs_views

    _ensure_prs_catalog_cache_current(values["cache_dir"])
    return _render_prs_views(PRSState(_reflex_internal_init=True), values, summary, chart)


def start_prs_views_pool() -> ProcessPoolExecutor:
    """Start the workers if they are not running, importing what a build needs."""
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(
            max_workers=WORKERS,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_warm_child,
        )
        _pool.submit(_ready)
    return _pool


def stop_prs_views_pool() -> None:
    """Stop the workers, killing a build still running."""
    global _pool
    pool, _pool = _pool, None
    if pool is not None:
        kill_pool_workers(pool)
        pool.shutdown(wait=False, cancel_futures=True)


def _build_key(values: dict[str, Any], summary: bool, chart: bool) -> str:
    inputs = sorted((name, value) for name, value in values.items() if name not in NOT_AN_INPUT)
    # repr, not pickle: pickle writes a shared string once, so equal inputs can pickle differently.
    return hashlib.sha256(repr((inputs, summary, chart)).encode()).hexdigest()


async def render_prs_views(values: dict[str, Any], summary: bool, chart: bool) -> dict[str, Any]:
    """Build the views from plain field values in a worker; returns the fields to write back.

    The same inputs give the remembered build, as its own copy, without a worker.
    Raises ``ComputeTimeout`` when a build outlives the compute budget; its workers are killed.
    """
    key = _build_key(values, summary, chart)
    if key in _remembered:
        _remembered.move_to_end(key)
        return pickle.loads(_remembered[key])
    pool = start_prs_views_pool()
    future = asyncio.get_running_loop().run_in_executor(pool, _render_in_worker, values, summary, chart)
    try:
        changed = await asyncio.wait_for(asyncio.shield(future), timeout=DEFAULT_TIMEOUT_SEC)
        _remembered[key] = pickle.dumps(changed)
        while len(_remembered) > REMEMBERED_BUILDS:
            _remembered.popitem(last=False)
        return changed
    except BrokenProcessPool:
        stop_prs_views_pool()  # a dead worker breaks its pool for good: the next build starts a new one
        raise
    except TimeoutError as exc:
        future.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
        stop_prs_views_pool()
        raise ComputeTimeout(f"PRS views exceeded {DEFAULT_TIMEOUT_SEC:.0f}s and were killed") from exc
