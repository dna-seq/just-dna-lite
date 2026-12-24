"""Genotyping-chip exports as samples: 23andMe and AncestryDNA layouts through `normalize_vcf` and the engine.

A synthetic source assembly (stored as GRCh37), a target built from it by known edits (stored as GRCh38) and
the chain describing those edits, as `test_liftover` builds them, with a second contig standing for X. The
chip files are written at test time from the source sequence itself, so which letters are the reference's,
and where each position lands on the target, come from the construction and never from a run.

What must hold for a chip, and differs from a VCF of variants:

- a genotype equal to the reference is a row of the normalized frame, and the engine matches a module's
  reference row against it as `called`, never `restored`;
- a position the chip does not list is `not_on_chip` in a module's coverage and is never restored, whatever
  the callset looks like;
- a no-call, an indel code and a position whose probes disagree are no genotype.
"""

from __future__ import annotations

import gzip
import json
import logging
import zipfile
from pathlib import Path

import chip_files as cf
import just_vcf
import polars as pl
import pytest

from just_dna_pipelines import input_formats
from just_dna_pipelines.annotation import hf_logic, hf_modules, restoration
from just_dna_pipelines.annotation.builds import TARGET_BUILD, UnsupportedBuildError, read_parquet_build
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.liftover import LiftoverInputs
from just_dna_pipelines.annotation.normalization import (
    CONFLICTING_PROBES_FILTER,
    NORMALIZED_PARQUET_NAME,
    NormalizationResult,
    normalize_vcf,
)
from just_dna_pipelines.annotation.restoration import (
    CHIP_REFUSAL,
    EVIDENCE_CALLED,
    EVIDENCE_COLUMN,
    EVIDENCE_RESTORED,
    FILTERED_OUT_CALLS_NAME,
    FILTERED_OUT_SITES_NAME,
    CallsetScope,
    chip_refusal,
)
from just_dna_pipelines.input_formats import UnsupportedInputError
from just_dna_pipelines.module_config import QualityFilters

FILTERS = QualityFilters(pass_filters=["PASS", "."], min_depth=10, min_qual=20)
MODULE = "chip_mod"
LAYOUTS = ("23andme", "ancestrydna")


@pytest.fixture
def inputs(tmp_path: Path) -> LiftoverInputs:
    return cf.write_store(tmp_path)


def _normalize(tmp_path: Path, inputs: LiftoverInputs, layout: str, name: str | None = None,
               filters: QualityFilters = FILTERS) -> NormalizationResult:
    path = cf.write_chip(tmp_path / (name or f"{layout}.txt"), layout)
    return normalize_vcf(path, filters, tmp_path / "out" / layout, run_tag="t", liftover=inputs)


def _by_id(result: NormalizationResult) -> dict[str, dict]:
    frame = pl.read_parquet(result.output_path)
    return {rsid: row for row in frame.iter_rows(named=True) for rsid in row["rsid"].split(";")}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_chip_file_is_recognised_by_its_content_and_loaded_as_an_array(tmp_path: Path, layout: str) -> None:
    path = cf.write_chip(tmp_path / "export.txt", layout)
    found = input_formats.recognise(path)
    assert found and found.format.id == layout and found.format.kind == "chip"
    assert found.build == "GRCh37"                                   # the header's own statement
    facet = just_vcf.load(path).facets.collect().row(0, named=True)
    assert (facet["format_id"], facet["callset_type"], facet["family"]) == (layout, "array", "genotype_table")


@pytest.mark.parametrize("layout", LAYOUTS)
def test_reference_genotypes_are_rows_and_every_row_lands_where_the_construction_puts_it(
        tmp_path: Path, inputs: LiftoverInputs, layout: str) -> None:
    result = _normalize(tmp_path, inputs, layout)
    got = _by_id(result)
    for probe in cf.PROBES:
        if probe.expect is None:
            assert probe.rsid not in got, probe.rsid
            continue
        row = got[probe.rsid]
        chrom, start = cf.target_of(probe.chrom, probe.pos)
        assert (row["chrom"], row["start"]) == (chrom, start), probe.rsid
        ref = cf.TARGET[chrom][start - 1]
        assert row["ref"] == ref, probe.rsid                          # the target's base, read by the lift
        letters = cf.target_letters(probe, layout)
        assert row["genotype"] == sorted(letters), probe.rsid
        others = sorted(set(letters) - {ref})
        assert row["alt"] == "|".join(others), probe.rsid
        assert row["GT"] == "/".join(str(i) for i in sorted(([ref] + others).index(a) for a in letters)), probe.rsid
        assert (row["qual"], row["DP"], row["filter"]) == (None, None, ""), probe.rsid   # a chip states none
    # The reference genotype is the big difference from a VCF of variants: it is there, as 0/0.
    reference_rows = [p for p in cf.PROBES if p.expect == "reference"]
    assert reference_rows and all(got[p.rsid]["alt"] == "" and set(got[p.rsid]["GT"].split("/")) == {"0"}
                                  for p in reference_rows)
    assert result.chip["reference_genotypes"] == len({cf.target_of(p.chrom, p.pos) for p in reference_rows})
    # One row per position, and exactly the positions the construction expects.
    frame = pl.read_parquet(result.output_path)
    assert frame.select("chrom", "start").is_unique().all()
    assert set(frame.select("chrom", "start").rows()) == {cf.target_of(p.chrom, p.pos) for p in cf.PROBES if p.expect}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_facet_record_says_chip_and_counts_what_was_left_out(tmp_path: Path, inputs: LiftoverInputs,
                                                                 layout: str) -> None:
    result = _normalize(tmp_path, inputs, layout)
    record = json.loads(result.facet_path.read_text())
    assert (record["input_format"], record["input_kind"], record["callset_type"]) == (layout, "chip", "array")
    assert (record["assembly_label"], record["lifted_from"]) == (TARGET_BUILD, "GRCh37")
    chip = record["chip"]
    assert chip == result.chip and chip["stated_build"] == "GRCh37" and chip["strand_check"] in ("forward", None)
    by_kind = {kind: [p for p in cf.PROBES if p.kind == kind] for kind in {p.kind for p in cf.PROBES}}
    assert chip["rows_in_file"] == len(cf.PROBES)
    assert chip["no_calls"] == len(by_kind["no_call"])
    assert chip["indel_codes"] == chip["not_read"]["indel_codes"] == len(by_kind["indel_code"])
    assert chip["not_read"]["other_by_chromosome"] == {"MT": len(by_kind["unreadable_contig"])}
    assert chip["probes_merged"] == 1 and chip["positions_with_conflicting_probes"] == 1
    lift = record["liftover"]
    assert lift["rows_in"] == len(cf.PROBES)
    assert lift["unlifted_reasons"]["no_chain_block"] == len(by_kind["unmapped"])
    assert lift["rows_lifted"] + sum(lift["unlifted_reasons"].values()) == lift["rows_in"]
    # Every row of the file is kept, merged into another probe's, set aside as conflicting, or left out with a count.
    conflicting_rows = len(by_kind["conflict"])
    assert chip["rows_kept"] + chip["probes_merged"] + conflicting_rows + sum(lift["unlifted_reasons"].values()) \
        == chip["rows_in_file"]
    # What the readers of the build take: GRCh38, lifted.
    assert read_parquet_build(result.output_path.parent).lifted_from == "GRCh37"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_male_x_reads_as_the_vendor_writes_it(tmp_path: Path, inputs: LiftoverInputs, layout: str) -> None:
    row = _by_id(_normalize(tmp_path, inputs, layout))[cf.probe("x_male").rsid]
    letter = cf.source_base("X", cf.X_MALE_POS)
    # 23andMe writes one letter for one copy; AncestryDNA writes the same letter twice (just-vcf keeps each).
    assert row["genotype"] == ([letter] if layout == "23andme" else [letter, letter])
    assert row["GT"] == ("0" if layout == "23andme" else "0/0")


@pytest.mark.parametrize("layout", LAYOUTS)
def test_conflicting_probes_are_set_aside_as_read_but_not_clear(tmp_path: Path, inputs: LiftoverInputs,
                                                                 layout: str) -> None:
    result = _normalize(tmp_path, inputs, layout)
    where = cf.target_of("1", cf.CONFLICT_POS)
    assert where not in set(pl.read_parquet(result.output_path).select("chrom", "start").rows())
    assert pl.read_parquet(result.filtered_out_path).rows() == [where]
    dropped = pl.read_parquet(result.output_path.with_name(FILTERED_OUT_CALLS_NAME))
    assert dropped.columns == pl.read_parquet(result.output_path).columns
    assert set(dropped["filter"]) == {CONFLICTING_PROBES_FILTER} and dropped.height == 2
    assert {tuple(g) for g in dropped["genotype"].to_list()} == {
        tuple(sorted(cf.target_letters(p, layout))) for p in cf.PROBES if p.kind == "conflict"}


def test_the_quality_filter_keeps_chip_rows_that_state_no_filter_depth_or_quality(
        tmp_path: Path, inputs: LiftoverInputs) -> None:
    kept = _normalize(tmp_path, inputs, "23andme")
    # The thresholds abstain where a record states nothing (`unstated_metrics: keep`), and a chip states no FILTER.
    assert kept.rows_before_filter == kept.row_count
    strict = QualityFilters(pass_filters=["PASS"], min_depth=10, min_qual=20)       # no "." in the list
    assert _normalize(tmp_path / "strict", inputs, "23andme", filters=strict).row_count == kept.row_count
    dropping = QualityFilters(pass_filters=["PASS", "."], min_depth=10, unstated_metrics="drop")
    assert _normalize(tmp_path / "drop", inputs, "23andme", filters=dropping).row_count == 0   # the stated policy


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("container", [".txt", ".txt.gz", ".zip"])
def test_each_container_a_vendor_ships_reads_the_same(tmp_path: Path, inputs: LiftoverInputs, layout: str,
                                                      container: str) -> None:
    plain = cf.write_chip(tmp_path / "plain" / "export.txt", layout)
    packed = tmp_path / f"export{container}"
    if container == ".txt.gz":
        packed.write_bytes(gzip.compress(plain.read_bytes()))
    elif container == ".zip":
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(plain, "genome_Synthetic_Person_v5_Full.txt")
    else:
        packed.write_bytes(plain.read_bytes())
    assert input_formats.is_candidate_name(packed.name) and input_formats.sample_stem(packed.name) == "export"
    assert input_formats.recognise(packed).format.id == layout and input_formats.is_sample_file(packed)
    result = normalize_vcf(packed, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    reference = normalize_vcf(plain, FILTERS, tmp_path / "out_plain", run_tag="t", liftover=inputs)
    assert pl.read_parquet(result.output_path).equals(pl.read_parquet(reference.output_path))
    assert result.input_kind == "chip" and result.input_format == layout


@pytest.mark.parametrize("name,text,said", [
    ("notes.txt", "Shopping list\n- milk\n- eggs\n", "not a genotype file"),
    ("table.txt", "gene\\tscore\nAPOE\\t1.5\nTP53\\t0.2\n", "not a genotype file"),
    ("empty.txt", "", "empty.txt"),
])
def test_a_txt_that_is_not_a_genotype_file_is_refused_with_a_sentence(tmp_path: Path, inputs: LiftoverInputs,
                                                                      name: str, text: str, said: str) -> None:
    path = tmp_path / name
    path.write_text(text)
    found = input_formats.recognise(path)
    assert not found and said in found.refusal and "23andMe export" in found.refusal
    assert not input_formats.is_sample_file(path)
    with pytest.raises(UnsupportedInputError, match=name):
        normalize_vcf(path, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    assert not (tmp_path / "out" / NORMALIZED_PARQUET_NAME).exists()


def test_a_chip_layout_not_run_yet_is_refused_by_name(tmp_path: Path, inputs: LiftoverInputs) -> None:
    # The 23andMe layout with its vendor preamble removed: just-vcf loads it (`rsid_table`), the app has not run it.
    path = cf.write_chip(tmp_path / "bare.txt", "23andme", preamble=False)
    sniffed = just_vcf.sniff(path)
    assert sniffed.format in just_vcf.LOADABLE_FORMATS and sniffed.format not in input_formats.TESTED_CHIP_FORMATS
    found = input_formats.recognise(path)
    assert not found and sniffed.format in found.refusal and "not been run with" in found.refusal
    with pytest.raises(UnsupportedInputError, match=sniffed.format):
        normalize_vcf(path, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)


def test_a_chip_file_needs_the_reference_store_and_says_how_to_get_it(tmp_path: Path) -> None:
    path = cf.write_chip(tmp_path / "export.txt", "23andme")
    with pytest.raises(UnsupportedBuildError, match="prepare-liftover"):
        normalize_vcf(path, FILTERS, tmp_path / "out", run_tag="t", liftover=None)
    assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())


def test_a_chip_file_of_another_species_sample_is_refused(tmp_path: Path, inputs: LiftoverInputs) -> None:
    path = cf.write_chip(tmp_path / "export.txt", "23andme")
    with pytest.raises(UnsupportedInputError, match="human sample only"):
        normalize_vcf(path, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, species="dog")


# --- the engine: a reference genotype is called, an absent position is not on the chip -----------------


def _lead(tmp_path: Path) -> Path:
    """A module authoring the reference genotype at a position the chip read as reference, at one it read as
    heterozygous, at one it gave no result, at one it does not list, and the other genotype at the first."""
    def site(pos: int) -> tuple[str, int, str]:
        chrom, start = cf.target_of("1", pos)
        return chrom, start, cf.TARGET[chrom][start - 1]

    rows = []
    for name, pos in (("read_reference", cf.REF_POS), ("read_het", cf.HET_POS), ("no_call", cf.NO_CALL_POS),
                      ("not_listed", cf.NOT_LISTED_POS), ("conflict", cf.CONFLICT_POS)):
        chrom, start, ref = site(pos)
        alt = cf.other(ref)
        rows.append((name + "_ref", chrom, start, ref, [alt], [ref, ref]))
        rows.append((name + "_alt", chrom, start, ref, [alt], [alt, alt]))
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({
        "module": [MODULE] * len(rows), "rsid": [r[0] for r in rows], "chrom": [r[1] for r in rows],
        "start": [r[2] for r in rows], "ref": [r[3] for r in rows], "alts": [r[4] for r in rows],
        "genotype": [r[5] for r in rows], "weight": [0.0] * len(rows), "state": ["neutral"] * len(rows),
    }, schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    return lead


def _annotate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, normalized: Path) -> tuple[pl.DataFrame, dict, pl.DataFrame]:
    """The engine on the normalized chip with `_lead`'s module: its output, its coverage, its unread positions.

    The callset's scope is forced to whole-genome and the mask left out, as `test_filtered_out_sites` does, so
    every gate but the chip's own would let restoration run: what keeps it off here is the chip alone.
    """
    lead = _lead(tmp_path)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [MODULE])
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {
        MODULE: ModuleInfo(name=MODULE, repo_id="org/repo", path=str(tmp_path), weights_url=str(lead)),
    })
    monkeypatch.setattr(restoration, "detect_callset_scope", lambda sites, flank: (CallsetScope.WGS, "forced"))
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "not loaded in this test"))
    out_dir = tmp_path / "modules"
    hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger(__name__), vcf_path=normalized,
        config=HfModuleAnnotationConfig(modules=[MODULE], output_dir=str(out_dir), user_name="chip"),
        user_name="chip", sample_name="s", normalized_parquet_path=normalized,
    )
    manifest = json.loads((out_dir / "manifest.json").read_text())
    [module] = [m for m in manifest["modules"] if m["module"] == MODULE]
    return (pl.read_parquet(out_dir / f"{MODULE}_weights.parquet"), module["coverage"],
            pl.read_parquet(restoration.unread_sites_path(out_dir, MODULE)))


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_called_reference_genotype_matches_the_module_s_reference_row_as_called(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs, layout: str) -> None:
    result = _normalize(tmp_path, inputs, layout)
    output, coverage, unread = _annotate(tmp_path, monkeypatch, result.output_path)
    matched = output.filter(pl.col("module").is_not_null())
    by_name = {row[f"rsid_{MODULE}"]: row for row in matched.iter_rows(named=True)}
    # The chip read the reference genotype there: the module's reference row, as a called result.
    assert set(by_name) == {"read_reference_ref"}
    assert by_name["read_reference_ref"][EVIDENCE_COLUMN] == EVIDENCE_CALLED
    # Nothing is inferred on a chip, though every other gate of restoration was forced open.
    assert EVIDENCE_RESTORED not in set(output[EVIDENCE_COLUMN].to_list())
    assert chip_refusal(result.facet_path) == CHIP_REFUSAL

    def where(pos: int) -> tuple[str, int]:
        return cf.target_of("1", pos)

    reasons = {(row["chrom"], row["start"]): row["reason"] for row in unread.iter_rows(named=True)}
    assert reasons == {
        where(cf.HET_POS): "other_genotype",            # read, a genotype the module does not author
        where(cf.CONFLICT_POS): "quality_filtered",     # read by two probes that disagree
        where(cf.NO_CALL_POS): "not_on_chip",           # the chip gave no result: nothing to read
        where(cf.NOT_LISTED_POS): "not_on_chip",        # the chip does not list it: not tested
    }
    assert coverage["sites"] == 5 and coverage["read"] == 1 and coverage["called"] == 2
    assert (coverage["not_on_chip"], coverage["restoration_off"], coverage["unexplained"]) == (2, 0, 0)


def test_the_same_positions_in_a_vcf_of_variants_are_restored_so_the_chip_gate_is_what_holds(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs) -> None:
    """The control: the chip's parquet with a facet record that says it is a sequenced whole genome is restored
    at the absent positions. So in the test above it is the record's chip that keeps them `not_on_chip`."""
    result = _normalize(tmp_path, inputs, "23andme")
    record = json.loads(result.facet_path.read_text())
    record.update(input_kind="sequencing", callset_type="wgs", absence_means="weak_reference", lifted_from=None)
    result.facet_path.write_text(json.dumps(record))
    output, coverage, _ = _annotate(tmp_path, monkeypatch, result.output_path)
    restored = output.filter(pl.col(EVIDENCE_COLUMN) == EVIDENCE_RESTORED)
    assert set(restored.select("chrom", "start").rows()) == {cf.target_of("1", cf.NO_CALL_POS),
                                                             cf.target_of("1", cf.NOT_LISTED_POS)}
    assert coverage["not_on_chip"] == 0
