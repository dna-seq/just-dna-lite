"""A saved polygenic score loses an absolute risk measured against a study's share of cases (GitHub issue 56)."""

import json
from pathlib import Path

import pytest
from just_prs.absolute_risk import NO_POPULATION_PREVALENCE, WITHHELD_CAVEAT
from just_prs.models import AbsoluteRiskStatus
from just_prs.trait_summary import row_has_absolute_risk, row_risk_withheld

from just_dna_pipelines import prs_files
from just_dna_pipelines.annotation.report_logic import load_prs_results
from just_dna_pipelines.lite_mcp.cohort_prs import _checkpoint_rows
from just_dna_pipelines.prs_files import (
    PRS_CHECKPOINT_FILENAME,
    dominance_scores,
    normalize_pgs_ids,
    withhold_study_share_risk,
)

KEPT = {"pgs_id": "PGS000004", "score": 0.41, "percentile": "84.1", "trait": "Breast cancer", "match_rate": 97.0}


def _saved(source: str) -> dict:
    """A row as prs-ui 0.5.4 saved it, with invented values."""
    return {
        **KEPT, "absolute_risk": "1.3% (pop. avg: 0.8%)", "absolute_risk_percent": 1.3,
        "population_average_percent": 0.8, "risk_ratio_value": 1.6, "absolute_risk_method": "OR per SD",
        "absolute_risk_detail": f"Best estimate: 1.3% via OR per SD | Population average: 0.8% | "
                                f"Prevalence source: {source} | Confidence: low",
        "risk_agreement": "single", "risk_estimate_methods": ["OR per SD"], "risk_estimates_by_method": {"OR per SD": "1.3%"},
        "heritability_metrics": [{"population": "European", "h2": "0.252", "risk": "4.2%", "ratio": "0.87x"}],
        "heritability_detail": "h² EUR (pan_ukbb): h²=0.252, risk=4.2%, ratio=0.87x, confidence=high",
    }


@pytest.mark.parametrize("source", ["gwas_catalog_cohort", "pgs_eval_cohort"])
def test_a_figure_from_a_studys_case_share_is_withheld_and_the_score_stays(source: str) -> None:
    saved = _saved(source)
    row = withhold_study_share_risk(saved)
    assert row_has_absolute_risk(saved) and not row_has_absolute_risk(row) and row_risk_withheld(row)
    assert {k: row[k] for k in KEPT} == KEPT
    assert "1.3%" not in json.dumps(row) and "4.2%" not in json.dumps(row) and "0.87x" not in json.dumps(row)
    assert row["heritability_metrics"][0]["h2"] == "0.252" and "confidence=high" in row["heritability_detail"]
    assert withhold_study_share_risk(row) == row
    assert saved == _saved(source), "the row handed in was changed"


@pytest.mark.parametrize("row", [_saved("seer_lifetime"), KEPT, {**KEPT, "absolute_risk_detail": None}])
def test_a_row_of_another_source_or_with_no_figure_is_untouched(row: dict) -> None:
    assert withhold_study_share_risk(row) is row


def test_the_words_are_the_ones_just_prs_writes() -> None:
    assert prs_files.RISK_WITHHELD_TEXT == NO_POPULATION_PREVALENCE
    assert prs_files.RISK_WITHHELD_DETAIL == WITHHELD_CAVEAT
    assert prs_files.RISK_WITHHELD_STATUS == AbsoluteRiskStatus.WITHHELD_NO_POPULATION_PREVALENCE.value


def test_the_report_and_the_cohort_view_read_saved_rows_without_it(tmp_path: Path) -> None:
    (tmp_path / PRS_CHECKPOINT_FILENAME).write_text(json.dumps([_saved("gwas_catalog_cohort")]), encoding="utf-8")
    assert not any(row_has_absolute_risk(r) for r in load_prs_results(tmp_path))
    assert not any(row_has_absolute_risk(r) for r in _checkpoint_rows(tmp_path).values())


@pytest.mark.parametrize("saved_by, shown", [(None, False), ("0.12.7", False), ("0.12.8", True), ("0.13.0", True)])
def test_a_score_an_older_just_prs_got_wrong_is_not_read(tmp_path: Path, saved_by: str | None, shown: bool) -> None:
    """Dominant and recessive rows were scored as additive before 0.12.8; a score without them stays, whoever saved it."""
    row = {"pgs_id": "PGS000319", "percentile": "83.8"} | ({"just_prs": saved_by} if saved_by else {})
    (tmp_path / "prs_results.json").write_text(json.dumps([row, {"pgs_id": "PGS000001", "percentile": "50.0"}]))
    expected = {"PGS000001", "PGS000319"} if shown else {"PGS000001"}
    assert {r["pgs_id"] for r in load_prs_results(tmp_path)} == expected == set(_checkpoint_rows(tmp_path))


def test_the_list_of_dominance_scores_holds_well_formed_ids() -> None:
    assert dominance_scores() and list(dominance_scores()) == normalize_pgs_ids(list(dominance_scores()))
