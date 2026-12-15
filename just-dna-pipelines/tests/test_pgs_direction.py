"""V6, direction against PGS Catalog weights (RM17): a module's effect sign against the scores for its trait."""

from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.validation.pgs_direction import (
    CLUMPED_MAX_VARIANTS,
    module_effects,
    pgs_direction_check,
    weight_is_ratio,
)

EFO, OTHER_EFO = "EFO_0007660", "EFO_0004784"


def _row(rsid: str, start: int, ref: str, alts: list[str], allele: str, size: float, measure: str = "beta",
         efo: str = EFO, genotype: tuple[str, str] = ("A", "A")) -> dict:
    return {"rsid": rsid, "chrom": "1", "start": start, "ref": ref, "alts": alts, "genotype": list(genotype),
            "effect_allele": allele, "effect_size": size, "effect_measure": measure, "trait_efo_id": efo}


def _module(tmp_path: Path, rows: list[dict]) -> Path:
    d = tmp_path / "mod"
    d.mkdir()
    pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "alts": pl.List(pl.String),
                                         "genotype": pl.List(pl.String)}).write_parquet(d / "weights.parquet")
    return d


def _score(tmp_path: Path, pgs_id: str, rows: list[dict]) -> Path:
    path = tmp_path / f"{pgs_id}_hmPOS_GRCh38.parquet"
    pl.DataFrame(rows, schema={"hm_rsID": pl.String, "hm_chr": pl.String, "hm_pos": pl.Int64,
                               "effect_allele": pl.String, "other_allele": pl.String,
                               "effect_weight": pl.Float64}).write_parquet(path)
    return path


def _scores(rows: list[tuple], status: str = "resolved", direction: str = "increases") -> pl.DataFrame:
    """Scores as `score_table` returns them; a row may carry its own (curation_status, direction)."""
    rows = [r if len(r) == 6 else (*r, status, direction) for r in rows]
    return pl.DataFrame(rows, schema=["pgs_id", "trait_efo_id", "weight_type", "n_variants", "curation_status",
                                      "direction"], orient="row"
                        ).with_columns(trait_reported=pl.lit("trait"), name=pl.lit("score"),
                                       higher_percentile_means=pl.lit("higher score = more trait"))


def _fetch(tmp_path: Path):
    return lambda pgs_id: p if (p := tmp_path / f"{pgs_id}_hmPOS_GRCh38.parquet").exists() else None


def test_each_comparison_is_counted_by_its_sign_and_alleles(tmp_path: Path) -> None:
    module = _module(tmp_path, [
        _row("rs1", 100, "A", ["G"], "A", 0.2),            # score names A, positive: agrees
        _row("rs1", 100, "A", ["G"], "A", 0.2, genotype=("A", "G")),  # the same effect on another genotype row
        _row("rs2", 200, "C", ["T"], "T", -0.1),           # score names C (the other allele), positive: T is negative
        _row("rs3", 300, "G", ["C"], "G", 1.4, "OR"),      # ratio above 1; score weights G negatively: disagrees
        _row("rs4", 400, "T", ["A", "C"], "A", 0.3),       # score names C with no other allele, site multi-allelic
        _row("rs5", 500, "G", ["A"], "A", 0.3),            # zero weight
        _row("rs6", 600, "A", ["G"], "A", 0.3),            # listed by no score
        _row("rs7", 700, "A", ["G"], "A", 0.3, efo=OTHER_EFO),  # its trait has no score
    ])
    _score(tmp_path, "PGS1", [
        {"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "A", "other_allele": "G", "effect_weight": 0.01},
        {"hm_rsID": "rs2", "hm_chr": "chr1", "hm_pos": 200, "effect_allele": "C", "other_allele": "T", "effect_weight": 0.02},
        {"hm_rsID": "rs3", "hm_chr": "1", "hm_pos": 300, "effect_allele": "G", "other_allele": "C", "effect_weight": -0.5},
        {"hm_rsID": "rs4", "hm_chr": "1", "hm_pos": 400, "effect_allele": "C", "other_allele": None, "effect_weight": 0.1},
        {"hm_rsID": "rs5", "hm_chr": "1", "hm_pos": 500, "effect_allele": "A", "other_allele": "G", "effect_weight": 0.0},
        {"hm_rsID": "rs1", "hm_chr": "2", "hm_pos": 600, "effect_allele": "A", "other_allele": "G", "effect_weight": 0.1},
    ])
    r = pgs_direction_check(module, scores=_scores([("PGS1", EFO, "beta", 50)]), fetch=_fetch(tmp_path)).as_dict()
    assert (r["n"], r["agreeing"], r["disagreeing"]) == (3, 2, 1)
    assert [(d["rsid"], d["module_sign"], d["oriented_sign"]) for d in r["disagreements"]] == [("rs3", 1, -1)]
    assert r["not_assessed"] == {"comparison: score names no other allele at a multi-allelic site": 1,
                                 "comparison: zero weight": 1,
                                 "effect: trait has no PGS Catalog score": 1,
                                 "effect: variant in none of the trait's scores": 1,
                                 "effect: listed, but no score could be compared": 2}
    assert [c["outcome"] for c in r["comparisons"]] == ["agrees", "agrees", "disagrees", "not_assessed", "not_assessed"]
    assert r["effects"] == 7 and r["effects_compared"] == 3
    assert r["by_score_size"]["clumped"] == {"agreeing": 2, "n": 3}
    assert [e["rsid"] for e in r["effects_against_every_score"]] == ["rs3"]


def test_a_ratio_score_is_read_around_one_and_scores_are_grouped_by_size(tmp_path: Path) -> None:
    module = _module(tmp_path, [_row("rs1", 100, "A", ["G"], "A", -0.2)])
    # OR 0.8 for A: lower, as the module says. Read as a beta it would be positive and disagree.
    _score(tmp_path, "PGS1", [{"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "A",
                               "other_allele": "G", "effect_weight": 0.8}])
    _score(tmp_path, "PGS2", [{"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "A",
                               "other_allele": "G", "effect_weight": 0.001}])
    scores = _scores([("PGS1", EFO, "Odds Ratio over expected risk", 77),
                      ("PGS2", EFO, "beta", CLUMPED_MAX_VARIANTS + 1)])
    r = pgs_direction_check(module, scores=scores, fetch=_fetch(tmp_path)).as_dict()
    assert (r["agreeing"], r["disagreeing"]) == (1, 1)
    assert r["by_score_size"] == {"clumped": {"agreeing": 1, "n": 1}, "genome-wide": {"agreeing": 0, "n": 1}}
    assert r["effects_mixed"] == 1 and r["effects_against_every_score"] == []


def test_a_score_without_positions_is_matched_by_rsid_and_a_missing_file_is_not_assessed(tmp_path: Path) -> None:
    module = _module(tmp_path, [_row("rs1", 100, "A", ["G"], "A", 0.2)])
    _score(tmp_path, "PGS1", [{"hm_rsID": "rs1", "hm_chr": None, "hm_pos": None, "effect_allele": "G",
                               "other_allele": "A", "effect_weight": -0.3}])
    scores = _scores([("PGS1", EFO, "NR", 10), ("PGS9", EFO, "beta", 10)])
    r = pgs_direction_check(module, scores=scores, fetch=_fetch(tmp_path)).as_dict()
    assert (r["n"], r["agreeing"]) == (1, 1)
    assert r["not_assessed"] == {"score: not in our processed catalog": 1}


def test_rows_that_cannot_give_a_sign_are_counted_and_a_contested_effect_is_not_compared() -> None:
    lead = pl.DataFrame([
        _row("rs1", 100, "A", ["G"], "A", 0.2), _row("rs1", 100, "A", ["G"], "A", -0.2, genotype=("A", "G")),
        _row("rs2", 200, "A", ["G"], "A", 0.2, efo=""), _row("rs3", 300, "A", ["G"], "", 0.2),
        _row("rs4", 400, "A", ["G"], "A", 0.2, measure="NR"), _row("rs5", 500, "A", ["G"], "A", 1.0, measure="OR"),
        _row("rs6", 600, "A", ["G"], "A", None),
    ], schema_overrides={"start": pl.UInt32, "effect_size": pl.Float64})
    effects, skipped = module_effects(lead)
    assert effects == []
    assert skipped == {"contested within the module": 1, "no trait EFO id": 1, "no effect allele": 1,
                       "effect measure not usable for a sign": 1, "effect size at no effect": 1,
                       "no effect size": 1}


def test_a_module_without_a_weights_table_is_not_assessed(tmp_path: Path) -> None:
    r = pgs_direction_check(tmp_path, scores=_scores([]), fetch=_fetch(tmp_path)).as_dict()
    assert r["n"] == 0 and r["not_assessed"] == {"not a weights-led module": 1}


@pytest.mark.parametrize(("weight_type", "ratio"), [
    ("Odds Ratio over expected risk", True), ("OR", True), ("hazard ratio", True),
    ("log(OR)", False), ("ln(OR)", False), ("beta", False), ("NR", False), (None, False),
    ("log(OR) for the effect allele", False), ("Inverse-variance weighting", False), ("weights.HC328", False),
])
def test_which_weight_types_are_ratios(weight_type, ratio: bool) -> None:
    assert weight_is_ratio(weight_type) is ratio


def test_a_score_is_oriented_by_its_curated_direction_and_an_uncurated_one_is_not_counted(tmp_path: Path) -> None:
    """The model reviewer, 2026-12-15: wellbeing scores coded less_happy read as disagreements on the raw sign."""
    module = _module(tmp_path, [_row("rs1", 100, "A", ["G"], "A", 0.2)])
    for pgs in ("PGS1", "PGS2", "PGS3"):
        _score(tmp_path, pgs, [{"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "A",
                                "other_allele": "G", "effect_weight": -0.01}])
    scores = _scores([("PGS1", EFO, "beta", 50, "resolved", "decreases"),     # less of the trait: A up, agrees
                      ("PGS2", EFO, "beta", 50, "in_review", "decreases"),
                      ("PGS3", EFO, "beta", 50, None, None)])
    r = pgs_direction_check(module, scores=scores, fetch=_fetch(tmp_path)).as_dict()
    assert (r["n"], r["agreeing"]) == (1, 1)
    assert r["not_assessed"] == {"comparison: score direction not resolved in just-prs curation (in_review)": 1,
                                 "comparison: score direction not resolved in just-prs curation (not curated)": 1}
    assert [(c["pgs_id"], c["raw_sign"], c.get("oriented_sign")) for c in r["comparisons"]] == \
        [("PGS1", -1, 1), ("PGS2", -1, None), ("PGS3", -1, None)]


def test_a_score_naming_the_module_allele_without_its_pair_is_not_read_at_a_multi_allelic_site(tmp_path: Path) -> None:
    module = _module(tmp_path, [_row("rs1", 100, "T", ["C", "G"], "C", 0.2)])
    _score(tmp_path, "PGS1", [{"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "C",
                               "other_allele": None, "effect_weight": 0.3}])
    r = pgs_direction_check(module, scores=_scores([("PGS1", EFO, "beta", 50)]), fetch=_fetch(tmp_path)).as_dict()
    assert r["n"] == 0
    assert r["not_assessed"]["comparison: score names no other allele at a multi-allelic site"] == 1


def test_a_single_answer_category_score_is_related_never_counted(tmp_path: Path) -> None:
    """The model reviewer, Skin 0.3.1: "get very tanned" against every other answer is not the module's pooled
    contrast; its rows stay listed, on whichever side they fall, outside the agreement count."""
    module = _module(tmp_path, [_row("rs1", 100, "C", ["T"], "T", 0.4)])
    for pgs, weight in (("PGS1", -0.46), ("PGS2", 0.5), ("PGS3", 0.1)):
        _score(tmp_path, pgs, [{"hm_rsID": "rs1", "hm_chr": "1", "hm_pos": 100, "effect_allele": "T",
                                "other_allele": "C", "effect_weight": weight}])
    scores = _scores([("PGS1", EFO, "NR", 50), ("PGS2", EFO, "NR", 50), ("PGS3", EFO, "beta", 50)]).with_columns(
        name=pl.when(pl.col("pgs_id") == "PGS1").then(pl.lit("GBE_BIN_FC10001727")).otherwise(pl.col("name")),
        higher_percentile_means=pl.when(pl.col("pgs_id") == "PGS2")
        .then(pl.lit('higher score = more likelihood of answering "never tan, only burn"'))
        .otherwise(pl.col("higher_percentile_means")))
    r = pgs_direction_check(module, scores=scores, fetch=_fetch(tmp_path)).as_dict()
    assert (r["n"], r["agreeing"], r["disagreeing"]) == (1, 1, 0)
    assert r["related"] == {"same_side": 1, "other_side": 1}
    assert [(c["pgs_id"], c["outcome"]) for c in r["comparisons"]] == [("PGS1", "related"), ("PGS2", "related"),
                                                                       ("PGS3", "agrees")]
