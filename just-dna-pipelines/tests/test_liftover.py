"""RM15 liftover: `normalize_vcf` lifts a GRCh37 file to GRCh38, refuses other builds, and restoration stays off.

A synthetic source assembly (stored as GRCh37), a target built from it by known edits (stored as GRCh38),
and the chain describing those edits, all under tmp_path, as just-vcf's own liftover tests build them. The
expected positions and bases come from the construction, never from a run.
"""

import json
import logging
import random
from pathlib import Path

import just_vcf
import polars as pl
import pytest

from just_dna_pipelines.annotation import hf_logic
from just_dna_pipelines.annotation.assets import NORMALIZATION_VERSION
from just_dna_pipelines.annotation.builds import (
    HUMAN,
    LIFTABLE_BUILDS,
    TARGET_BUILD,
    ParquetBuild,
    UnsupportedBuildError,
    build_refusal,
    read_parquet_build,
)
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.normalization import (
    LiftoverInputs,
    build_action,
    normalize_vcf,
)
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME, absence_refusal
from just_dna_pipelines.module_config import QualityFilters

rng = random.Random(15)


def _bases(n: int) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def _revcomp(text: str) -> str:
    return text[::-1].translate(str.maketrans("ACGT", "TGCA"))


def _other(*bases: str) -> str:
    return next(b for b in "ACGT" if b not in bases)


S1 = _bases(1000)
# Target 1: 50 filler bases, then source 100..400 (0-based, half-open). Target 2: 30 filler bases, then
# source 700..800 reverse-complemented (a minus-strand chain), then filler.
T1 = _bases(50) + S1[100:400] + _bases(60)
T2_HEAD = 30
T2 = _bases(T2_HEAD) + _revcomp(S1[700:800]) + _bases(25)
SOURCE = {"1": S1}
TARGET = {"1": T1, "2": T2}


def _chain_text() -> str:
    q2 = len(T2)
    return "\n".join(
        [
            f"chain 1000 1 {len(S1)} + 100 400 1 {len(T1)} + 50 350 1",
            "300",
            "",
            f"chain 900 1 {len(S1)} + 700 800 2 {q2} - {q2 - T2_HEAD - 100} {q2 - T2_HEAD} 2",
            "100",
            "",
        ]
    )


def _expected(pos: int) -> tuple[str, int]:
    """The construction's own image of a 1-based source position: (target chrom, 1-based position)."""
    i = pos - 1
    if 100 <= i < 400:
        return "1", i - 100 + 50 + 1
    if 700 <= i < 800:
        return "2", T2_HEAD + (799 - i) + 1
    raise AssertionError(pos)


def _s(pos: int) -> str:
    return S1[pos - 1]


COMP = str.maketrans("ACGT", "TGCA")

# The ALT of each case, fixed once so the expectations below read the same alleles the file states.
PLUS_ALT = _other(_s(201))
MULTI_ALTS = (_other(_s(271)), _other(_s(271), _other(_s(271))))
MINUS_ALT = _other(_s(751))
FILTERED_ALT = _other(_s(301))

ROWS = [
    # (pos, id, ref, alt, filter, gt)
    (201, "rs_plus", _s(201), PLUS_ALT, "PASS", "0/1"),
    (271, "rs_multi", _s(271), ",".join(MULTI_ALTS), "PASS", "1/2"),
    (301, "rs_filtered", _s(301), FILTERED_ALT, "LowQual", "0/1"),
    (751, "rs_minus", _s(751), MINUS_ALT, "PASS", "1/1"),
    (50, "rs_unmapped", _s(50), _other(_s(50)), "PASS", "0/1"),
]


def _write_vcf(path: Path, stated: str) -> Path:
    header = [
        "##fileformat=VCFv4.2",
        f"##reference={stated}",
        *[f"##contig=<ID={name},length={len(seq)}>" for name, seq in SOURCE.items()],
        '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1",
    ]
    body = [f"1\t{pos}\t{rid}\t{ref}\t{alt}\t50\t{flt}\t.\tGT\t{gt}" for pos, rid, ref, alt, flt, gt in ROWS]
    path.write_text("\n".join(header + body) + "\n")
    return path


def _write_fasta(path: Path, seqs: dict[str, str]) -> Path:
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in seqs.items()))
    return path


@pytest.fixture
def inputs(tmp_path: Path) -> LiftoverInputs:
    store_dir = tmp_path / "store"
    store = just_vcf.ReferenceStore.open(store_dir)
    store.add_fasta(_write_fasta(tmp_path / "source.fa", SOURCE), assembly_label="GRCh37")
    store.add_fasta(_write_fasta(tmp_path / "target.fa", TARGET), assembly_label=TARGET_BUILD)
    chain = tmp_path / LIFTABLE_BUILDS["GRCh37"].removesuffix(".gz")
    chain.write_text(_chain_text())
    return LiftoverInputs(chain=chain, reference=store_dir)


FILTERS = QualityFilters(pass_filters=["PASS", "."])


@pytest.fixture
def lifted(tmp_path: Path, inputs: LiftoverInputs):
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    assert just_vcf.load(vcf).facets.select("assembly_label").collect().item() == "GRCh37"
    out = tmp_path / "out"
    return normalize_vcf(vcf, FILTERS, out, run_tag="t", liftover=inputs)


@pytest.mark.parametrize(
    ("label", "action"),
    [("GRCh38", "read"), (None, "read"), ("GRCh37", "lift")],
)
def test_build_action_reads_lifts(label: str | None, action: str) -> None:
    assert build_action(label) == action


@pytest.mark.parametrize("label", ["GRCh36", "T2T-CHM13", "hg19", ""])
def test_build_action_refuses_every_other_build(label: str) -> None:
    with pytest.raises(UnsupportedBuildError, match="only GRCh38"):
        build_action(label)


def test_lifted_rows_land_where_the_construction_puts_them(lifted) -> None:
    frame = pl.read_parquet(lifted.output_path)
    got = {r["rsid"]: r for r in frame.iter_rows(named=True)}
    # The unmapped row is left behind, the filtered one dropped by the quality filter after the lift.
    assert set(got) == {"rs_plus", "rs_multi", "rs_minus"}

    for rid, pos in (("rs_plus", 201), ("rs_multi", 271), ("rs_minus", 751)):
        chrom, start = _expected(pos)
        assert (got[rid]["chrom"], got[rid]["start"]) == (chrom, start), rid
        # REF is the target's base there, read by the lift (the file's own REF is the source's).
        assert got[rid]["ref"] == TARGET[chrom][start - 1], rid

    assert got["rs_plus"]["alt"] == PLUS_ALT
    assert got["rs_plus"]["genotype"] == sorted([_s(201), PLUS_ALT])
    # Minus strand: the alleles are complemented, the hom-alt call kept.
    assert got["rs_minus"]["alt"] == MINUS_ALT.translate(COMP)
    assert got["rs_minus"]["genotype"] == [MINUS_ALT.translate(COMP)] * 2
    # A multi-allelic site stays one row: `1/2` keeps both ALTs, never a REF it does not carry.
    assert got["rs_multi"]["alt"] == "|".join(MULTI_ALTS)
    assert got["rs_multi"]["genotype"] == sorted(MULTI_ALTS)
    assert got["rs_multi"]["GT"] == "1/2"


def test_the_facet_record_says_what_the_lift_did(lifted) -> None:
    record = json.loads(lifted.facet_path.read_text())
    assert record["assembly_label"] == TARGET_BUILD
    assert record["lifted_from"] == "GRCh37"
    lift = record["liftover"]
    assert lift["rows_in"] == len(ROWS)
    assert lift["rows_lifted"] + sum(lift["unlifted_reasons"].values()) == lift["rows_in"]
    assert lift["unlifted_reasons"] == {"no_chain_block": 1}
    assert lifted.lifted_from == "GRCh37"
    assert lifted.unlifted_reasons == lift["unlifted_reasons"]


def test_the_build_readers_see_the_lifted_sample_as_grch38(lifted) -> None:
    # What normalization wrote is what the web UI, the PRS set-up and the engines read (`builds`): a
    # sample declared GRCh37 and lifted is analysed, on GRCh38.
    parquet = read_parquet_build(lifted.output_path.parent)
    assert parquet == ParquetBuild(assembly_label=TARGET_BUILD, lifted_from="GRCh37")
    assert build_refusal(HUMAN, "GRCh37", parquet) == ""


def test_the_engine_refuses_a_parquet_on_a_build_it_cannot_read(lifted, tmp_path: Path) -> None:
    # The engine's own gate, before any module is read: a record on a build with no lift (written by
    # normalization before it refused such files) stops the run with the verdict's reason.
    sample = tmp_path / "t2t_sample"
    sample.mkdir()
    normalized = sample / lifted.output_path.name
    normalized.write_bytes(lifted.output_path.read_bytes())
    record = json.loads(lifted.facet_path.read_text())
    record.update(assembly_label="T2T-CHM13v2.0", lifted_from=None)
    (sample / lifted.facet_path.name).write_text(json.dumps(record))
    config = HfModuleAnnotationConfig(modules=[], output_dir=str(tmp_path / "modules"), user_name="t")
    with pytest.raises(UnsupportedBuildError, match="T2T-CHM13v2.0"):
        hf_logic.annotate_vcf_with_all_modules(
            logging.getLogger(__name__), vcf_path=normalized, config=config, user_name="t",
            sample_name="t2t_sample", normalized_parquet_path=normalized,
        )


def test_filtered_out_sites_are_in_target_coordinates(lifted) -> None:
    sites = pl.read_parquet(lifted.filtered_out_path)
    assert lifted.filtered_out_path.name == FILTERED_OUT_SITES_NAME
    # The rejected call's position on the target, never its source position (301 on contig 1).
    assert sites.rows() == [_expected(301)]


def test_restoration_stays_off_for_a_lifted_sample(lifted) -> None:
    record = json.loads(lifted.facet_path.read_text())
    # The lifted facet's own `absence_means` alone would allow restoration; the lift must refuse it.
    assert record["absence_means"] == "unknown"
    reason = absence_refusal(lifted.facet_path)
    assert "lifted from GRCh37" in reason


def test_a_grch37_file_without_lift_inputs_is_refused(tmp_path: Path) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    out = tmp_path / "out"
    with pytest.raises(UnsupportedBuildError, match="prepare-liftover"):
        normalize_vcf(vcf, FILTERS, out, run_tag="t", liftover=None)
    # Nothing is written for a refused file: no parquet a later run could take as current.
    assert not out.exists() or not any(out.iterdir())


def test_missing_lift_files_are_named(tmp_path: Path, inputs: LiftoverInputs) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    gone = LiftoverInputs(chain=tmp_path / "absent.chain", reference=inputs.reference)
    with pytest.raises(UnsupportedBuildError, match="absent.chain"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=gone)


def test_a_grch38_file_is_read_as_written_even_with_lift_inputs(tmp_path: Path, inputs: LiftoverInputs) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh38")
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    record = json.loads(result.facet_path.read_text())
    assert result.lifted_from is None and "lifted_from" not in record
    frame = pl.read_parquet(result.output_path)
    # Every PASS row, at the file's own positions and REF.
    expected = {(str(pos), ref) for pos, _, ref, _, flt, _ in ROWS if flt == "PASS"}
    assert {(str(s), r) for s, r in frame.select("start", "ref").rows()} == expected


def test_normalization_version_moved_with_the_lift() -> None:
    # A GRCh37 parquet written before the lift was read as GRCh38; it must be normalized again.
    assert NORMALIZATION_VERSION >= 5
