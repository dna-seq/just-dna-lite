"""The sample's inferred ancestry and how a report row's studies relate to it (Anton, 2026-12-14)."""

import json
import re
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation.report_logic import (
    _build_variant,
    _evidence_summary,
    apply_ancestry_match,
    report_environment,
)
from just_dna_pipelines.sample_ancestry import (
    MIN_ANCESTRY_CONFIDENCE,
    NORMALIZED_PARQUET_NAME,
    SAMPLE_ANCESTRY_FILENAME,
    ancestry_match,
    sample_ancestry,
    usable_superpopulation,
)


def _sample(tmp_path: Path) -> Path:
    pl.DataFrame({"chrom": ["1"], "start": [100], "end": [101], "ref": ["A"], "alt": ["G"],
                  "genotype": [["A", "G"]]}).write_parquet(tmp_path / NORMALIZED_PARQUET_NAME)
    return tmp_path


def test_the_inference_runs_once_per_normalized_file_and_reads_pos(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fake(lf: pl.LazyFrame) -> dict:
        calls.append(lf.collect_schema().names())
        return {"superpopulation": "EUR", "confidence": 0.97, "fine_population": "CEU", "fine_confidence": 0.7}

    sample = _sample(tmp_path)
    first = sample_ancestry(sample, fake)
    second = sample_ancestry(sample, fake)
    assert first == second and len(calls) == 1
    assert "pos" in calls[0] and "start" not in calls[0] and "end" not in calls[0]
    assert json.loads((sample / SAMPLE_ANCESTRY_FILENAME).read_text())["superpopulation"] == "EUR"
    # A new normalized file is inferred again.
    pl.DataFrame({"chrom": ["1", "2"], "start": [100, 5], "end": [101, 6], "ref": ["A", "C"], "alt": ["G", "T"],
                  "genotype": [["A", "G"], ["C", "T"]]}).write_parquet(sample / NORMALIZED_PARQUET_NAME)
    sample_ancestry(sample, fake)
    assert len(calls) == 2


def test_an_inconclusive_inference_is_cached_as_none(tmp_path: Path) -> None:
    calls = []
    sample = _sample(tmp_path)
    record = sample_ancestry(sample, lambda lf: calls.append(1))
    assert record["superpopulation"] is None and usable_superpopulation(record) is None
    sample_ancestry(sample, lambda lf: calls.append(1))
    assert len(calls) == 1


def test_no_normalized_file_means_no_record(tmp_path: Path) -> None:
    assert sample_ancestry(tmp_path, lambda lf: {"superpopulation": "EUR", "confidence": 1.0}) is None


@pytest.mark.parametrize(("record", "code"), [
    ({"superpopulation": "eur", "confidence": 1.0}, "EUR"),
    ({"superpopulation": "EUR", "confidence": MIN_ANCESTRY_CONFIDENCE - 0.01}, None),
    ({"superpopulation": "UNKNOWN", "confidence": 1.0}, None),
    (None, None),
])
def test_only_a_confident_superpopulation_is_matched(record, code) -> None:
    assert usable_superpopulation(record) == code


@pytest.mark.parametrize(("studies", "superpop", "state"), [
    ([{"pmid": "1", "ancestry": ["EUR"]}, {"pmid": "2", "ancestry": ["EAS"]}], "EUR", "included"),
    ([{"pmid": "1", "ancestry": ["EAS"]}], "EUR", "not_included"),
    ([{"pmid": "1", "ancestry": ["EAS"]}, {"pmid": "2", "ancestry": [], "population": "x"}], "EUR", "no_match_coded"),
    ([{"pmid": "1", "ancestry": ["EUR"]}, {"pmid": "2", "ancestry": []}], "EUR", "included"),
    ([{"pmid": "1", "ancestry": [], "population": "European"}], "EUR", "unknown"),
    ([{"pmid": "1", "ancestry": ["EUR"]}], None, "unknown"),
], ids=["included", "not-included", "no-match-coded", "included-partial", "text-only", "no-sample-ancestry"])
def test_a_row_relates_to_the_sample_ancestry_without_guessing(studies, superpop, state) -> None:
    """The model reviewer: with coded and uncoded studies and no match, the answer is 'no match among coded
    studies', never a flat 'not your ancestry'; text-only populations are never matched."""
    assert ancestry_match(_evidence_summary(studies), superpop) == state


def test_the_report_marks_each_row_and_counts_read_rows(tmp_path: Path) -> None:
    def row(rsid: str, ancestry: list[str]) -> dict:
        return _build_variant({"rsid": rsid, "gene": "G", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                               "state": "significant", "phenotype": f"{rsid} result"},
                              {rsid: [{"pmid": "1", "population": "", "conclusion": "", "study_design": "",
                                       "ancestry": ancestry}]})
    rows = [row("rs1", ["EUR"]), row("rs2", ["EAS"]), row("rs3", [])]
    inferred = row("rs4", ["EUR"])
    inferred["restored"] = True
    counts = apply_ancestry_match([*rows, inferred], "EUR")
    assert counts == {"included": 1, "not_included": 1, "no_match_coded": 0, "text_only": 0, "no_population": 1,
                      "not_inferred": 0, "assessable": 2, "read": 3}
    module = {"module_name": "m", "display_name": "M", "variants": [*rows, inferred],
              "summary": {"total_variants": 4, "directional": False, "weighted": False, "total_positive": 0,
                          "total_negative": 0, "total_weight": 0.0, "total_restored": 1, "ancestry_counts": counts}}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[module],
        sample_ancestry={"superpopulation": "EUR", "confidence": 1.0}, sample_superpopulation="EUR",
        sample_ancestry_words="European")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "Of the 2 results read from your file whose studies carry ancestry codes, 1 includes your ancestry, European (EUR)" in text
    assert "For 1, no population is given." in text
    assert "confidence 100%" in text and "Whether a result applies to you is a separate question" in text
    assert "✓ studies include your ancestry (EUR)" in text and "⚠ no study in your ancestry (EUR)" in text
    assert "? ancestry match unknown" in text


def _render_counts(rows: list[dict], counts: dict) -> str:
    module = {"module_name": "m", "display_name": "M", "variants": rows,
              "summary": {"total_variants": len(rows), "directional": False, "weighted": False, "total_positive": 0,
                          "total_negative": 0, "total_weight": 0.0, "total_restored": 0, "ancestry_counts": counts}}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[module],
        sample_ancestry={"superpopulation": "EUR", "confidence": 1.0}, sample_superpopulation="EUR",
        sample_ancestry_words="European")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_a_section_whose_studies_name_populations_only_in_words_says_so() -> None:
    """The model reviewer on coronary 1.1.3: "no study names its ancestry" while the details named populations."""
    rows = [_build_variant({"rsid": f"rs{i}", "gene": "G", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                            "state": "significant"},
                           {f"rs{i}": [{"pmid": "1", "population": "European; Asian", "conclusion": "",
                                        "study_design": "", "ancestry": []}]}) for i in range(2)]
    counts = apply_ancestry_match(rows, "EUR")
    assert (counts["text_only"], counts["assessable"], counts["read"]) == (2, 0, 2)
    text = _render_counts(rows, counts)
    assert "Study populations are described in the details, but no ancestry codes are available" in text
    assert "no study names its ancestry" not in text.lower()


def test_cache_saves_panel_with_fine_match(monkeypatch, tmp_path) -> None:
    from types import SimpleNamespace
    from just_dna_pipelines import sample_ancestry as module

    result = SimpleNamespace(superpopulation="EUR", confidence=.97, fine_population="CEU",
                             fine_confidence=.75, fine_panel="hgdp_1kg")
    monkeypatch.setattr(module, "PRSCatalog", lambda **kwargs: SimpleNamespace(infer_sample_ancestry=lambda **kw: result))
    pl.DataFrame({"start": [1]}).write_parquet(tmp_path / NORMALIZED_PARQUET_NAME)
    record = sample_ancestry(tmp_path)
    assert record["fine_panel"] == "hgdp_1kg"
    assert json.loads((tmp_path / SAMPLE_ANCESTRY_FILENAME).read_text())["fine_confidence"] == .75
