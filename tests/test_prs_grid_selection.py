"""A choice in the PRS grids survives a search, a sort and a scroll, and never becomes another row.

A grid row's id is its position in the filtered and sorted view, so the same id names another trait after a
search. The grid keeps its ticks by id: unless they are placed again from the chosen names after each page, the
tick lands on a row nobody chose, and the next click computes scores for it.
"""

from __future__ import annotations

import asyncio
from typing import Any

import polars as pl
import pytest
from prs_ui.mixin import TRAIT_GROUP_BY_ONTOLOGY, TRAIT_GROUP_BY_REPORTED

from webui.state import PRSState, PRSTraitState, _trait_summary_frame

HEART = [f"heart trait {i}" for i in range(700)]
LUNG = [f"lung trait {i}" for i in range(40)]


def _run(handler: Any, state: Any, *args: Any) -> Any:
    """Run an event handler, background ones included, on a bare state."""
    return asyncio.run(getattr(handler, "fn", handler)(state, *args))


@pytest.fixture
def lockable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bare state has no lock to take: ``async with self`` is a no-op in these tests."""

    async def enter(self: Any) -> Any:
        return self

    async def leave(self: Any, *_exc: Any) -> None:
        return None

    for cls in (PRSTraitState, PRSState):
        monkeypatch.setattr(cls, "__aenter__", enter, raising=False)
        monkeypatch.setattr(cls, "__aexit__", leave, raising=False)


@pytest.fixture
def traits(monkeypatch: pytest.MonkeyPatch, lockable: None) -> PRSTraitState:
    """The By Trait grid over 740 one-score traits; a page holds 500."""
    names = [*HEART, *LUNG]
    scores = pl.DataFrame({
        "pgs_id": [f"PGS{i:06d}" for i in range(len(names))],
        "trait_reported": names,
        "trait_efo": names,
        "trait_efo_id": [f"EFO_{i}" for i in range(len(names))],
        "n_variants": range(1, len(names) + 1),
    })

    def build(self: PRSTraitState, genome_build: str, include_harmonized: bool = True) -> pl.DataFrame:
        frame, self._trait_to_pgs = _trait_summary_frame(scores, TRAIT_GROUP_BY_ONTOLOGY)
        return frame

    monkeypatch.setattr(PRSTraitState, "_build_trait_df", build)
    state = PRSTraitState(_reflex_internal_init=True)
    list(state.load_traits("GRCh38"))
    assert len(state.lf_grid_rows) < state.lf_grid_row_count == len(names)
    return state


def _search(state: PRSTraitState, text: str) -> None:
    state.set_trait_query(text)
    _run(PRSTraitState.apply_trait_query, state)


def _ticked(state: Any, key: str = "trait") -> set[str]:
    """The rows the visitor sees ticked."""
    model = state.lf_grid_row_selection_model
    assert model["type"] == "include"
    return {row[key] for row in state.lf_grid_rows if row["__row_id__"] in model["ids"]}


def _click(state: Any, name: str, key: str = "trait") -> None:
    """Tick one more row, as the grid reports it: the ids it shows ticked, plus the new one."""
    row_id = next(row["__row_id__"] for row in state.lf_grid_rows if row[key] == name)
    model = state.lf_grid_row_selection_model
    state.handle_lf_grid_row_selection({"type": "include", "ids": [*model["ids"], row_id]})


def _pgs_of(state: PRSTraitState, names: set[str]) -> set[str]:
    return {pgs for name in names for pgs in state._trait_to_pgs[name]}


def test_a_search_keeps_the_chosen_trait_and_ticks_no_other(traits: PRSTraitState) -> None:
    chosen = traits.lf_grid_rows[3]["trait"]
    _click(traits, chosen)

    other = "lung" if chosen.startswith("heart") else "heart"
    _search(traits, other)
    assert traits.selected_traits == [chosen]
    assert _ticked(traits) == set(), "a row nobody chose is ticked"

    second = traits.lf_grid_rows[7]["trait"]
    _click(traits, second)
    assert set(traits.selected_traits) == {chosen, second}
    assert set(traits.trait_selected_pgs_ids) == _pgs_of(traits, {chosen, second})

    _run(PRSTraitState.clear_trait_query, traits)
    assert _ticked(traits) == {chosen, second} & {row["trait"] for row in traits.lf_grid_rows}


def test_unticking_under_a_search_leaves_the_traits_out_of_view(traits: PRSTraitState) -> None:
    _search(traits, "lung")
    _click(traits, "lung trait 5")
    _search(traits, "heart")
    _click(traits, traits.lf_grid_rows[5]["trait"])
    traits.handle_lf_grid_row_selection({"type": "include", "ids": []})
    assert traits.selected_traits == ["lung trait 5"]


def test_a_sort_moves_the_tick_with_its_trait(traits: PRSTraitState) -> None:
    _search(traits, "lung")
    _click(traits, "lung trait 3")
    _run(PRSTraitState.handle_lf_grid_sort, traits, [{"field": "avg_variants", "sort": "desc"}])
    assert traits.lf_grid_rows[0]["trait"] == "lung trait 39"
    assert _ticked(traits) == {"lung trait 3"}


@pytest.mark.parametrize("how", ["button", "header checkbox"])
def test_select_filtered_takes_every_match_and_only_matches(traits: PRSTraitState, how: str) -> None:
    """More traits match than one page shows; a trait chosen before stays."""
    _search(traits, "lung")
    _click(traits, "lung trait 5")
    _search(traits, "heart")
    assert len(traits.lf_grid_rows) < len(HEART)

    if how == "button":
        traits.select_filtered_traits()
    else:
        traits.handle_lf_grid_row_selection({"type": "exclude", "ids": []})

    expected = {*HEART, "lung trait 5"}
    assert set(traits.selected_traits) == expected
    assert len(traits.selected_traits) == len(expected)
    assert set(traits.trait_selected_pgs_ids) == _pgs_of(traits, expected)

    _run(PRSTraitState.handle_lf_grid_scroll_end, traits, {})
    assert len(traits.lf_grid_rows) == len(HEART)
    assert _ticked(traits) == set(HEART), "rows loaded later are chosen but not ticked"


def _header(state: PRSTraitState, on: bool, under_column_filter: bool = False) -> None:
    """The header checkbox as MUI reports it: under a column filter it lists the loaded ids instead."""
    if not on:
        state.handle_lf_grid_row_selection({"type": "include", "ids": []})
    elif under_column_filter:
        ids = [row["__row_id__"] for row in state.lf_grid_rows]
        state.handle_lf_grid_row_selection({"type": "include", "ids": ids})
    else:
        state.handle_lf_grid_row_selection({"type": "exclude", "ids": []})


@pytest.mark.parametrize("column_filter", [False, True])
def test_the_header_untick_takes_back_what_the_header_tick_chose(traits: PRSTraitState, column_filter: bool) -> None:
    """Rows not scrolled to yet were left chosen with no tick to see."""
    _search(traits, "lung")
    _click(traits, "lung trait 5")
    if column_filter:
        _run(PRSTraitState.clear_trait_query, traits)
        _run(PRSTraitState.handle_lf_grid_filter, traits, {
            "items": [{"field": "trait", "operator": "contains", "value": "heart", "id": 1}],
        })
    else:
        _search(traits, "heart")
    assert len(traits.lf_grid_rows) < traits.lf_grid_row_count == len(HEART)

    _header(traits, True, column_filter)
    assert set(traits.selected_traits) == {*HEART, "lung trait 5"}
    _header(traits, False)
    assert traits.selected_traits == ["lung trait 5"]
    assert set(traits.trait_selected_pgs_ids) == _pgs_of(traits, {"lung trait 5"})


def test_after_a_genome_switch_the_rows_and_select_filtered_agree(traits: PRSTraitState) -> None:
    """The switch clears the filter, so the rows it had narrowed come back too."""
    _run(PRSTraitState.handle_lf_grid_filter, traits, {
        "items": [{"field": "trait", "operator": "contains", "value": "lung", "id": 1}],
    })
    _click(traits, "lung trait 5")
    traits.reset_for_genome_switch()
    list(traits.initialize_traits("GRCh38", "another.parquet"))
    assert traits.lf_grid_row_count == len(HEART) + len(LUNG)
    assert traits.selected_traits == ["lung trait 5"]
    assert _ticked(traits) == {"lung trait 5"} & {row["trait"] for row in traits.lf_grid_rows}


def test_another_visitors_grouping_leaves_this_table_alone(traits: PRSTraitState, monkeypatch) -> None:
    """The grid library keeps one table per state class, for every visitor."""
    other = PRSTraitState(_reflex_internal_init=True)
    other.trait_group_by = TRAIT_GROUP_BY_REPORTED
    theirs = pl.DataFrame({"trait": ["their trait"], "trait_search": ["their trait"], "n_models": [1]})
    monkeypatch.setattr(PRSTraitState, "_build_trait_df", lambda *_args, **_kwargs: theirs)
    list(other.load_traits("GRCh38"))
    assert [row["trait"] for row in other.lf_grid_rows] == ["their trait"]

    _search(traits, "lung")
    assert {row["trait"] for row in traits.lf_grid_rows} == set(LUNG)
    traits.select_filtered_traits()
    assert set(traits.selected_traits) == set(LUNG)
    assert set(traits.trait_selected_pgs_ids) == _pgs_of(traits, set(LUNG))


def test_scrolling_a_sort_with_ties_shows_every_trait_once(traits: PRSTraitState) -> None:
    """Every trait here has one score, so this sort is all ties."""
    _run(PRSTraitState.handle_lf_grid_sort, traits, [{"field": "n_models", "sort": "desc"}])
    _run(PRSTraitState.handle_lf_grid_scroll_end, traits, {})
    shown = [row["trait"] for row in traits.lf_grid_rows]
    assert sorted(shown) == sorted([*HEART, *LUNG])


def test_select_filtered_reads_the_column_filter_as_the_grid_does(traits: PRSTraitState) -> None:
    _run(PRSTraitState.handle_lf_grid_filter, traits, {
        "items": [{"field": "trait", "operator": "contains", "value": "lung trait 1", "id": 1}],
    })
    shown = {row["trait"] for row in traits.lf_grid_rows}
    traits.select_filtered_traits()
    assert set(traits.selected_traits) == shown == {name for name in LUNG if name.startswith("lung trait 1")}


def test_words_typed_but_not_searched_change_nothing(traits: PRSTraitState) -> None:
    """The box is applied by Search; until then the visitor looks at the earlier result."""
    _search(traits, "lung")
    traits.set_trait_query("heart")
    traits.select_filtered_traits()
    assert set(traits.selected_traits) == set(LUNG)


def test_the_score_grid_keeps_its_ticks_on_the_chosen_scores(lockable: None) -> None:
    """By PRS goes through the same page handler."""
    state = PRSState(_reflex_internal_init=True)
    state.prs_selection_mode = "individual"
    ids = [f"PGS{i:06d}" for i in range(20)]
    list(state.set_lazyframe(pl.DataFrame({"pgs_id": ids, "size": range(20)}).lazy()))
    _click(state, ids[3], "pgs_id")
    assert state.selected_pgs_ids == [ids[3]]

    _run(PRSState.handle_lf_grid_sort, state, [{"field": "size", "sort": "desc"}])
    assert state.lf_grid_rows[0]["pgs_id"] == ids[-1]
    assert _ticked(state, "pgs_id") == {ids[3]}

    _click(state, ids[8], "pgs_id")
    assert set(state.selected_pgs_ids) == {ids[3], ids[8]}
