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
from types import SimpleNamespace

import chip_files as cf
import just_vcf
from just_prs import models as just_prs_models
import polars as pl
import pytest

from just_dna_pipelines import input_formats
from just_dna_pipelines.annotation import (
    compare_report,
    hf_logic,
    hf_modules,
    module_prs,
    report_logic,
    restoration,
    site_genotypes,
)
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
    heterozygous, at one it gave no result, at one it does not list, and the other genotype at the first; and, at
    a second position the chip read as reference, only the other genotype (a panel of variants, as ClinVar's)."""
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
    chrom, start, ref = site(cf.MINUS_REF_POS)
    rows.append(("variants_only_alt", chrom, start, ref, [cf.other(ref)], [cf.other(ref)] * 2))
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
        where(cf.MINUS_REF_POS): "reference_genotype",  # read as the reference, which the module has no row for
        where(cf.CONFLICT_POS): "quality_filtered",     # read by two probes that disagree
        where(cf.NO_CALL_POS): "not_on_chip",           # the chip gave no result: nothing to read
        where(cf.NOT_LISTED_POS): "not_on_chip",        # the chip does not list it: not tested
    }
    assert coverage["sites"] == 6 and coverage["read"] == 1 and coverage["called"] == 3
    assert (coverage["not_on_chip"], coverage["restoration_off"], coverage["unexplained"]) == (2, 0, 0)
    assert (coverage["reference_genotype"], coverage["other_genotype"]) == (1, 1)
    # A reference genotype with no module row is the common version, read: never listed as a version the module
    # does not cover, as the heterozygous call the module has no row for is (a chip's report held thousands).
    uncovered = report_logic.uncovered_calls(output, MODULE, None)
    assert [(u["chrom"], u["start"]) for u in uncovered] == [where(cf.HET_POS)]
    with_reference = output.filter(pl.col("module").is_null())
    assert set(with_reference.select("chrom", "start").rows()) == {where(cf.HET_POS), where(cf.MINUS_REF_POS)}


def test_a_chip_that_was_not_lifted_is_not_restored_either(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs) -> None:
    """A lifted sample is refused restoration for the lift alone, which would hide a missing chip gate: here the
    record says the chip was never lifted (a GRCh38 export), and every other gate is forced open."""
    result = _normalize(tmp_path, inputs, "23andme")
    record = json.loads(result.facet_path.read_text())
    record.pop("lifted_from")
    result.facet_path.write_text(json.dumps(record))
    assert restoration.absence_refusal(result.facet_path) == ""              # nothing but the chip refuses now
    output, coverage, _ = _annotate(tmp_path, monkeypatch, result.output_path)
    assert EVIDENCE_RESTORED not in set(output[EVIDENCE_COLUMN].to_list())
    assert (coverage["not_on_chip"], coverage["restoration_off"]) == (2, 0)


def _scored(match: float, **more: object) -> dict:
    return {"pgs_id": "PGS000001", "percentile": 43.0, "percentile_reliable": True, "percentile_caveat": "",
            "match_rate": match, "variants_matched": round(match * 100), "variants_total": 100, "score": 1.5,
            "z_score": -0.2, "pct_EUR": 43.0, "pct_AFR": 60.0, "quality_label": "Moderate", **more}


def test_a_chip_s_score_has_no_percentile_under_just_prs_s_own_bound_for_reliable_coverage() -> None:
    bound = module_prs.CHIP_PERCENTILE_MIN_MATCH
    assert bound == just_prs_models.COVERAGE_TIERS["reliable"]              # upstream's number, not one of ours
    under = module_prs.chip_percentile(_scored(bound - 0.01))
    assert (under["percentile"], under["z_score"], under["score"], under["pct_EUR"], under["pct_AFR"]) == (None,) * 5
    assert under[module_prs.PARTIAL_SCORE_KEY] == 1.5 and under["percentile_reliable"] is False
    assert f"{bound - 0.01:.0%} of this score's variants" in under["percentile_caveat"]
    assert (under["match_rate"], under["variants_matched"], under["quality_label"]) == (bound - 0.01, 89, "Moderate")
    at = module_prs.chip_percentile(_scored(bound))
    assert (at["percentile"], at["score"], at["percentile_reliable"]) == (43.0, 1.5, False)
    assert at["percentile_caveat"].startswith("Approximate")
    whole = _scored(1.0)
    assert module_prs.chip_percentile(whole) == whole                       # every variant tested: as scored
    unscored = {"pgs_id": "PGS000002", module_prs.UNSCORED_KEY: "no scoring file"}
    assert module_prs.chip_percentile(unscored) == unscored
    # The report's row for it: not assessed, the reason the caveat itself, never "no reference distribution".
    declared = [{"pgs_id": "PGS000001", "trait_efo_ids": [], "match_rate_floor": None, "training_ancestry": []}]
    [row] = module_prs.module_prs_view(declared, [under], "EUR")
    assert (row["status"], row["percentile"], row["reason"]) == ("not_assessed", "", under["percentile_caveat"])
    [shown] = module_prs.module_prs_view(declared, [at], "EUR")
    assert (shown["status"], shown["percentile"], shown["reliable"]) == ("assessed", "43", False)
    # A row with no percentile and no caveat is still a score without a reference distribution.
    [plain] = module_prs.module_prs_view(declared, [_scored(1.0, percentile=None)], "EUR")
    assert plain["reason"] == "no reference distribution for a percentile"


def test_the_same_positions_in_a_vcf_of_variants_are_restored_so_the_chip_gate_is_what_holds(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs) -> None:
    """The control: the chip's parquet with a facet record that says it is a sequenced whole genome is restored
    at the absent positions. So in the tests above it is the record's chip that keeps them `not_on_chip`."""
    result = _normalize(tmp_path, inputs, "23andme")
    record = json.loads(result.facet_path.read_text())
    record.update(input_kind="sequencing", callset_type="wgs", absence_means="weak_reference", lifted_from=None)
    result.facet_path.write_text(json.dumps(record))
    output, coverage, _ = _annotate(tmp_path, monkeypatch, result.output_path)
    restored = output.filter(pl.col(EVIDENCE_COLUMN) == EVIDENCE_RESTORED)
    assert set(restored.select("chrom", "start").rows()) == {cf.target_of("1", cf.NO_CALL_POS),
                                                             cf.target_of("1", cf.NOT_LISTED_POS)}
    assert coverage["not_on_chip"] == 0


def test_a_person_s_own_file_in_a_comparison_says_not_on_chip_and_never_infers(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs) -> None:
    """`site_genotypes` is what a comparison shows of a person's own file where the module gave them no row."""
    result = _normalize(tmp_path, inputs, "23andme")
    record = json.loads(result.facet_path.read_text())
    record.pop("lifted_from")                      # the lift alone would refuse; the chip must
    result.facet_path.write_text(json.dumps(record))
    monkeypatch.setattr(restoration, "detect_callset_scope", lambda sites, flank: (CallsetScope.WGS, "forced"))
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "not loaded in this test"))

    def site(pos: int) -> tuple[tuple[str, int], str]:
        chrom, start = cf.target_of("1", pos)
        return (chrom, start), cf.TARGET[chrom][start - 1]

    asked = dict(site(pos) for pos in (cf.REF_POS, cf.HET_POS, cf.NO_CALL_POS, cf.NOT_LISTED_POS, cf.CONFLICT_POS))
    found = site_genotypes.site_genotypes(result.output_path.parent, asked)
    by_pos = {pos: found[site(pos)[0]] for pos in (cf.REF_POS, cf.HET_POS, cf.NO_CALL_POS, cf.NOT_LISTED_POS, cf.CONFLICT_POS)}
    ref = site(cf.REF_POS)[1]
    assert (by_pos[cf.REF_POS].status, by_pos[cf.REF_POS].genotype_str) == ("called", f"{ref}/{ref}")   # read, not inferred
    assert by_pos[cf.HET_POS].status == "called"
    assert {pos: (by_pos[pos].status, by_pos[pos].reason) for pos in (cf.NO_CALL_POS, cf.NOT_LISTED_POS, cf.CONFLICT_POS)} == {
        cf.NO_CALL_POS: ("none", "not_on_chip"), cf.NOT_LISTED_POS: ("none", "not_on_chip"),
        cf.CONFLICT_POS: ("none", "quality_filtered")}
    assert "inferred" not in {reading.status for reading in found.values()}
    # The column head of a comparison says what the file is.
    facts = compare_report.sample_facts(result.output_path.parent)
    assert "genotyping chip" in facts["short"] and any("nothing is inferred" in line for line in facts["warn"])
    assert "no inferred results" not in facts["short"]                # said once, as what a chip is


def test_a_record_from_before_the_kind_was_written_is_a_chip_by_just_vcf_s_callset_type(tmp_path: Path) -> None:
    facet = tmp_path / restoration.VCF_FACET_NAME
    assert chip_refusal(facet) == ""                                         # no record: `absence_refusal` speaks
    for record, refused in (({"callset_type": "array"}, True), ({"callset_type": "wgs"}, False),
                            ({"input_kind": "chip", "callset_type": None}, True),
                            ({"input_kind": "sequencing", "callset_type": "array"}, False), ({}, False)):
        facet.write_text(json.dumps(record))
        assert bool(chip_refusal(facet)) is refused, record


# --- a VCF takes none of the chip path -------------------------------------------------------------------

VCF_ROWS = [(cf.REF_POS, "PASS", "0/1"), (cf.HET_POS, "LowQual", "0/1"), (cf.HOM_ALT_POS, "PASS", "1/1")]


def _write_vcf(path: Path) -> Path:
    header = [
        "##fileformat=VCFv4.2", "##reference=GRCh37", f"##contig=<ID=1,length={len(cf.S1)}>",
        '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1",
    ]
    body = [f"1\t{pos}\trs{pos}\t{cf.source_base('1', pos)}\t{cf.other(cf.source_base('1', pos))}\t50\t{flt}\t.\tGT\t{gt}"
            for pos, flt, gt in VCF_ROWS]
    path.write_text("\n".join(header + body) + "\n")
    return path


def test_a_vcf_takes_none_of_the_chip_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           inputs: LiftoverInputs) -> None:
    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("a VCF went through the chip path")

    monkeypatch.setattr("just_dna_pipelines.annotation.normalization._chip_calls", never)
    result = normalize_vcf(_write_vcf(tmp_path / "sample.vcf"), FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    record = json.loads(result.facet_path.read_text())
    assert (record["input_format"], record["input_kind"]) == ("vcf", "sequencing") and "chip" not in record
    assert (result.input_kind, result.chip) == ("sequencing", {})
    assert chip_refusal(result.facet_path) == ""
    frame = pl.read_parquet(result.output_path)
    # Its FILTER is judged as ever (a chip's is not: it states none), and no reference row is made up.
    passing = {cf.target_of("1", pos) for pos, flt, _ in VCF_ROWS if flt == "PASS"}
    assert set(frame.select("chrom", "start").rows()) == passing
    assert pl.read_parquet(result.filtered_out_path).rows() == [cf.target_of("1", cf.HET_POS)]
    assert set(frame["GT"]) == {"0/1", "1/1"} and "" not in set(frame["alt"])


# --- names -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name,stem,taken", [
    ("a.vcf", "a", True), ("a.vcf.gz", "a", True), ("a.b.vcf.gz", "a.b", True), ("A.VCF.GZ", "A", True),
    ("genome_Me_v5_Full.txt", "genome_Me_v5_Full", True), ("a.txt.gz", "a", True), ("dna-data.zip", "dna-data", True),
    ("a.vcf.txt", "a.vcf", True),                     # the suffix it was taken by, once
    ("notes.csv", "notes", False), ("a.bam", "a", False), (".hidden.vcf", ".hidden", False), ("vcf", "vcf", False),
])
def test_a_sample_is_named_by_its_file_without_the_suffix_it_was_taken_by(name: str, stem: str, taken: bool) -> None:
    assert input_formats.sample_stem(name) == stem
    assert input_formats.is_candidate_name(name) is taken


# --- polygenic scores: nothing restored for a chip ------------------------------------------------------


def test_a_chip_is_scored_without_reference_restoration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        inputs: LiftoverInputs) -> None:
    """A score's variant the chip does not list was not tested. Restored as the reference it would count as a
    genotype the person has, and the score would show a match rate near 100 % over what the chip covers."""
    asked: list[object] = []

    class Batch:
        outcomes: list = []
        results = [SimpleNamespace(pgs_id="PGS000001", match_rate=0.5, variants_matched=5, variants_total=10, score=1.0)]

    class Catalog:
        def __init__(self, cache_dir: object) -> None:
            pass

        def compute_prs_batch(self, normalized: Path, pgs_ids: list[str], **kwargs: object) -> Batch:
            asked.append(kwargs["reference_restoration"])
            return Batch()

        def best_performance(self) -> pl.LazyFrame:
            return pl.LazyFrame()

        def score_direction(self, pgs_id: str) -> dict:
            return {}

    def enriched(result: object, *args: object, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            percentile=50.0, percentile_reliable=True, percentile_caveat="", reference_panel_ancestry="EUR",
            trait_reported="A trait", trait="", z_score=0.0, quality_label="Moderate", synthetic_quality=None,
            weight_mass_coverage=0.5, concept_label="", trait_efo="",
            **{f"pct_{code}": 50.0 for code in module_prs.SUPERPOPULATIONS})

    monkeypatch.setattr(module_prs, "PRSCatalog", Catalog)
    monkeypatch.setattr(module_prs, "enrich_prs_result", enriched)
    chip = _normalize(tmp_path, inputs, "ancestrydna")
    genome = normalize_vcf(_write_vcf(tmp_path / "sample.vcf"), FILTERS, tmp_path / "out_vcf", run_tag="t", liftover=inputs)
    assert (module_prs.restores_reference(chip.output_path), module_prs.restores_reference(genome.output_path)) == (False, True)
    [chip_row] = module_prs.just_prs_scorer(chip.output_path, ["PGS000001"], "EUR")
    [genome_row] = module_prs.just_prs_scorer(genome.output_path, ["PGS000001"], "EUR")
    assert asked == [False, True]
    # Half of the score's variants: a genome's row keeps what just-prs gave, a chip's has no percentile to show.
    assert (genome_row["percentile"], genome_row["score"], genome_row["percentile_reliable"]) == (50.0, 1.0, True)
    assert (chip_row["percentile"], chip_row["score"], chip_row["pct_EUR"]) == (None, None, None)
    assert chip_row["match_rate"] == 0.5 and "genotyping chip" in chip_row["percentile_caveat"]


# --- the report says what a chip is ----------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_report_s_notes_on_a_chip_come_from_its_record(tmp_path: Path, inputs: LiftoverInputs, layout: str) -> None:
    result = _normalize(tmp_path, inputs, layout)
    notes = report_logic.chip_file_notes(result.output_path.parent)
    assert notes["label"] == input_formats.format_by_id(layout).label
    assert (notes["positions"], notes["lifted_from"]) == (result.row_count, "GRCh37")
    kinds = [p.kind for p in cf.PROBES]
    assert (notes["no_result"], notes["indel_codes"]) == (kinds.count("no_call"), kinds.count("indel_code"))
    assert notes["left_behind"] == kinds.count("unmapped")              # what the conversion itself could not carry
    genome = normalize_vcf(_write_vcf(tmp_path / "sample.vcf"), FILTERS, tmp_path / "out_vcf", run_tag="t", liftover=inputs)
    assert report_logic.chip_file_notes(genome.output_path.parent) == {}
    assert report_logic.chip_file_notes(tmp_path / "nowhere") == {}


def test_the_chip_reason_is_worded_for_a_reader_and_rendered_in_the_coverage_note() -> None:
    text = report_logic.COVERAGE_REASON_TEXT["not_on_chip"]
    assert set(report_logic.COVERAGE_REASON_TEXT) >= set(restoration.COVERAGE_REASONS)      # every reason has words
    assert "chip" in text and not any(word in text for word in ("position", "probe", "array", "call ", "genotype"))
    notes = report_logic.module_coverage_notes([{"name": "m", "coverage": {
        "sites": 5, "read": 1, "called": 2, "other_genotype": 1, "quality_filtered": 1, "not_on_chip": 2}}])
    assert [(r["count"], r["text"]) for r in notes["m"]["reasons"] if "chip" in r["text"]] == [(2, text)]
    html = report_logic.report_environment().get_template("coverage_note.html.j2").render(
        coverage_notes=notes, coverage_module="m")
    assert f"2: {text}." in html
