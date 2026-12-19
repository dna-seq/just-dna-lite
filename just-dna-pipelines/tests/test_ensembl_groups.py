"""The Ensembl join adds the split release's column groups, not only rsIDs (RM5, enricher RM437).

A group joins the core on `(chrom, row_idx)`. The offline tests build a core and its groups in a
temporary directory; the cache test runs the real join on the enricher's attested snapshot and
skips, with the reason, where a group is not pulled at the core's release.
"""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb
import polars as pl
import pytest

from just_dna_pipelines.runtime import load_env

load_env()

from just_dna_pipelines.annotation import duckdb_assets, logic
from just_dna_pipelines.annotation.configs import (
    ENSEMBL_DEFAULT_GROUPS,
    TEMP_DIR_VARIABLES,
    AnnotationConfig,
    DuckDBConfig,
)
from just_dna_pipelines.annotation.logic import (
    ENSEMBL_ROW_KEY,
    SAMPLE_ROW,
    annotate_vcf_with_duckdb,
    annotate_vcf_with_ensembl,
    ensembl_group_dirs,
    join_ensembl_groups,
    merge_matches_per_sample_row,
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


def _run(engine: str, sample_path: Path, out: Path, duckdb_config: DuckDBConfig | None = None) -> tuple[Path, dict]:
    config = AnnotationConfig(vcf_path=str(sample_path), output_path=str(out), duckdb_config=duckdb_config)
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
    """chr22's first core rows, written as a normalized parquet, through the real asset logic
    (`user_annotated_vcf` is the Polars engine; both Ensembl jobs run the DuckDB one)."""
    chrom_rows = pl.scan_parquet(CACHE / "data" / "homo_sapiens-chr22.parquet")
    with_two_ids = (  # alleles the release lists under more than one dbSNP id, one row of each
        chrom_rows.filter(pl.len().over("start", "ref", "alt") > 1)
        .unique(["start", "ref", "alt"], keep="first", maintain_order=True).head(500)
    )
    core = pl.concat([chrom_rows.head(20_000), with_two_ids]).collect()
    sample_path = tmp_path / "user_vcf_normalized.parquet"
    core.select("chrom", "start", "ref", "alt").with_columns(
        pl.lit(None, dtype=pl.String).alias("id"),
    ).write_parquet(sample_path)
    out_path, metadata = _run(engine, sample_path, tmp_path / "out.parquet")
    out = pl.read_parquet(out_path)

    assert ENSEMBL_ROW_KEY not in out.columns and SAMPLE_ROW not in out.columns
    assert metadata["ensembl_groups_joined"].value == ", ".join(READY)
    # One output row per sample row (issue 40), in the sample's order.
    assert out.height == core.height
    assert out.select("start", "ref", "alt").equals(core.select("start", "ref", "alt"))

    # Ground truth, computed here: every chr22 core row with the sample's alleles, each group's
    # columns on it by row_idx, then merged per allele (texts: sorted distinct joined by ";";
    # numbers: max), the rule both engines apply when an allele carries several dbSNP ids.
    key = ["start", "ref", "alt"]
    matched = pl.scan_parquet(CACHE / "data" / "homo_sapiens-chr22.parquet").join(
        core.lazy().select(key).unique(), on=key, how="semi").collect()
    assert matched.group_by(key).len()["len"].max() > 1, "the slice should hold an allele with two ids"
    for group, group_dir in READY.items():
        truth = pl.scan_parquet(group_dir / "homo_sapiens-chr22.parquet").drop("chrom").collect()
        value_columns = [c for c in truth.columns if c != ENSEMBL_ROW_KEY]
        assert set(value_columns) <= set(out.columns), group
        joined = matched.select(*key, ENSEMBL_ROW_KEY).join(truth, on=ENSEMBL_ROW_KEY, how="left")
        merged = joined.group_by(key).agg([
            (pl.when(pl.col(c).is_not_null().any()).then(pl.col(c).drop_nulls().unique().sort().str.join(";"))
             if joined.schema[c] == pl.String else pl.col(c).max()).alias(c)
            for c in value_columns
        ])
        expected = core.select(key).join(merged, on=key, how="left", maintain_order="left")
        got = out.select(*key, *value_columns)
        assert got.equals(expected.select(got.columns)), group


#: A DuckDB cap under which the join below must spill: checked in the test itself, which runs it once
#: with no room to spill and expects DuckDB to give up.
TIGHT_CAP = "64MB"


@pytest.mark.skipif(not READY, reason=f"no Ensembl group pulled at the core's release in {CACHE}: {MISSING}")
def test_the_duckdb_join_under_a_tight_cap_spills_beside_its_output_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The join made to spill gives the rows the uncapped join gives; its spill folder sits beside
    the output (never the system temp folder, RAM on many desktops) and is gone afterwards."""
    for name in TEMP_DIR_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    core = pl.scan_parquet(CACHE / "data" / "homo_sapiens-chr22.parquet").head(20_000).collect()
    sample_path = tmp_path / "user_vcf_normalized.parquet"
    core.select("chrom", "start", "ref", "alt").with_columns(pl.lit(None, dtype=pl.String).alias("id")).write_parquet(sample_path)
    tight = DuckDBConfig(memory_limit=TIGHT_CAP, threads=1)
    for run in ("uncapped", "no_room", "capped"):
        (tmp_path / run).mkdir()
    uncapped_path, _ = _run("duckdb", sample_path, tmp_path / "uncapped" / "out.parquet")

    # The cap does force a spill: with no room for one, DuckDB gives up.
    configure = duckdb_assets.configure_duckdb_for_memory_efficiency

    def configure_with_no_spill_room(con, config=None, logger=None, spill_beside=None) -> str:
        spill = configure(con, config, logger, spill_beside)
        con.execute("SET max_temp_directory_size='0KiB'")
        return spill

    with monkeypatch.context() as patch:
        patch.setattr(duckdb_assets, "configure_duckdb_for_memory_efficiency", configure_with_no_spill_room)
        with pytest.raises(duckdb.OutOfMemoryException):
            _run("duckdb", sample_path, tmp_path / "no_room" / "out.parquet", tight)

    spills: list[Path] = []
    remove = logic.remove_duckdb_temp_dir

    def remove_and_record(temp_dir: str, configured: str | None = None) -> None:
        spills.append(Path(temp_dir))
        remove(temp_dir, configured)

    monkeypatch.setattr(logic, "remove_duckdb_temp_dir", remove_and_record)
    capped_dir = tmp_path / "capped"
    capped_path, _ = _run("duckdb", sample_path, capped_dir / "out.parquet", tight)

    assert pl.read_parquet(capped_path).equals(pl.read_parquet(uncapped_path))
    [spill] = spills
    assert spill.parent == capped_dir and spill.name.startswith(".duckdb_spill_")
    assert not spill.exists()
    assert sorted(path.name for path in capped_dir.iterdir()) == ["out.duckdb", "out.parquet"]  # the catalog, the result


def test_one_row_per_sample_row_with_every_id_and_value_kept() -> None:
    """Issue 40: an allele with two dbSNP ids came out as two rows. A site the sample lists twice
    stays two rows: the merge is by sample row, never by site."""
    joined = pl.DataFrame({
        SAMPLE_ROW: [0, 0, 1, 2, 2],
        "chrom": ["12", "12", "1", "1", "1"], "start": [121630066, 121630066, 5, 7, 7],
        "genotype": ["C/C", "C/C", "A/G", "T/T", "T/T"],
        "id": ["rs6486789", "rs2136879841", None, "rs9", "rs9"],
        "phenotypes": ["trait A", None, None, "x", "x"],
        "af_gnomad_genomes": [0.25, 0.5, None, 0.1, 0.1],
    }, schema_overrides={SAMPLE_ROW: pl.UInt32})
    sample_columns = [SAMPLE_ROW, "chrom", "start", "genotype"]

    out = merge_matches_per_sample_row(joined.lazy(), sample_columns).collect()

    assert out.height == joined[SAMPLE_ROW].n_unique()
    assert out["id"].to_list() == ["rs2136879841;rs6486789", None, "rs9"]
    assert out["phenotypes"].to_list() == ["trait A", None, "x"]
    assert out["af_gnomad_genomes"].to_list() == [0.5, None, 0.1]
    assert out.columns == [c for c in joined.columns if c != SAMPLE_ROW]

    twice = pl.DataFrame({SAMPLE_ROW: [0, 1], "chrom": ["1", "1"], "start": [5, 5], "id": ["rs1", "rs1"]},
                         schema_overrides={SAMPLE_ROW: pl.UInt32})
    assert merge_matches_per_sample_row(twice.lazy(), [SAMPLE_ROW, "chrom", "start"]).collect().height == 2
