"""PRS results views are built on a detached state in a worker thread, never on the event loop.

prs-ui builds the results grid and the trait summary as methods on the state; on the loop, opening a
genome with 134 saved scores froze the demo server for ~10 s for every visitor (2026-12-16).
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import json
import time
from pathlib import Path

import pytest

from webui.state import PRSState, _render_prs_views

PUBLIC_CHECKPOINT = Path("/data/just-dna-lite/output/users/anonymous/antonkulaga/prs_results.json")


def _values_with(rows: list[dict]) -> dict:
    live = PRSState(_reflex_internal_init=True)
    live.prs_results = rows
    return {name: live.get_value(name) for name in type(live).get_fields()}


def test_the_builders_never_touch_the_live_rows_and_only_reassigned_fields_come_back(monkeypatch) -> None:
    rows = [{"pgs_id": "PGS000001", "score": 1.0}]
    original = copy.deepcopy(rows)

    def grid(self: PRSState) -> None:
        self.prs_results[0]["score"] = 99.0  # a builder that edits a row in place
        self.prs_results_rows = [{"id": 0}]
        self.status_message = "the builder's own message"

    monkeypatch.setattr(PRSState, "_build_prs_results_grid", grid)
    changed = _render_prs_views(PRSState(_reflex_internal_init=True), _values_with(rows), summary=False)
    assert rows == original
    assert changed == {"prs_results_rows": [{"id": 0}]}


def test_the_event_loop_keeps_ticking_while_the_views_build(monkeypatch) -> None:
    def slow_grid(self: PRSState) -> None:
        time.sleep(1.0)
        self.prs_results_rows = [{"id": 0}]

    monkeypatch.setattr(PRSState, "_build_prs_results_grid", slow_grid)
    values = _values_with([{"pgs_id": "PGS000001"}])
    scratch = PRSState(_reflex_internal_init=True)

    async def run() -> float:
        worst, last = 0.0, time.monotonic()

        async def ticker() -> None:
            nonlocal worst, last
            while True:
                await asyncio.sleep(0.02)
                now = time.monotonic()
                worst, last = max(worst, now - last), now

        task = asyncio.create_task(ticker())
        context = contextvars.copy_context()
        changed = await asyncio.get_running_loop().run_in_executor(
            None, context.run, _render_prs_views, scratch, values, False
        )
        task.cancel()
        assert changed == {"prs_results_rows": [{"id": 0}]}
        return worst

    assert asyncio.run(run()) < 0.2


@pytest.mark.skipif(not PUBLIC_CHECKPOINT.is_file(), reason="needs a public genome's saved PRS results")
def test_off_loop_views_equal_the_ones_built_in_place() -> None:
    rows = json.loads(PUBLIC_CHECKPOINT.read_text())[:20]
    in_place = PRSState(_reflex_internal_init=True)
    in_place.prs_results = copy.deepcopy(rows)
    in_place._build_prs_results_grid()
    in_place.build_trait_summary()
    changed = _render_prs_views(PRSState(_reflex_internal_init=True), _values_with(copy.deepcopy(rows)), summary=True)
    for name in ("prs_results_rows", "prs_results_columns", "trait_summary_rows"):
        assert changed[name] == in_place.get_value(name), name
