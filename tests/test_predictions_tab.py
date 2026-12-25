"""The Predictions panel: its form helpers, its place in the New analysis menu, and that its components build.

The run itself (job, config, scores, report) is tested in just-dna-pipelines/tests/test_predictions.py.
"""

from __future__ import annotations

import pytest
from just_dna_pipelines.predictions.models import HEAD_NTV3, KRONGENOME_64BP_10X6H, KRONGENOME_F, PREDICTION_MODELS, REGISTERED_MODELS
from just_dna_pipelines.predictions.run_config import (
    DEFAULT_MAX_VARIANTS,
    MAX_REGION_BP,
    VARIANT_SET_ANNOTATED,
    VARIANT_SET_REGION,
)
from webui.pages.annotate import _new_analysis_menu, _right_panel_tab_menu
from webui.pages.predictions import predictions_tab_content
from webui.predictions_state import (
    MAX_VARIANTS_LIMIT,
    PredictionState,
    clamp_max_variants,
    cost_text,
    model_option_rows,
    region_problem,
    what_it_estimates,
)
from webui.state import DEFAULT_TAB_ORDER, PREDICTION_MODELS as STATE_MODELS, RUN_PANELS, UploadState, is_prediction_report


def test_running_is_a_menu_and_the_tabs_list_results() -> None:
    """Anton's tab look (2026-12-21): three tabs that list results; a prediction opens from New analysis."""
    assert DEFAULT_TAB_ORDER == ["reports", "prs", "files"]
    assert set(RUN_PANELS) == {"analysis", "predictions"}
    assert not set(RUN_PANELS) & set(DEFAULT_TAB_ORDER)
    tabs = str(_right_panel_tab_menu().render())
    assert "Predictions" not in tabs
    menu = str(_new_analysis_menu().render())
    assert "Run a prediction" in menu and "Choose annotation modules" in menu


@pytest.mark.parametrize(("panel", "opened"), [("predictions", "predictions"), ("analysis", "analysis"), ("files", "reports")])
def test_the_menu_opens_only_its_panels_and_closing_returns_to_reports(panel: str, opened: str) -> None:
    state = UploadState(_reflex_internal_init=True)
    state.new_analysis_menu_open = True
    state.open_run_panel(panel)
    assert state.right_panel_active_tab == opened
    assert state.new_analysis_menu_open is False
    state.close_run_panel()
    assert state.right_panel_active_tab == "reports"


def test_a_report_is_a_prediction_report_only_when_a_model_wrote_it() -> None:
    assert STATE_MODELS is PREDICTION_MODELS
    for model in PREDICTION_MODELS.values():
        assert is_prediction_report(f"{model.output_stem}_20261216_110200.html")
        assert not is_prediction_report(f"report_{model.output_stem}.html")
    assert not is_prediction_report("report_20261215_203900.html")
    assert not is_prediction_report("coronary_artery_disease_20261215_201200.html")


def test_the_tab_builds_and_offers_every_registered_model() -> None:
    rendered = str(predictions_tab_content().render())
    assert "start_prediction_run" in rendered
    rows = model_option_rows()
    assert [r["id"] for r in rows] == list(PREDICTION_MODELS)
    for row, model in zip(rows, PREDICTION_MODELS.values(), strict=True):
        assert row["licence"] == model.licence and row["card_url"] == model.model_card_url


def test_a_model_that_is_not_published_has_no_card_and_cannot_be_chosen() -> None:
    offered = [row["id"] for row in model_option_rows()]
    assert offered == [m.id for m in REGISTERED_MODELS if m.is_published]
    state = PredictionState(_reflex_internal_init=True)
    chosen = state.model_id
    for model in REGISTERED_MODELS:
        state.set_model_id(model.id)
        assert state.model_id == (model.id if model.is_published else chosen)
        chosen = state.model_id
    assert state.model_id in offered and state.selected_model["id"] == state.model_id


def test_the_panel_names_only_the_signals_and_the_time_of_the_chosen_model() -> None:
    """A model without the NTv3 head is not said to estimate "other cell signals", and its time is its own."""
    assert KRONGENOME_F.has_head(HEAD_NTV3) and not KRONGENOME_64BP_10X6H.has_head(HEAD_NTV3)
    assert "other cell signals" in what_it_estimates(KRONGENOME_F)
    lean = what_it_estimates(KRONGENOME_64BP_10X6H)
    assert "other cell signals" not in lean and "splicing and how open the DNA is" in lean
    assert "about a minute and a half" in cost_text(KRONGENOME_F)
    assert f"about {KRONGENOME_64BP_10X6H.seconds_per_variant} seconds" in cost_text(KRONGENOME_64BP_10X6H)
    state = PredictionState(_reflex_internal_init=True)
    assert state.cost_text == cost_text(PREDICTION_MODELS[state.model_id])
    assert state.intro_text == what_it_estimates(PREDICTION_MODELS[state.model_id])
    assert all(row["status"] in ("", "Superseded") for row in model_option_rows())


@pytest.mark.parametrize("region", ["7:117,559,000-117,560,000", "chrX:1-10"])
def test_a_readable_region_has_no_problem(region: str) -> None:
    assert region_problem(VARIANT_SET_REGION, region) == ""


@pytest.mark.parametrize("region", ["", "   ", "7", "7:9-1", f"1:1-{MAX_REGION_BP + 1}", "ü:1-2x"])
def test_an_unreadable_region_is_explained(region: str) -> None:
    assert region_problem(VARIANT_SET_REGION, region)


def test_the_region_box_is_ignored_for_the_annotated_set() -> None:
    assert region_problem(VARIANT_SET_ANNOTATED, "not a region") == ""


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("7", 7),
        (7.0, 7),
        ("12.9", 12),
        ("0", 1),
        (str(MAX_VARIANTS_LIMIT + 50), MAX_VARIANTS_LIMIT),
        ("", DEFAULT_MAX_VARIANTS),
        ("-3", DEFAULT_MAX_VARIANTS),
        ("abc", DEFAULT_MAX_VARIANTS),
        ("٣", DEFAULT_MAX_VARIANTS),  # a non-ASCII digit is not a plain number here
    ],
)
def test_the_cap_is_clamped_to_a_sane_integer(typed: str | float, expected: int) -> None:
    assert clamp_max_variants(typed) == expected
