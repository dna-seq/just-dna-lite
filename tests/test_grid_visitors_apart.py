"""Two visitors with a table open never see each other's rows.

The grid library files a table under its state class's name, one slot for every visitor. A person's genome is in
these tables, so each visitor gets a slot of their own (``SafeGridMixin.set_lazyframe``).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from reflex_mui_datagrid.lazyframe_grid import _cache_registry

from webui import grid
from webui.state import OutputPreviewState, PRSState, UploadState

GRIDS = [UploadState, OutputPreviewState, PRSState]


def _run(handler: Any, state: Any, *args: Any) -> Any:
    return asyncio.run(getattr(handler, "fn", handler)(state, *args))


@pytest.fixture(autouse=True)
def lockable(monkeypatch: pytest.MonkeyPatch) -> None:
    async def enter(self: Any) -> Any:
        return self

    async def leave(self: Any, *_exc: Any) -> None:
        return None

    for cls in GRIDS:
        monkeypatch.setattr(cls, "__aenter__", enter, raising=False)
        monkeypatch.setattr(cls, "__aexit__", leave, raising=False)


def _genome(owner: str) -> pl.LazyFrame:
    return pl.DataFrame({"owner": [owner] * 900, "start": range(900)}).lazy()


def _open(cls: type, owner: str) -> Any:
    state = cls(_reflex_internal_init=True)
    list(state.set_lazyframe(_genome(owner), chunk_size=300))
    return state


def _owners(state: Any) -> set[str]:
    return {row["owner"] for row in state.lf_grid_rows}


@pytest.mark.parametrize("cls", GRIDS)
def test_scroll_and_sort_show_only_the_visitors_own_rows(cls: type) -> None:
    first, _second = _open(cls, "first"), _open(cls, "second")
    _run(cls.handle_lf_grid_scroll_end, first, {})
    assert len(first.lf_grid_rows) == 600 and _owners(first) == {"first"}
    _run(cls.handle_lf_grid_sort, first, [{"field": "start", "sort": "desc"}])
    assert first.lf_grid_rows[0]["start"] == 899 and _owners(first) == {"first"}


@pytest.mark.parametrize("cls", GRIDS)
def test_two_tables_opened_at_the_same_moment_stay_apart(cls: type) -> None:
    """The library yields between filing a table and reading its first page."""
    first, second = cls(_reflex_internal_init=True), cls(_reflex_internal_init=True)
    opening = [iter(first.set_lazyframe(_genome("first"))), iter(second.set_lazyframe(_genome("second")))]
    while opening:
        opening = [steps for steps in opening if next(steps, StopIteration) is not StopIteration]
    assert _owners(first) == {"first"} and _owners(second) == {"second"}


def test_a_late_sort_on_a_cleared_preview_shows_nobodys_rows() -> None:
    """MUI repeats its sort after a remount, when the table may be gone already."""
    first = _open(OutputPreviewState, "first")
    _open(OutputPreviewState, "second")
    first.clear_output_preview()
    _run(OutputPreviewState.handle_lf_grid_sort, first, [{"field": "start", "sort": "desc"}])
    assert first.lf_grid_rows == []


def test_the_slots_of_visitors_who_left_do_not_pile_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grid, "_MAX_VISITOR_TABLES", 3)
    visitors = [_open(OutputPreviewState, f"visitor {i}") for i in range(6)]
    mine = [key for key in _cache_registry if key.startswith("OutputPreviewState")]
    assert len(mine) == 3
    _run(OutputPreviewState.handle_lf_grid_scroll_end, visitors[-1], {})
    assert _owners(visitors[-1]) == {"visitor 5"}
    # Opening another table gives the visitor's own slot back instead of taking one more.
    list(visitors[-1].set_lazyframe(_genome("visitor 5")))
    assert len([key for key in _cache_registry if key.startswith("OutputPreviewState")]) == 3
