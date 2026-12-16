"""PRS results views are built on a detached state in a worker process, never in the web process.

prs-ui builds the results grid and the trait summary as methods on the state; on the loop, opening a
genome with 134 saved scores froze the demo server for ~10 s for every visitor, and in a thread of the
web process the server never came back at all (2026-12-16).
"""

from __future__ import annotations

import asyncio
import copy
import json
import pickle
import time
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from webui.compute import prs_views
from webui.compute.prs_views import _build_key, render_prs_views, stop_prs_views_pool
from webui.state import PRSState, _apply_prs_views, _prs_view_values, _render_prs_views

PUBLIC_CHECKPOINT = Path("/data/just-dna-lite/output/users/anonymous/antonkulaga/prs_results.json")


def _values_with(rows: list[dict]) -> dict:
    live = PRSState(_reflex_internal_init=True)
    live.prs_results = rows
    return _prs_view_values(live)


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


def test_a_change_the_visitor_made_meanwhile_is_kept() -> None:
    live = PRSState(_reflex_internal_init=True)
    values = _prs_view_values(live)
    live.selected_result_id = "the chart the visitor opened while the views were building"
    _apply_prs_views(live, values, {"selected_result_id": "the builder's pick", "prs_results_rows": [{"id": 0}]})
    assert live.selected_result_id == "the chart the visitor opened while the views were building"
    assert live.get_value("prs_results_rows") == [{"id": 0}]


def test_switching_to_by_trait_hands_the_summary_to_a_background_event(monkeypatch) -> None:
    """The tab switch rebuilt the summary on the event loop; now it only returns the event that does."""

    def on_the_loop(self: PRSState) -> None:
        raise AssertionError("build_trait_summary ran inside the tab-switch handler")

    monkeypatch.setattr(PRSState, "build_trait_summary", on_the_loop)
    live = PRSState(_reflex_internal_init=True)
    live.prs_results = [{"pgs_id": "PGS000001"}]
    event = live.set_prs_selection_mode("traits")
    assert "rebuild_prs_views" in str(event)
    live._prs_summary_generation = live._prs_view_generation  # built, or being built, for these results
    assert live.set_prs_selection_mode("traits") is None


def test_a_build_is_remembered_for_the_same_results_and_never_for_others(monkeypatch) -> None:
    prs_views._remembered.clear()
    values = _values_with([{"pgs_id": "PGS000001", "score": 1.0}])
    key = _build_key(values, True, True)
    prs_views._remembered[key] = pickle.dumps({"prs_results_rows": [{"id": 7}]})
    monkeypatch.setattr(prs_views, "start_prs_views_pool", lambda: pytest.fail("a remembered build started a worker"))
    later = {**copy.deepcopy(values), "status_message": "another moment", "_prs_view_generation": 5}
    first = asyncio.run(render_prs_views(later, True, True))
    first["prs_results_rows"][0]["id"] = "edited by the first visitor"
    assert asyncio.run(render_prs_views(later, True, True)) == {"prs_results_rows": [{"id": 7}]}
    for other in (
        {**values, "prs_results": [{"pgs_id": "PGS000001", "score": 2.0}]},
        {**values, "selected_ancestry": "AFR"},
        {**values, "prs_results_source_file": "another genome"},
    ):
        assert _build_key(other, True, True) != key
    assert _build_key(values, False, True) != key
    assert "router_data" not in values, "a visitor's connection details would make every build unique"
    prs_views._remembered.clear()


class _Live:
    """A PRSState behind the ``async with self`` a background event gets from Reflex."""

    def __init__(self, state: PRSState) -> None:
        object.__setattr__(self, "state", state)

    async def __aenter__(self) -> "_Live":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    def __getattr__(self, name: str) -> object:
        return getattr(self.state, name)

    def __setattr__(self, name: str, value: object) -> None:
        setattr(self.state, name, value)


@pytest.mark.parametrize(("detected", "rebuilds"), [("EUR", False), ("AFR", True)])
def test_detecting_the_ancestry_never_rebuilds_the_summary_on_the_loop(monkeypatch, detected, rebuilds) -> None:
    def on_the_loop(self: PRSState) -> None:
        raise AssertionError("build_trait_summary ran in the web process")

    found = SimpleNamespace(superpopulation=detected, confidence=0.99, fine_population="", fine_confidence=0.0)
    catalog = SimpleNamespace(infer_sample_ancestry=lambda **_kwargs: found)
    monkeypatch.setattr(PRSState, "build_trait_summary", on_the_loop)
    monkeypatch.setattr("webui.state._get_prs_catalog", lambda _cache_dir: catalog)
    state = PRSState(_reflex_internal_init=True)
    state.set_prs_genotypes_lf(pl.LazyFrame({"chrom": ["1"], "pos": [1], "genotype": [["A", "G"]]}))
    state.prs_initialized_for_file = "sample.parquet"
    state.prs_results = [{"pgs_id": "PGS000001"}]
    state.prs_view_mode = "grouped"
    event = asyncio.run(PRSState.event_handlers["detect_sample_ancestry"].fn(_Live(state)))
    assert (state.ancestry_detection_status, state.selected_ancestry) == ("done", detected)
    assert ("rebuild_prs_views" in str(event)) is rebuilds


@pytest.mark.skipif(not PUBLIC_CHECKPOINT.is_file(), reason="needs a public genome's saved PRS results")
def test_views_from_the_worker_equal_the_ones_built_in_place_and_the_loop_stays_free() -> None:
    rows = json.loads(PUBLIC_CHECKPOINT.read_text())[:20]
    in_place = PRSState(_reflex_internal_init=True)
    in_place.prs_results = copy.deepcopy(rows)
    in_place._build_prs_results_grid()
    in_place.build_trait_summary()

    async def build() -> tuple[dict, float]:
        worst, last = 0.0, time.monotonic()

        async def ticker() -> None:
            nonlocal worst, last
            while True:
                await asyncio.sleep(0.02)
                worst, last = max(worst, time.monotonic() - last), time.monotonic()

        task = asyncio.create_task(ticker())
        changed = await render_prs_views(_values_with(copy.deepcopy(rows)), True, True)
        task.cancel()
        return changed, worst

    try:
        changed, worst = asyncio.run(build())
    finally:
        stop_prs_views_pool()
    for name in ("prs_results_rows", "prs_results_columns", "trait_summary_rows"):
        assert changed[name] == in_place.get_value(name), name
    assert worst < 0.5
