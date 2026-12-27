"""The normalized parquet's frame, as `normalization.normalize_vcf` writes it from just-vcf's reading (RM15).

Every consumer (the annotation engine, restoration, the phenotype caller, PRS, the predictions) reads this
frame, so each behaviour a plain swap of the reader would lose is pinned here: the GT text VCF 4.4+
withholds, the phase set, the FILTER `.` sentinel, the gVCF marker restoration looks for, and the facet
record restoration reads. The VCFs are written at test time, each record chosen for one behaviour.
"""
import json
from pathlib import Path

import just_vcf
import polars as pl
import pytest
from just_dna_pipelines.annotation.assets import NORMALIZATION_VERSION
from just_dna_pipelines.annotation.builds import UnsupportedBuildError
from just_dna_pipelines.annotation.normalization import (
    NORMALIZED_PARQUET_NAME,
    normalize_vcf,
)
from just_dna_pipelines.annotation.restoration import (
    BUILD_UNKNOWN_REFUSAL,
    FILTERED_OUT_CALLS_NAME, FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
    GenotypeInputMode,
    absence_refusal,
    build_unknown,
    infer_genotype_input_mode,
)
from just_dna_pipelines.module_config import QualityFilters

HEADER = """##fileformat=VCFv{version}
##contig=<ID=chr1,length=248956422>
##contig=<ID=chr2,length=242193529>
##contig=<ID=chrM,length=16569>
##contig=<ID=chrY,length=57227415>
##FILTER=<ID=PASS,Description="All filters passed">
##FILTER=<ID=LowQual,Description="Low quality">
##INFO=<ID=DP,Number=1,Type=Integer,Description="Site depth">
##INFO=<ID=END,Number=1,Type=Integer,Description="End of a reference block">
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">
##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Sample depth">
##FORMAT=<ID=JDP,Number=1,Type=Integer,Description="DRAGEN joint depth">
##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">
##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allele depths">
##FORMAT=<ID=MIN_DP,Number=1,Type=Integer,Description="Minimum depth in a block">
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
"""

# (record, the GT the frame must carry, the genotype)
RECORDS: list[tuple[str, str, list[str]]] = [
    ("chr1\t100\trs1\tA\tG\t50\tPASS\tDP=20\tGT:GQ:DP:PS:AD\t0|1:40:25:90:13,12", "0|1", ["A", "G"]),
    ("chr1\t200\trs2;rs3\tC\tT\t30\t.\tDP=30\tGT:GQ:DP:AD\t1/1:30:30:0,30", "1/1", ["T", "T"]),
    ("chr1\t300\t.\tG\tA,C\t60\tPASS\t.\tGT:GQ:DP:AD\t1/2:50:25:0,12,13", "1/2", ["A", "C"]),
    ("chr1\t600\t.\tA\tC\t40\tPASS\t.\tGT:GQ:DP\t./1:40:15", "./1", ["C"]),
    ("chrM\t73\t.\tA\tG\t90\tPASS\t.\tGT:GQ:DP\t1:90:100", "1", ["G"]),
    ("chrY\t2781480\t.\tG\tA\t90\tPASS\t.\tGT:GQ:DP\t1:90:30", "1", ["A"]),
]
FAILING = "chr1\t400\t.\tT\tA\t10\tLowQual\t.\tGT:GQ:DP\t0/1:5:12"
GVCF_BLOCK = "chr1\t1000\t.\tA\t<NON_REF>\t.\t.\tEND=1100\tGT:GQ:MIN_DP\t0/0:50:20"
GVCF_VARIANT = "chr1\t1101\t.\tA\tG,<NON_REF>\t50\tPASS\t.\tGT:GQ:DP:AD\t0/1:40:20:10,10,0"

FILTERS = QualityFilters(pass_filters=["PASS", "."])


def _write(path: Path, version: str, records: list[str]) -> Path:
    path.write_text(HEADER.format(version=version) + "\n".join(records) + "\n", encoding="utf-8")
    return path


def _normalize(tmp_path: Path, version: str, records: list[str], filters: QualityFilters = FILTERS):
    vcf = _write(tmp_path / f"in_{version}.vcf", version, records)
    result = normalize_vcf(vcf, filters, tmp_path / f"out_{version}", run_tag="test")
    return result, pl.read_parquet(result.output_path)


@pytest.mark.parametrize("version", ["4.2", "4.4"])
def test_gt_genotype_and_phase_set_reach_the_frame(tmp_path: Path, version: str) -> None:
    """VCF 4.4+ withholds GT's text (polars-bio drops a leading phase mark), so GT is rebuilt from the call;
    a plain `source_gt` read leaves it null and the phenotype caller then reads every call as unphased."""
    records = [r for r, _, _ in RECORDS] + [FAILING]
    _, frame = _normalize(tmp_path, version, records)
    by_start = {row["start"]: row for row in frame.iter_rows(named=True)}
    for record, gt, genotype in RECORDS:
        start = int(record.split("\t")[1])
        assert by_start[start]["GT"] == gt, (version, record)
        assert by_start[start]["genotype"] == genotype, (version, record)
    assert by_start[100]["PS"] == 90
    assert all(by_start[s]["PS"] is None for s in by_start if s != 100)
    assert by_start[200]["rsid"] == "rs2;rs3"
    assert by_start[300]["alt"] == "A|C"
    assert by_start[100]["AD"] == [13, 12]


def test_contigs_filter_sentinel_and_dtypes(tmp_path: Path) -> None:
    result, frame = _normalize(tmp_path, "4.2", [r for r, _, _ in RECORDS] + [FAILING])
    # chrM is the mitochondrion, `MT`: a `^chr` strip would make it `M`, which no module names.
    assert set(frame["chrom"]) == {"1", "MT", "Y"}
    # FILTER `.` passes under `["PASS", "."]`; just-vcf reads it as no filter at all.
    assert frame.filter(pl.col("start") == 200)["filter"].to_list() == [""]
    assert 400 not in frame["start"].to_list()
    filtered_out = pl.read_parquet(result.output_path.with_name(FILTERED_OUT_SITES_NAME))
    assert filtered_out.rows() == [("1", 400)]
    assert result.rows_before_filter == len(RECORDS) + 1 and result.row_count == len(RECORDS)
    expected = {
        "chrom": pl.String, "start": pl.UInt32, "end": pl.UInt32, "rsid": pl.String, "ref": pl.String,
        "alt": pl.String, "qual": pl.Float64, "filter": pl.String, "GT": pl.String, "GQ": pl.Int32,
        "DP": pl.Int32, "PS": pl.Int64, "AD": pl.List(pl.Int32), "genotype": pl.List(pl.String),
    }
    assert dict(frame.schema) == expected


def test_a_gvcf_keeps_restoration_off(tmp_path: Path) -> None:
    """just-vcf moves a gVCF's reference blocks out of the calls, so the parquet no longer holds the block
    rows that told restoration the file was all-sites. Two things still say it: the variant rows' `<*>`
    (VCF 4.3's spelling of `<NON_REF>`) and the facet's `absence_means`."""
    result, frame = _normalize(tmp_path, "4.2", [RECORDS[0][0], GVCF_BLOCK, GVCF_VARIANT])
    assert frame["start"].to_list() == [100, 1101]
    assert frame.filter(pl.col("start") == 1101)["alt"].to_list() == ["G|<*>"]
    assert infer_genotype_input_mode(frame.lazy()) == GenotypeInputMode.ALL_SITES
    assert result.reference_blocks == 1
    assert result.facet["absence_means"] == "blocks"
    assert "blocks" in absence_refusal(result.output_path.with_name(VCF_FACET_NAME))


def test_a_variant_only_vcf_leaves_restoration_to_the_callset_gates(tmp_path: Path) -> None:
    result, frame = _normalize(tmp_path, "4.2", [r for r, _, _ in RECORDS])
    assert infer_genotype_input_mode(frame.lazy()) == GenotypeInputMode.VARIANT_ONLY
    assert absence_refusal(result.output_path.with_name(VCF_FACET_NAME)) == ""


def test_a_file_that_names_no_build_is_not_read_on_trust(tmp_path: Path) -> None:
    """GitHub issues 54 and 57: a header with neither chromosome lengths nor a reference line names no build, and
    the file was read as GRCh38 without proof. A GRCh37 file read so shows false findings, and restoration filled
    its GRCh38 places with the reference letters (APOE e4/e4 shown as e3/e3). Now the rows must tell the build
    (`test_build_from_rows.py`), and these few do not: the file is refused and nothing is written. The same
    records with GRCh38 lengths are read, and restoration is left to the callset gates."""
    records = [r for r, _, _ in RECORDS]
    labelled, _ = _normalize(tmp_path, "4.2", records)
    assert labelled.facet["assembly_label"] == "GRCh38"
    assert absence_refusal(labelled.facet_path) == "" and not build_unknown(labelled.facet_path)
    assert labelled.facet["build_from_rows"]["verdict"] == "undecided"

    bare = tmp_path / "bare"
    bare.mkdir()
    header = "\n".join(line for line in HEADER.format(version="4.2").split("\n") if not line.startswith("##contig"))
    vcf = bare / "in.vcf"
    vcf.write_text(header + "\n".join(records) + "\n", encoding="utf-8")
    assert just_vcf.load(vcf).facets.select("assembly_label").collect().item() is None
    with pytest.raises(UnsupportedBuildError, match="do not settle it"):
        normalize_vcf(vcf, FILTERS, bare / "out", run_tag="test")
    assert not any((bare / "out").iterdir())


@pytest.mark.parametrize("record, refused", [
    ({"assembly_label": None, "absence_means": "weak_reference"}, BUILD_UNKNOWN_REFUSAL),
    ({"absence_means": "weak_reference"}, BUILD_UNKNOWN_REFUSAL),
    ({"assembly_label": "GRCh38", "absence_means": "weak_reference"}, ""),
    ({"assembly_label": "GRCh38", "absence_means": "unknown", "lifted_from": "GRCh37"}, "lifted from GRCh37"),
    ({"assembly_label": None, "absence_means": "blocks"}, "blocks"),
])
def test_the_unknown_build_gate_reads_the_record(tmp_path: Path, record: dict, refused: str) -> None:
    """A null and a missing label read alike; a lifted file keeps its own reason, which names the lift."""
    facet = tmp_path / VCF_FACET_NAME
    facet.write_text(json.dumps(record), encoding="utf-8")
    reason = absence_refusal(facet)
    assert (refused in reason) if refused else reason == ""
    assert build_unknown(facet) == (refused == BUILD_UNKNOWN_REFUSAL)


def test_a_parquet_without_its_facet_record_turns_restoration_off(tmp_path: Path) -> None:
    result, _ = _normalize(tmp_path, "4.2", [r for r, _, _ in RECORDS])
    facet = result.output_path.with_name(VCF_FACET_NAME)
    facet.unlink()
    assert "normalize the sample again" in absence_refusal(facet)


def test_the_temp_files_are_gone_and_the_names_are_the_engines(tmp_path: Path) -> None:
    result, _ = _normalize(tmp_path, "4.2", [r for r, _, _ in RECORDS])
    names = {p.name for p in result.output_path.parent.iterdir()}
    assert names == {NORMALIZED_PARQUET_NAME, FILTERED_OUT_SITES_NAME, FILTERED_OUT_CALLS_NAME, VCF_FACET_NAME}


def test_min_depth_reads_the_samples_depth_only(tmp_path: Path) -> None:
    """`min_depth` judges FORMAT/DP: a site depth (INFO/DP) passing over a shallow sample call is not the
    call's depth, and JDP, a gene family's summed reads, is none (just-vcf S3). A record stating only JDP
    states no depth, so `unstated_metrics: keep` judges it by FILTER alone."""
    records = [
        "chr1\t100\t.\tA\tG\t50\tPASS\tDP=20\tGT:GQ:DP\t0/1:40:5",
        "chr1\t200\t.\tC\tT\t50\tPASS\t.\tGT:GQ:JDP\t0/1:40:4",
        "chr1\t300\t.\tG\tA\t50\tPASS\tDP=5\tGT:GQ:DP\t0/1:40:30",
    ]
    filters = QualityFilters(pass_filters=["PASS", "."], min_depth=10)
    result, frame = _normalize(tmp_path, "4.2", records, filters)
    assert frame["start"].to_list() == [200, 300]
    assert "JDP" not in frame.columns
    assert pl.read_parquet(result.filtered_out_path).rows() == [("1", 100)]


def test_normalization_version_moved_with_the_reader() -> None:
    # 4 is just-vcf's reading; later changes (5, the GRCh37 lift) only move it further.
    assert NORMALIZATION_VERSION >= 4
