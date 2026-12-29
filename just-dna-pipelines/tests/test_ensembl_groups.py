"""The Ensembl join adds the split release's column groups, not only rsIDs (RM5, enricher RM437).

A group joins the core on `(chrom, row_idx)`. The offline tests build a core and its groups in a
temporary directory and run both jobs' logic on it, spellings and several alternatives included; the cache test runs the real join on the enricher's attested snapshot and
skips, with the reason, where a group is not pulled at the core's release.
"""

from __future__ import annotations

import logging
import random
from pathlib import Path

import duckdb
import polars as pl
import pytest

from just_dna_pipelines.runtime import load_env

load_env()

from just_dna_pipelines.annotation import duckdb_assets, ensembl_lookup, logic
from just_dna_pipelines.annotation.configs import (
    ENSEMBL_DEFAULT_GROUPS,
    TEMP_DIR_VARIABLES,
    AnnotationConfig,
    DuckDBConfig,
)
from just_dna_pipelines.annotation.logic import (
    ENSEMBL_ROW_KEY,
    annotate_vcf_with_duckdb,
    annotate_vcf_with_ensembl,
    ensembl_group_dirs,
)
from just_dna_pipelines.annotation.duckdb_assets import build_duckdb_from_parquet
from just_dna_pipelines.annotation.resources import get_default_ensembl_cache_dir

U32 = {"start": pl.UInt32, ENSEMBL_ROW_KEY: pl.UInt32}


def _snapshot(root: Path, core: list[tuple], groups: dict[str, pl.DataFrame], monkeypatch: pytest.MonkeyPatch) -> Path:
    """A made-up Ensembl list: *core* rows are (chrom, start, ref, alt, id, row_idx)."""
    frame = pl.DataFrame(core, orient="row", schema=["chrom", "start", "ref", "alt", "id", ENSEMBL_ROW_KEY], schema_overrides=U32)
    dirs = {}
    for name, table in {"data": frame, **groups}.items():
        dirs[name] = root / (name if name == "data" else f"groups/{name}")
        dirs[name].mkdir(parents=True)
        for (chrom,), part in table.partition_by("chrom", as_dict=True).items():
            part.write_parquet(dirs[name] / f"homo_sapiens-chr{chrom}.parquet")
    dirs.pop("data")
    monkeypatch.setattr(logic, "ensembl_group_dirs", lambda cache, names: (dirs, {}))
    return root


def _annotate(cache: Path, tmp_path: Path, rows: list[tuple], engine: str = "duckdb", **extra: list) -> list[dict]:
    """The sample's rows (chrom, start, ref, alt) as the job writes them."""
    sample = tmp_path / "user_vcf_normalized.parquet"
    pl.DataFrame(rows, orient="row", schema=["chrom", "start", "ref", "alt"], schema_overrides={"start": pl.UInt32}).with_columns(
        [pl.Series(name, values) for name, values in extra.items()]).write_parquet(sample)
    out, _ = _run(engine, sample, tmp_path / f"{engine}.parquet", cache=cache)
    assert sorted(p.name for p in tmp_path.glob(".*")) == []
    return pl.read_parquet(out).to_dicts()


@pytest.mark.parametrize("engine", ["folder", "duckdb"])
def test_each_group_lands_on_its_core_row_and_a_silent_group_leaves_nulls(tmp_path: Path, monkeypatch, engine: str) -> None:
    cache = _snapshot(tmp_path / "ensembl", [
        ("1", 100, "A", "G", "rs1", 0), ("1", 200, "C", "T", "rs2", 1), ("1", 300, "G", "A", "rs3", 2), ("2", 100, "T", "C", "rs4", 0),
    ], {
        "clinical": pl.DataFrame({"chrom": ["1", "1"], ENSEMBL_ROW_KEY: [0, 2], "clin_sig": ["pathogenic", "benign"]}),
        "consequence": pl.DataFrame({"chrom": ["1", "1", "1", "2"], ENSEMBL_ROW_KEY: [0, 1, 2, 0], "impact": ["HIGH", "LOW", "LOW", "HIGH"],
                                     "consequence": ["missense_variant", "intron_variant", "synonymous_variant", "stop_gained"]}),
    }, monkeypatch)
    rows = [("1", 100, "A", "G"), ("1", 200, "C", "T"), ("2", 100, "T", "C"), ("1", 999, "A", "C"), ("GL000008.2", 5, "A", "C")]
    out = _annotate(cache, tmp_path, rows, engine, impact=["from the VCF"] * 5)
    assert [(r["chrom"], r["start"], r["ref"], r["alt"]) for r in out] == rows  # never a row more or less, in order
    assert [r["consequence"] for r in out] == ["missense_variant", "intron_variant", "stop_gained", None, None]
    # chr2 row 0 is not chr1 row 0: the key is (chrom, row_idx), never row_idx alone
    assert [r["clin_sig"] for r in out] == ["pathogenic", None, None, None, None]
    # a column the sample already has is kept, Ensembl's beside it
    assert {r["impact"] for r in out} == {"from the VCF"} and [r["impact_ensembl"] for r in out] == ["HIGH", "LOW", "HIGH", None, None]


def test_a_change_is_found_however_it_is_spelled_and_another_is_not(tmp_path: Path, monkeypatch) -> None:
    """Ensembl writes a deletion with the whole repeat, a caller the short form (VEP comparison, 2026-12-29)."""
    core = [("1", 100, "ATTTTT", "ATTTT", "rs_one_t", 0), ("1", 100, "ATTTTT", "ATTT", "rs_two_t", 1),
            ("1", 100, "ATTTTT", "ATTTTTT", "rs_t_more", 2), ("1", 200, "TG", "TA", "rs_padded", 3), ("1", 300, "C", "CAG", "rs_ins", 4),
            ("1", 400, "TACATAC", "TACATAG", "rs_deep", 5)]
    cache = _snapshot(tmp_path / "ensembl", core, {}, monkeypatch)
    asked = {
        (100, "AT", "A"): "rs_one_t", (100, "ATT", "AT"): "rs_one_t", (100, "ATTTTT", "ATTTT"): "rs_one_t",
        (100, "ATT", "A"): "rs_two_t", (100, "A", "AT"): "rs_t_more", (201, "G", "A"): "rs_padded", (300, "CT", "CAGT"): "rs_ins",
        (406, "C", "G"): "rs_deep", (405, "AC", "AG"): "rs_deep",
        (100, "ATTT", "A"): None, (100, "A", "AG"): None, (101, "T", "A"): None, (300, "C", "CAT"): None, (299, "C", "CAG"): None,
    }
    out = _annotate(cache, tmp_path, [("1", *change) for change in asked])
    assert {(r["start"], r["ref"], r["alt"]): r["id"] for r in out} == asked


def test_a_record_with_several_alternatives_says_what_each_one_is(tmp_path: Path, monkeypatch) -> None:
    """None of 63,566 such records of one genome had an answer: `G|T` was looked for as one alternative."""
    cache = _snapshot(tmp_path / "ensembl", [
        ("1", 100, "C", "G", "rs1", 0), ("1", 100, "C", "T", "rs1", 1), ("1", 200, "GAAA", "GAA", "rs2", 2), ("1", 200, "GAAA", "GA", "rs2", 3),
        ("1", 200, "GAAA", "GA", "rs3", 4),
    ], {
        "consequence": pl.DataFrame({"chrom": ["1"] * 4, ENSEMBL_ROW_KEY: [0, 1, 2, 3], "consequence": ["missense_variant", "stop_gained", "intron_variant", "splice_donor_variant"]}),
        "frequency": pl.DataFrame({"chrom": ["1"] * 3, ENSEMBL_ROW_KEY: [0, 1, 3], "af": [0.25, 0.5, 0.125], "ac": [None, 7, None]},
                                  schema_overrides={"af": pl.Float32}),
    }, monkeypatch)
    out = _annotate(cache, tmp_path, [
        ("1", 100, "C", "G|T"), ("1", 100, "C", "T|G"), ("1", 100, "C", "A|T"), ("1", 100, "C", "G"), ("1", 100, "C", "T|<*>"),
        ("1", 200, "GAA", "GA|G"), ("1", 100, "C", "A|CC"), ("1", 100, "C", "<*>"),
    ])
    assert [r["consequence"] for r in out] == [
        "missense_variant|stop_gained", "stop_gained|missense_variant", "|stop_gained", "missense_variant", "stop_gained",
        "intron_variant|splice_donor_variant", None, None]
    assert [r["id"] for r in out] == ["rs1|rs1", "rs1|rs1", "|rs1", "rs1", "rs1", "rs2|rs2;rs3", None, None]
    # one number would be read as both alternatives'
    assert [r["af"] for r in out] == [None, None, None, 0.25, 0.5, None, None, None]
    assert [r["numbers_by_alternative"] for r in out] == [
        "af:0.25|0.5/ac:|7", "af:0.5|0.25/ac:7|", "af:|0.5/ac:|7", None, None, "af:|0.125", None, None]


def test_one_row_per_sample_row_with_every_id_and_value_kept(tmp_path: Path, monkeypatch) -> None:
    """Issue 40: an allele with two dbSNP ids came out as two rows. A site the sample lists twice stays two rows."""
    cache = _snapshot(tmp_path / "ensembl", [
        ("12", 50, "C", "T", "rs6486789", 0), ("12", 50, "C", "T", "rs2136879841", 1), ("12", 70, "T", "A", "rs9", 2),
    ], {"clinical": pl.DataFrame({"chrom": ["12"] * 3, ENSEMBL_ROW_KEY: [0, 1, 2], "phenotypes": ["trait A", None, "x"], "af": [0.25, 0.5, 0.125]})}, monkeypatch)
    out = _annotate(cache, tmp_path, [("12", 50, "C", "T"), ("12", 60, "A", "G"), ("12", 70, "T", "A"), ("12", 70, "T", "A")])
    assert [(r["id"], r["phenotypes"], r["af"]) for r in out] == [
        ("rs2136879841;rs6486789", "trait A", 0.5), (None, None, None), ("rs9", "x", 0.125), ("rs9", "x", 0.125)]


def test_the_two_ways_of_cutting_a_change_agree() -> None:
    """`trimmed` (the report's badges) and its SQL twin (the jobs), on seeded repeats and random letters."""
    rng = random.Random(20261229)
    word = lambda: "".join(rng.choice("AT") for _ in range(rng.randint(1, 9)))
    changes = [(rng.randint(1, 500), word(), word()) for _ in range(4000)]
    con = duckdb.connect()
    con.register("changes", pl.DataFrame(changes, orient="row", schema=["start", "ref", "alt"]).to_arrow())
    cut = con.execute(ensembl_lookup._trimmed_sql("changes", "start, ref, alt")).fetchall()
    assert {row[:3]: row[3:] for row in cut} == {change: ensembl_lookup.trimmed(*change) for change in changes}
    for start, ref, alt in changes[:500]:  # cutting never changes what the record does to the sequence
        s, r, a = ensembl_lookup.trimmed(start, ref, alt)
        assert alt == ref[:s - start] + a + ref[s - start + len(r):]


def test_a_group_never_pulled_is_left_out_with_the_enrichers_reason(tmp_path: Path) -> None:
    ready, missing = ensembl_group_dirs(tmp_path, ["clinical"])
    assert ready == {}
    assert set(missing) == {"clinical"} and missing["clinical"]


CACHE = get_default_ensembl_cache_dir()
READY, MISSING = ensembl_group_dirs(CACHE, list(ENSEMBL_DEFAULT_GROUPS)) if CACHE.is_dir() else ({}, {})


def _run(engine: str, sample_path: Path, out: Path, duckdb_config: DuckDBConfig | None = None,
         cache: Path = CACHE) -> tuple[Path, dict]:
    config = AnnotationConfig(vcf_path=str(sample_path), output_path=str(out), duckdb_config=duckdb_config)
    logger = logging.getLogger(__name__)
    if engine == "folder":
        return annotate_vcf_with_ensembl(logger, sample_path, cache, config, "test", normalized_parquet=sample_path)
    catalog, _ = build_duckdb_from_parquet(cache, out.with_suffix(".duckdb"))
    return annotate_vcf_with_duckdb(
        logger, sample_path, catalog, config, "test", normalized_parquet=sample_path, ensembl_cache=cache,
    )


@pytest.mark.skipif(not READY, reason=f"no Ensembl group pulled at the core's release in {CACHE}: {MISSING}")
@pytest.mark.parametrize("engine", ["folder", "duckdb"])
def test_the_real_join_adds_each_ready_group_and_agrees_with_the_group_file(tmp_path: Path, engine: str) -> None:
    """chr22's first core rows, written as a normalized parquet, through the real asset logic
    (`user_annotated_vcf` reads the cache folder, both Ensembl jobs the DuckDB catalog)."""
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

    assert not {ENSEMBL_ROW_KEY, ensembl_lookup.SAMPLE_ROW, ensembl_lookup.ALLELE, ensembl_lookup.SEQUENCES} & set(out.columns)
    assert metadata["ensembl_groups_joined"].value == ", ".join(READY)
    # One output row per sample row (issue 40), in the sample's order.
    assert out.height == core.height
    assert out.select("start", "ref", "alt").equals(core.select("start", "ref", "alt"))

    # Ground truth, computed here: every chr22 core row that is one of the sample's changes (the list spells some twice,
    # each under an id of its own), each group's
    # columns on it by row_idx, then merged per allele (texts: sorted distinct joined by ";";
    # numbers: max), the rule the lookup applies when an allele carries several dbSNP ids.
    key = ["start", "ref", "alt"]
    listed = pl.scan_parquet(CACHE / "data" / "homo_sapiens-chr22.parquet").filter(
        pl.col("start") <= core["start"].max() + 1).collect()
    rows_of: dict[tuple, list[int]] = {}
    for *change, row in listed.select(*key, ENSEMBL_ROW_KEY).iter_rows():
        rows_of.setdefault(ensembl_lookup.trimmed(*change), []).append(row)
    matched = pl.DataFrame(
        [(*change, row) for change in core.select(key).unique().iter_rows() for row in rows_of[ensembl_lookup.trimmed(*change)]],
        orient="row", schema={**{c: core.schema[c] for c in key}, ENSEMBL_ROW_KEY: core.schema[ENSEMBL_ROW_KEY]})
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
        differing = [pair for pair in zip(got.iter_rows(), expected.select(got.columns).iter_rows()) if pair[0] != pair[1]]
        assert differing == [], group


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
