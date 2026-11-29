"""The Ensembl join adds the split release's column groups, not only rsIDs (RM5, enricher RM437).

A group joins the core on `(chrom, row_idx)`. The offline tests build a core and its groups in a
temporary directory; the cache test runs the real join on the enricher's attested snapshot and
skips, with the reason, where a group is not pulled at the core's release.
"""

from __future__ import annotations

import logging
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.runtime import load_env

load_env()

from just_dna_pipelines.annotation.configs import ENSEMBL_DEFAULT_GROUPS, AnnotationConfig
from just_dna_pipelines.annotation.logic import (
    ENSEMBL_ROW_KEY,
    annotate_vcf_with_duckdb,
    annotate_vcf_with_ensembl,
    ensembl_group_dirs,
    join_ensembl_groups,
)
from just_dna_pipelines.annotation.duckdb_assets import build_duckdb_from_parquet
from just_dna_pipelines.annotation.resources import get_default_ensembl_cache_dir

CORE = pl.DataFrame({
    "chrom": ["1", "1", "1", "2"],
    "start": [100, 200, 300, 100],
    "ref": ["A", "C", "G", "T"],
    "alt": ["G", "T", "A", "C"],
    "id": ["rs1", "rs2", "rs3", "rs4"],
    ENSEMBL_ROW_KEY: [0, 1, 2, 0],
}, schema_overrides={"start": pl.UInt32, ENSEMBL_ROW_KEY: pl.Int32})


def _write_group(root: Path, name: str, frame: pl.DataFrame) -> Path:
    group_dir = root / name
    group_dir.mkdir(parents=True)
    for (chrom,), part in frame.partition_by("chrom", as_dict=True).items():
        part.write_parquet(group_dir / f"homo_sapiens-chr{chrom}.parquet")
    return group_dir


def test_each_group_lands_on_its_core_row_and_a_silent_group_leaves_nulls(tmp_path: Path) -> None:
    clinical = pl.DataFrame({  # sparse: says nothing about chr1 row 1 or chr2 row 0
        "chrom": ["1", "1"], ENSEMBL_ROW_KEY: [0, 2], "clin_sig": ["pathogenic", "benign"],
    }, schema_overrides={ENSEMBL_ROW_KEY: pl.Int32})
    consequence = pl.DataFrame({
        "chrom": ["1", "1", "1", "2"], ENSEMBL_ROW_KEY: [0, 1, 2, 0],
        "consequence": ["missense_variant", "intron_variant", "synonymous_variant", "stop_gained"],
    }, schema_overrides={ENSEMBL_ROW_KEY: pl.Int32})
    dirs = {"clinical": _write_group(tmp_path, "clinical", clinical),
            "consequence": _write_group(tmp_path, "consequence", consequence)}
    sample = pl.DataFrame({
        "chrom": ["1", "1", "2", "1"], "start": [100, 200, 100, 999], "ref": ["A", "C", "T", "A"],
        "alt": ["G", "T", "C", "C"],
    }, schema_overrides={"start": pl.UInt32})
    matched = sample.lazy().join(CORE.lazy(), on=["chrom", "start", "ref", "alt"], how="left")

    out = join_ensembl_groups(matched, dirs, {"1", "2"}).collect().sort("chrom", "start")

    assert out.height == sample.height  # left joins never add or drop a sample row
    by_site = {(r["chrom"], r["start"]): r for r in out.iter_rows(named=True)}
    assert by_site[("1", 100)]["clin_sig"] == "pathogenic"
    assert by_site[("1", 100)]["consequence"] == "missense_variant"
    assert by_site[("1", 200)]["clin_sig"] is None and by_site[("1", 200)]["consequence"] == "intron_variant"
    # chr2 row 0 is not chr1 row 0: the key is (chrom, row_idx), never row_idx alone
    assert by_site[("2", 100)]["consequence"] == "stop_gained" and by_site[("2", 100)]["clin_sig"] is None
    # a site the core does not hold has no row_idx and gets nothing from any group
    assert by_site[("1", 999)]["consequence"] is None and by_site[("1", 999)]["clin_sig"] is None


def test_only_the_samples_chromosomes_are_read_and_a_clash_is_suffixed(tmp_path: Path) -> None:
    group = pl.DataFrame({
        "chrom": ["1", "2"], ENSEMBL_ROW_KEY: [0, 0], "impact": ["HIGH", "LOW"],
    }, schema_overrides={ENSEMBL_ROW_KEY: pl.Int32})
    dirs = {"consequence": _write_group(tmp_path, "consequence", group)}
    (dirs["consequence"] / "homo_sapiens-chr2.parquet").write_bytes(b"not a parquet")  # must not be read
    matched = pl.DataFrame({
        "chrom": ["1"], ENSEMBL_ROW_KEY: [0], "impact": ["from the VCF"],
    }, schema_overrides={ENSEMBL_ROW_KEY: pl.Int32}).lazy()

    out = join_ensembl_groups(matched, dirs, {"1"}).collect()

    assert out["impact"].to_list() == ["from the VCF"]
    assert out["impact_ensembl"].to_list() == ["HIGH"]


def test_a_group_never_pulled_is_left_out_with_the_enrichers_reason(tmp_path: Path) -> None:
    ready, missing = ensembl_group_dirs(tmp_path, ["clinical"])
    assert ready == {}
    assert set(missing) == {"clinical"} and missing["clinical"]


CACHE = get_default_ensembl_cache_dir()
READY, MISSING = ensembl_group_dirs(CACHE, list(ENSEMBL_DEFAULT_GROUPS)) if CACHE.is_dir() else ({}, {})


def _run(engine: str, sample_path: Path, out: Path) -> tuple[Path, dict]:
    config = AnnotationConfig(vcf_path=str(sample_path), output_path=str(out))
    logger = logging.getLogger(__name__)
    if engine == "polars":
        return annotate_vcf_with_ensembl(logger, sample_path, CACHE, config, "test", normalized_parquet=sample_path)
    catalog, _ = build_duckdb_from_parquet(CACHE, out.with_suffix(".duckdb"))
    return annotate_vcf_with_duckdb(
        logger, sample_path, catalog, config, "test", normalized_parquet=sample_path, ensembl_cache=CACHE,
    )


@pytest.mark.skipif(not READY, reason=f"no Ensembl group pulled at the core's release in {CACHE}: {MISSING}")
@pytest.mark.parametrize("engine", ["polars", "duckdb"])
def test_the_real_join_adds_each_ready_group_and_agrees_with_the_group_file(tmp_path: Path, engine: str) -> None:
    """chr21's first core rows, written as a normalized parquet, through the real asset logic
    (`user_annotated_vcf` is the Polars engine; both Ensembl jobs run the DuckDB one)."""
    core = pl.scan_parquet(CACHE / "data" / "homo_sapiens-chr21.parquet").head(20_000).collect()
    sample_path = tmp_path / "user_vcf_normalized.parquet"
    core.select("chrom", "start", "ref", "alt").with_columns(
        pl.lit(None, dtype=pl.String).alias("id"),
    ).write_parquet(sample_path)
    out_path, metadata = _run(engine, sample_path, tmp_path / "out.parquet")
    out = pl.read_parquet(out_path)

    assert ENSEMBL_ROW_KEY not in out.columns
    assert metadata["ensembl_groups_joined"].value == ", ".join(READY)
    # One output row per sample row whose core row_idx is unique: the groups add columns, not rows.
    assert out.height == core.height
    rows = set(core[ENSEMBL_ROW_KEY].to_list())
    for group, group_dir in READY.items():
        truth = (
            pl.scan_parquet(group_dir / "homo_sapiens-chr21.parquet")
            .filter(pl.col(ENSEMBL_ROW_KEY).is_in(rows)).collect()
        )
        value_columns = [c for c in truth.columns if c not in ("chrom", ENSEMBL_ROW_KEY)]
        assert set(value_columns) <= set(out.columns), group
        assert truth[ENSEMBL_ROW_KEY].n_unique() == truth.height, f"{group}: one row per core row"
        expected = core.select("start", "ref", "alt", ENSEMBL_ROW_KEY).join(
            truth, on=ENSEMBL_ROW_KEY, how="left").drop(ENSEMBL_ROW_KEY, "chrom")
        got = out.select("start", "ref", "alt", *value_columns)
        key = ["start", "ref", "alt"]
        assert got.sort(key).equals(expected.select(got.columns).sort(key)), group
