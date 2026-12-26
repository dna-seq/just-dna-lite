"""A file whose header says two callers: one person's two call sets, or two people (RM17, V8's first cohort).

just-vcf reads a vcf-merge of a freeBayes and a VarScan2 file as one facet per caller, by the header alone. The
Harvard Personal Genome Project publishes one person that way; the same header describes a father's file merged
with a mother's. Files here are synthetic, on GRCh38 as stated, with fixed seeds; the shares planted are the ones
measured on real files (`normalization.ONE_PERSON_MIN_CONCORDANCE`'s comment).
"""

import json
import random
from pathlib import Path

import just_vcf
import polars as pl
import pytest

from just_dna_pipelines.annotation import normalization
from just_dna_pipelines.annotation.normalization import (
    CALLER_CONFLICT_FILTER,
    EmptyCallsetError,
    MultiSampleVcfError,
    SeveralPeopleError,
    normalize_vcf,
)
from just_dna_pipelines.module_config import QualityFilters

FILTERS = QualityFilters(pass_filters=["PASS", "."])
HEADER = [
    "##fileformat=VCFv4.1",
    "##source=freeBayes v0.9.15-3-g6022d6a",
    "##reference=GRCh38",
    "##contig=<ID=chr1,length=248956422>",
    '##INFO=<ID=SF,Number=.,Type=String,Description="Source File (index to sourceFiles, f when filtered)">',
    "##source=VarScan2",
    '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
    "##source_20160428.1=vcf-merge(r840) S.FB.vcf.gz S.VS.vcf.gz",
    "##sourceFiles_20160428.1=0:S.FB.vcf.gz,1:S.VS.vcf.gz",
]
SHARED, ONLY_FIRST, ONLY_SECOND, RESPELLED = 1500, 60, 40, 5


def _two_columns(path: Path, differing_share: float, seed: int, names: tuple[str, ...] = ("unknown", "Sample1"),
                 with_sf: bool = True) -> tuple[Path, dict]:
    """A two-caller file with both columns filled at shared positions. Returns the path and what was planted:
    `agree` and `differ` (shared positions by whether the second column states the first's genotype), `first`
    and `second` (positions one column alone holds), `respelled` (positions each caller spells its own way)."""
    rng = random.Random(seed)
    positions = rng.sample(range(10_000, 5_000_000), SHARED + ONLY_FIRST + ONLY_SECOND + RESPELLED)
    kinds = (["shared"] * SHARED) + (["first"] * ONLY_FIRST) + (["second"] * ONLY_SECOND) + (["respelled"] * RESPELLED)
    planted: dict[str, set[int]] = {"agree": set(), "differ": set(), "first": set(), "second": set(), "respelled": set()}
    extra = ["."] * (len(names) - 2)
    lines = []
    for pos, kind in sorted(zip(positions, kinds)):
        ref, alt = rng.sample("ACGT", 2)
        gt = rng.choice(["0/1", "1/1"])
        row = lambda r, a, sf, one, two: "\t".join([  # noqa: E731
            "chr1", str(pos), ".", r, a, "50", "PASS", f"SF={sf}" if with_sf else ".", "GT", one, two, *extra])
        if kind == "shared":
            differs = rng.random() < differing_share
            planted["differ" if differs else "agree"].add(pos)
            lines.append(row(ref, alt, "0,1", gt, ("1/1" if gt == "0/1" else "0/1") if differs else gt))
        elif kind == "first":
            planted["first"].add(pos)
            lines.append(row(ref, alt, "0", gt, "."))
        elif kind == "second":
            planted["second"].add(pos)
            lines.append(row(ref, alt, "1", ".", gt))
        else:
            # One change, the second caller writing it with a base of padding: neither row is the other's duplicate.
            planted["respelled"].add(pos)
            lines.append(row(ref, alt, "0", gt, "."))
            lines.append(row(ref + "A", alt + "A", "1", ".", gt))
    path.write_text("\n".join(HEADER + ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + "\t".join(names)] + lines) + "\n")
    return path, planted


def test_one_person_s_two_callers_are_one_genome_and_what_they_disagree_on_is_set_aside(tmp_path: Path) -> None:
    """The five Harvard files with both columns filled: the callers agree at 93% of shared positions. Before, the
    first caller's genotype was kept wherever they differed (7% of shared records, silently), a position each
    spelled its own way had two rows, and the second caller's rows followed the first's out of position order."""
    vcf, planted = _two_columns(tmp_path / "one.vcf", differing_share=0.07, seed=7)
    assert just_vcf.load(vcf).facets.select(pl.len()).collect().item() == 2, "the fixture must be read as two caller facets"
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")

    kept = pl.read_parquet(result.output_path)
    conflicts = planted["differ"] | planted["respelled"]
    assert set(kept["start"]) == planted["agree"] | planted["first"] | planted["second"]
    assert kept["start"].is_unique().all() and not (set(kept["start"]) & conflicts)
    assert kept["start"].to_list() == sorted(kept["start"].to_list()), "rows are in position order"
    # Set aside as a dropped call is: the position is in the filtered-out sites, its records among the dropped calls.
    dropped_sites = pl.read_parquet(result.filtered_out_path)
    assert set(dropped_sites["start"]) == conflicts and result.filtered_out_sites == len(conflicts)
    dropped = pl.read_parquet(result.filtered_out_calls_path)
    assert set(dropped["filter"]) == {CALLER_CONFLICT_FILTER} and set(dropped["start"]) == conflicts
    assert dropped.height == 2 * len(conflicts), "both callers' records of a disputed position are kept to be shown"
    # Counted in the facet record and the result, with what showed the columns to be one person's.
    overlap = json.loads(result.facet_path.read_text())["caller_overlap"]
    shared = len(planted["agree"]) + len(planted["differ"])
    assert overlap["positions_two_callers_wrote"] == shared + RESPELLED
    assert overlap["of_them_set_aside_as_conflicts"] == result.caller_conflict_sites == len(conflicts)
    assert overlap["one_person"]["basis"] == "the columns agree"
    assert overlap["one_person"]["shared_positions"] == shared + RESPELLED
    assert overlap["one_person"]["same_record_and_genotype"] == len(planted["agree"])
    assert normalization.ONE_PERSON_MIN_CONCORDANCE <= overlap["one_person"]["share"] < 1
    # Nothing but the four files is left beside the parquet (the merged rows are spooled while it is written).
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == sorted(
        p.name for p in (result.output_path, result.filtered_out_path, result.filtered_out_calls_path, result.facet_path))


@pytest.mark.parametrize("differing_share", [0.29, 0.36])
def test_two_people_under_a_two_caller_header_are_refused(tmp_path: Path, differing_share: float) -> None:
    """A father's freeBayes file merged with a mother's VarScan2 file has the header of a Harvard genome. Measured
    on real genomes, a parent and child state the same record and genotype at 72% of shared positions and two
    unrelated people at 63%; one person's two callers at 92 to 93%. Before, the two were put together as one genome."""
    vcf, _ = _two_columns(tmp_path / "pair.vcf", differing_share=differing_share, seed=11, names=("FATHER", "MOTHER"))
    with pytest.raises(SeveralPeopleError, match=r"FATHER, MOTHER.*same record and genotype in \d\d\.\d%.*--vcf-sample"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()


def test_a_named_column_is_read_alone_and_never_put_together_with_the_other(tmp_path: Path) -> None:
    vcf, planted = _two_columns(tmp_path / "pair.vcf", differing_share=0.36, seed=11, names=("FATHER", "MOTHER"))
    both = planted["agree"] | planted["differ"]
    for name, own, others in (("FATHER", "first", "second"), ("MOTHER", "second", "first")):
        result = normalize_vcf(vcf, FILTERS, tmp_path / name, run_tag="t", vcf_sample=name)
        kept = pl.read_parquet(result.output_path)
        assert set(kept["start"]) == both | planted[own] | planted["respelled"]
        assert not (set(kept["start"]) & planted[others]) and kept["start"].is_unique().all()
        record = json.loads(result.facet_path.read_text())
        assert "caller_overlap" not in record and result.caller_conflict_sites == 0
        assert record["caller"] == ("freeBayes" if name == "FATHER" else "VarScan2")
    with pytest.raises(MultiSampleVcfError, match="'CHILD' is not one of them"):
        normalize_vcf(vcf, FILTERS, tmp_path / "nobody", run_tag="t", vcf_sample="CHILD")


@pytest.mark.parametrize(("names", "why"), [
    (("FATHER", "MOTHER", "CHILD"), "Only two callers' columns"),
    (("TUMOR", "NORMAL"), "tumour and its normal"),
    (("blood_normal", "biopsy"), "tumour and its normal"),
])
def test_columns_that_cannot_be_one_genome_are_refused_whatever_they_agree_on(tmp_path: Path, names: tuple, why: str) -> None:
    vcf, _ = _two_columns(tmp_path / "x.vcf", differing_share=0.01, seed=3, names=names)
    with pytest.raises(SeveralPeopleError, match=why):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")


def test_too_few_shared_positions_show_nothing_and_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vcf, planted = _two_columns(tmp_path / "x.vcf", differing_share=0.0, seed=3)
    monkeypatch.setattr(normalization, "ONE_PERSON_MIN_SHARED", SHARED + RESPELLED + 1)
    with pytest.raises(SeveralPeopleError, match=f"{SHARED + RESPELLED} positions in common, too few"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")


def test_a_file_none_of_whose_records_is_read_fails_and_writes_no_empty_genome(tmp_path: Path) -> None:
    """Without INFO/SF just-vcf gives no record to either caller: the run wrote an empty parquet and succeeded.
    The same for a one-caller file that holds no record."""
    vcf, _ = _two_columns(tmp_path / "nosf.vcf", differing_share=0.0, seed=3, with_sf=False)
    with pytest.raises((SeveralPeopleError, EmptyCallsetError)):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")
    with pytest.raises(EmptyCallsetError, match="none of its records could be read as a call"):
        normalize_vcf(vcf, FILTERS, tmp_path / "named", run_tag="t", vcf_sample="Sample1")
    plain = tmp_path / "empty.vcf"
    plain.write_text("\n".join(["##fileformat=VCFv4.2", "##reference=GRCh38", "##contig=<ID=chr1,length=248956422>",
                                '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
                                "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS"]) + "\n")
    with pytest.raises(EmptyCallsetError):
        normalize_vcf(plain, FILTERS, tmp_path / "plain", run_tag="t")
    assert not any((tmp_path / d / "user_vcf_normalized.parquet").exists() for d in ("out", "named", "plain"))


def test_dropped_records_of_one_site_are_written_in_one_order(tmp_path: Path) -> None:
    """Two dropped records of one position, REF and ALT (a call under the quality floor beside one the caller
    rejected) came out in another order on each run: the sort stopped at `alt`. Here each pair is written in the
    file in the order a total sort reverses."""
    rng = random.Random(5)
    lines = ["##fileformat=VCFv4.2", "##reference=GRCh38", "##contig=<ID=chr1,length=248956422>",
             '##FILTER=<ID=TargetedConflict,Description="x">', '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
             "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS"]
    for pos in sorted(rng.sample(range(1000, 900_000), 300)):
        lines.append(f"chr1\t{pos}\t.\tA\tG\t60\tTargetedConflict\t.\tGT\t0/1")
        lines.append(f"chr1\t{pos}\t.\tA\tG\t5\tPASS\t.\tGT\t0/1")
    lines.append("chr1\t950000\t.\tA\tG\t60\tPASS\t.\tGT\t0/1")
    vcf = tmp_path / "ties.vcf"
    vcf.write_text("\n".join(lines) + "\n")
    filters = QualityFilters(pass_filters=["PASS", "."], min_qual=20)
    written = [pl.read_parquet(normalize_vcf(vcf, filters, tmp_path / f"run{i}", run_tag="t").filtered_out_calls_path) for i in range(3)]
    assert written[0].height == 600 and written[0].equals(written[1]) and written[0].equals(written[2])
    assert written[0].equals(written[0].sort("chrom", "start", "ref", "alt", "filter", "qual", maintain_order=True))
    assert written[0]["filter"].to_list()[:2] == ["PASS", "TargetedConflict"], "the file had them the other way round"
