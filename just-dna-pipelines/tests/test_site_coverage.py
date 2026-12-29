"""Why a module position has no row in a run's output (`restoration.site_coverage`, RM14 item 6).

Each position of the synthetic module below is built to fall to exactly one rule, so the expected
count of every reason is one and the counts must add up to the positions not read.
"""

from __future__ import annotations

import polars as pl
import pytest
from just_prs.prs import GenotypeInputMode

from just_dna_pipelines.annotation.restoration import (
    COVERAGE_REASONS,
    EVIDENCE_CALLED,
    EVIDENCE_COLUMN,
    EVIDENCE_RESTORED,
    CallsetScope,
    RestorationContext,
    build_restoration_context,
    site_coverage,
)

# position -> the reason it should be counted under ("read" for a position with a row)
DESIGN: dict[int, str] = {
    1000: "read",                # called, authored genotype
    2000: "other_genotype",      # called, a genotype the module does not author
    3000: "quality_filtered",    # emitted, dropped by the quality filter
    4000: "no_reference_row",    # not called, module authors no hom-ref row
    4500: "large_change",        # not called, the hom-ref row says a large deletion is absent
    5000: "ambiguous_position",  # not called, hom-ref row on an expansion member
    6000: "hard_region",         # not called, hom-ref row inside the mask
    50000: "no_nearby_call",     # not called, hom-ref row 43 kb from the nearest call
    7500: "read",                # not called, hom-ref row restored (nearest call 500 bp away)
}
CALLED = [1000, 2000, 7000]


def _lead() -> pl.LazyFrame:
    rows = [
        (1000, ["A", "G"], 1), (1000, ["A", "A"], 1),
        (2000, ["A", "G"], 1), (2000, ["A", "A"], 1),
        (3000, ["A", "A"], 1),
        (4000, ["A", "G"], 1), (4000, ["G", "G"], 1),
        (4500, ["A", "A"], 1), (4500, ["<DEL:926>", "A"], 1),
        (5000, ["A", "A"], 2),
        (6000, ["A", "A"], 1),
        (50000, ["A", "A"], 1),
        (7500, ["A", "A"], 1),
    ]
    return pl.DataFrame(
        {
            "chrom": ["1"] * len(rows),
            "start": [r[0] for r in rows],
            "ref": ["A"] * len(rows),
            "genotype": [r[1] for r in rows],
            "module": ["m"] * len(rows),
            "locus_count": [r[2] for r in rows],
        },
        schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "genotype": pl.List(pl.String),
                "module": pl.String, "locus_count": pl.UInt32},
    ).lazy()


def _output() -> pl.LazyFrame:
    """The written parquet: every called row (unmatched ones with a null module) plus the restored row."""
    return pl.DataFrame(
        {"chrom": ["1"] * 4, "start": [1000, 2000, 7000, 7500], "module": ["m", None, None, "m"],
         EVIDENCE_COLUMN: [EVIDENCE_CALLED, EVIDENCE_CALLED, EVIDENCE_CALLED, EVIDENCE_RESTORED]},
        schema={"chrom": pl.String, "start": pl.UInt32, "module": pl.String, EVIDENCE_COLUMN: pl.String},
    ).lazy()


def _sites(positions: list[int]) -> pl.DataFrame:
    return pl.DataFrame({"chrom": ["1"] * len(positions), "start": positions},
                        schema={"chrom": pl.String, "start": pl.UInt32})


def _context(mode: GenotypeInputMode = GenotypeInputMode.VARIANT_ONLY) -> RestorationContext:
    return RestorationContext(
        called_sites=_sites(CALLED),
        mode=mode,
        scope=CallsetScope.WGS,
        scope_reason="test",
        max_flank_bp=10_000,
        hard_regions=pl.DataFrame({"chrom": ["1"], "region_start": [5900], "region_end": [6100]}),
        hard_regions_reason="test mask",
        filtered_out_sites=_sites([3000]),
    )


def test_each_position_falls_to_its_one_rule() -> None:
    coverage = site_coverage(_lead(), _output(), _context())
    assert coverage is not None
    assert coverage["sites"] == len(DESIGN)
    assert coverage["read"] == sum(1 for r in DESIGN.values() if r == "read")
    expected = {reason: sum(1 for r in DESIGN.values() if r == reason) for reason in COVERAGE_REASONS}
    assert {k: coverage[k] for k in COVERAGE_REASONS} == expected
    assert sum(coverage[k] for k in COVERAGE_REASONS) == coverage["sites"] - coverage["read"]


def test_called_counts_module_positions_with_a_passing_call_never_an_inferred_one() -> None:
    coverage = site_coverage(_lead(), _output(), _context())
    called_module_sites = set(CALLED) & set(DESIGN)
    assert coverage["called"] == len(called_module_sites) == 2
    # 7500 is read (restored) but not called; 7000 is called but not a module position.
    assert coverage["read"] + coverage["other_genotype"] - coverage["called"] == 1


def test_without_an_evidence_column_every_matched_row_counts_as_called() -> None:
    coverage = site_coverage(_lead(), _output().drop(EVIDENCE_COLUMN), _context())
    assert coverage["called"] == coverage["read"] + coverage["other_genotype"]


def test_a_callset_that_cannot_restore_counts_every_absent_position_under_one_reason() -> None:
    coverage = site_coverage(_lead(), _output(), _context(GenotypeInputMode.ALL_SITES))
    absent = [p for p, r in DESIGN.items() if r not in ("read", "other_genotype", "quality_filtered")]
    # 7500 was restored in `_output`, which an all-sites callset would not do; it still has a row.
    assert coverage["restoration_off"] == len(absent)
    assert coverage["other_genotype"] == coverage["quality_filtered"] == 1
    assert coverage["unexplained"] == 0


def test_without_a_context_the_rest_is_unexplained_not_dropped() -> None:
    coverage = site_coverage(_lead(), _output(), None)
    assert coverage["unexplained"] == coverage["sites"] - coverage["read"] == 7
    assert "called" not in coverage  # without the callset's calls a calls count would understate


@pytest.mark.parametrize("drop", [["chrom"], ["start"]])
def test_a_lead_table_without_coordinates_has_no_count(drop: list[str]) -> None:
    assert site_coverage(_lead().drop(drop), _output(), _context()) is None


def test_a_lead_table_with_null_coordinates_has_no_count() -> None:
    lead = _lead().with_columns(pl.lit(None, dtype=pl.String).alias("chrom"))
    assert site_coverage(lead, _output(), _context()) is None


@pytest.mark.parametrize("with_context", [True, False])
def test_each_unread_position_is_written_with_its_own_reason(tmp_path, with_context) -> None:
    """The per-position record a comparison reads (MULTI_SAMPLE_REPORT blocker 3): every position not read, once,
    with the reason its count was given; nothing read is in it."""
    path = tmp_path / "m_unread_sites.parquet"
    coverage = site_coverage(_lead(), _output(), _context() if with_context else None, reasons_path=path)
    written = pl.read_parquet(path)
    assert written.height == written.select("chrom", "start").unique().height == coverage["sites"] - coverage["read"]
    by_reason = dict(written.group_by("reason").len().iter_rows())
    assert by_reason == {k: coverage[k] for k in COVERAGE_REASONS if coverage[k]}
    if with_context:
        assert {(s, r) for s, r in written.select("start", "reason").iter_rows()} == {
            (p, r) for p, r in DESIGN.items() if r != "read"}


def test_a_quality_filtered_position_carries_the_dropped_records_numbers(tmp_path) -> None:
    """What was set aside is shown with the caller's own numbers (Anton, 2026-12-24); the surest record where a
    position had two, and nothing on a position unread for another reason."""
    dropped = pl.DataFrame(
        {"chrom": ["1", "1", "1"], "start": [3000, 3000, 6000], "ref": ["A", "A", "A"], "alt": ["G", "T", "C"],
         "qual": [12.4, 3.0, 9.0], "filter": ["PASS", "LowQual", "PASS"], "GT": ["0/1", "0/1", "0/1"],
         "GQ": [12, 3, 9], "DP": [33, 4, 20], "AD": [[25, 8], [3, 1], [15, 5]]},
        schema_overrides={"start": pl.UInt32, "GQ": pl.Int32, "DP": pl.Int32, "AD": pl.List(pl.Int32)},
    ).lazy()
    path = tmp_path / "m_unread_sites.parquet"
    plain = tmp_path / "plain_unread_sites.parquet"
    coverage = site_coverage(_lead(), _output(), _context(), reasons_path=path, dropped_calls=dropped)
    assert coverage == site_coverage(_lead(), _output(), _context(), reasons_path=plain)   # counts do not move
    written = pl.read_parquet(path)
    assert written.select("chrom", "start", "reason").equals(pl.read_parquet(plain))        # nor do the reasons
    [row] = written.filter(pl.col("reason") == "quality_filtered").to_dicts()
    assert (row["start"], row["dropped_alt"], row["dropped_qual"], row["dropped_filter"], row["dropped_GQ"],
            row["dropped_DP"], row["dropped_AD"]) == (3000, "G", 12.4, "PASS", 12, 33, [25, 8])
    # 6000 has a dropped record in the frame, but was unread for another reason: its numbers are not shown.
    others = written.filter(pl.col("reason") != "quality_filtered")
    assert 6000 in others["start"].to_list()
    assert others.select(pl.col("^dropped_.*$").is_null().all()).row(0) == (True,) * 8


def test_only_the_set_aside_positions_of_the_module_are_read_from_the_dropped_records() -> None:
    """A genome's dropped records run to millions; one module needs a handful (the review, 2026-12-24)."""
    from just_dna_pipelines.annotation.restoration import _dropped_call_columns

    many = pl.DataFrame({"chrom": ["1"] * 5000, "start": list(range(5000)), "qual": [1.0] * 5000},
                        schema_overrides={"start": pl.UInt32}).lazy()
    found = _dropped_call_columns(many, _sites([3000, 4000, 999_999]))
    assert sorted(found["start"].to_list()) == [3000, 4000]
    assert found.columns == ["chrom", "start", "dropped_qual"]
    assert _dropped_call_columns(many, _sites([])).height == 0


def _one_place(records: list[tuple[str, list[str]]]) -> dict[str, int]:
    """Coverage of one module position (1:100 A>G) in a file holding ``records`` (GT text, genotype) there."""
    vcf = pl.DataFrame(
        {"chrom": ["1"] * len(records), "start": [100] * len(records), "ref": ["A"] * len(records),
         "alt": ["G|T"] * len(records), "GT": [g for g, _ in records], "genotype": [a for _, a in records]},
        schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String,
                "genotype": pl.List(pl.String)}).lazy()
    lead = _lead().filter(pl.col("start") == 1000).with_columns(pl.lit(100, dtype=pl.UInt32).alias("start"))
    output = vcf.with_columns(pl.lit(None, dtype=pl.String).alias("module"))
    coverage = site_coverage(lead, output, build_restoration_context(vcf, 10_000))
    assert coverage is not None
    return coverage


@pytest.mark.parametrize("records, reason, called", [
    ([("./.", [])], "no_reading", 0),
    ([(".", [])], "no_reading", 0),
    ([(".|1", ["G"])], "no_reading", 0),
    ([("1/2", ["G", "T"])], "other_genotype", 1),
    ([("2", ["T"])], "other_genotype", 1),                       # one copy, as on a man's X: complete
    ([("./.", []), ("1/2", ["G", "T"])], "other_genotype", 1),   # another record there does read it
])
def test_an_empty_or_half_empty_genotype_is_no_reading(records, reason, called) -> None:
    coverage = _one_place(records)
    assert {k: v for k in COVERAGE_REASONS if (v := coverage[k])} == {reason: 1}
    assert coverage["called"] == called
