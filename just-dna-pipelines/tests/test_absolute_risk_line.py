"""The absolute risk beside a trait's scores: at the percentile shown, for the person's sex, saying what it counts."""

import polars as pl
import pytest
from just_prs.absolute_risk import estimate_absolute_risk_or
from just_prs.enrich import _compute_z_score
from just_prs.prevalence import _PREVALENCE_SCHEMA
from just_prs.prs_catalog import PRSCatalog

from just_dna_pipelines.lite_mcp import prs_catalog
from just_dna_pipelines.lite_mcp.prs_catalog import ABSOLUTE_RISK_BASIS, with_absolute_risk

#: id -> (trait, share, type, sex, odds ratio per standard deviation)
SCORES = {"PGS900001": ("MONDO_0000001", 0.10, "point", None, 1.5),
          "PGS900002": ("MONDO_0000002", 0.13, "lifetime", "female", 1.6),
          "PGS900003": ("MONDO_0000003", 0.50, "cohort", None, 1.4)}


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    meta = tmp_path / "metadata"
    meta.mkdir()
    ids = list(SCORES)
    pl.DataFrame({"pgs_id": ids, "name": ids, "trait_reported": ids, "trait_efo": ids,
                  "trait_efo_id": [SCORES[i][0] for i in ids], "genome_build": ["GRCh38"] * 3,
                  "n_variants": [10] * 3, "pgp_id": ["PGP900001"] * 3}).write_parquet(meta / "scores.parquet")
    empty = {c: pl.Series([None] * 3, dtype=pl.Float64) for c in ("hr_estimate", "beta_estimate", "auroc_estimate", "cindex_estimate")}
    pl.DataFrame({"pgs_id": ids, "pgp_id": ["PGP900001"] * 3, "or_estimate": [SCORES[i][4] for i in ids], **empty}
                 ).write_parquet(meta / "best_performance.parquet")
    rows = [{**dict.fromkeys(_PREVALENCE_SCHEMA), "efo_id": t, "canonical_efo_id": t, "trait_label": t, "prevalence": share,
             "prevalence_type": kind, "sex": sex, "age_range": "18+", "source": f"Source {t}",
             "source_detail": "US, 2020, made up; https://example.org", "confidence": "high"}
            for t, share, kind, sex, _ in SCORES.values()]
    pl.DataFrame(rows, schema=_PREVALENCE_SCHEMA).write_parquet(meta / "trait_prevalence.parquet")
    built = PRSCatalog(cache_dir=tmp_path)
    monkeypatch.setattr(prs_catalog, "_CATALOG", built)
    return built


def _row(pgs_id, percentile, **more):
    return {"pgs_id": pgs_id, "percentile": percentile, **more}


def test_the_risk_is_the_one_of_the_percentile_shown_not_of_the_rows_own_z(catalog):
    """`just_prs_scorer` may place a score anew, so a row's figure must follow the percentile beside it: here the row
    also carries another z-score and another group's percentile, as a placed row does."""
    [row] = with_absolute_risk([_row("PGS900001", 92.0, z_score=0.0, pct_EUR=49.0)], lambda: "male", "EUR")
    expected = estimate_absolute_risk_or(_compute_z_score(92.0), 1.5, 0.10).absolute_risk
    at_49 = estimate_absolute_risk_or(_compute_z_score(49.0), 1.5, 0.10).absolute_risk
    assert row["absolute_risk_percent"] == pytest.approx(expected * 100)
    assert row["absolute_risk_percent"] != pytest.approx(at_49 * 100, rel=0.05)
    assert row["population_average_percent"] == pytest.approx(10.0)


@pytest.mark.parametrize("sex, shown", [("female", True), ("male", False), ("", False)])
def test_a_figure_of_one_sex_is_shown_to_that_sex_only(catalog, sex, shown):
    """The saved figure is of another day: it goes either way."""
    [row] = with_absolute_risk([_row("PGS900002", 80.0, absolute_risk_percent=99.0)], lambda: sex, "EUR")
    assert (row["absolute_risk_percent"] is not None) is shown and row["absolute_risk_percent"] != 99.0
    words = row[ABSOLUTE_RISK_BASIS]
    assert ("over a lifetime (women, ages 18+, US" in words) if shown else ("for women only" in words)
    assert ("sex is not known" in words) is (sex == "")


def test_lifetime_risk_and_the_share_who_have_it_now_are_never_worded_alike(catalog):
    now, life = with_absolute_risk([_row("PGS900001", 50.0), _row("PGS900002", 50.0)], lambda: "female", "EUR")
    assert "have it or have had it" in now[ABSOLUTE_RISK_BASIS] and "lifetime" not in now[ABSOLUTE_RISK_BASIS]
    assert "lifetime" in life[ABSOLUTE_RISK_BASIS]


def test_a_studys_share_of_cases_gives_no_figure(catalog):
    [row] = with_absolute_risk([_row("PGS900003", 80.0)], lambda: "female", "EUR")
    assert row["absolute_risk_percent"] is None and ABSOLUTE_RISK_BASIS not in row


def test_without_the_table_rows_are_returned_as_they_are(catalog):
    (catalog.metadata_dir / "trait_prevalence.parquet").unlink()
    rows = [_row("PGS900001", 80.0)]
    assert with_absolute_risk(rows, lambda: "male", "EUR") == rows


def test_the_sex_is_looked_up_only_for_a_disease_with_a_figure_of_one_sex(catalog):
    """Finding it reads the sample's record, and its genome where the record says nothing."""
    asked = []
    both = with_absolute_risk([_row("PGS900001", 80.0), _row("PGS900003", 80.0)], lambda: asked.append(1) or "male", "EUR")
    assert both[0]["absolute_risk_percent"] is not None and asked == []
    with_absolute_risk([_row("PGS900002", 80.0)], lambda: asked.append(1) or "male", "EUR")
    assert asked == [1]
