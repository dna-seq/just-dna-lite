"""
Genotypes of VCFs split one row per ALT (`bcftools norm -m-`).

A site where the sample carries two different ALTs and no reference (`1/2`) splits into `1/0` and
`0/1`, and in each split row the `0` stands for the other ALT, not REF. Read row by row, both rows
claim a reference copy the sample does not have. Normalization rejoins such rows into their site
(`just_vcf.rejoin_split`, RM15), so the normalized parquet of a split file is the unsplit file's.

Ground truth is the same public genome read unsplit: the split fixture is built at test time from
`antku_small.vcf` (9 multi-allelic records among 792), following bcftools' convention (one row per
ALT at the same POS, GT index k → 1 and every other ALT → 0, the common suffix trimmed).
"""

from pathlib import Path

import polars as pl
import pytest
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters

SOURCE_VCF = Path(__file__).parent.parent.parent / "data" / "input" / "tests" / "antku_small.vcf"
KEY = ["chrom", "start", "ref", "alt"]
NO_FILTERS = QualityFilters()


def _trim_suffix(ref: str, alt: str) -> tuple[str, str]:
    while len(ref) > 1 and len(alt) > 1 and ref[-1] == alt[-1]:
        ref, alt = ref[:-1], alt[:-1]
    return ref, alt


def _split_gt(gt: str, k: int) -> str:
    out = []
    for ch in gt:
        if ch.isdigit():
            out.append("1" if ch == str(k) else "0")
        else:
            out.append(ch)
    return "".join(out)


def _write_split_and_unsplit(tmp_path: Path) -> tuple[Path, Path]:
    """Both files keep GT only, so the two differ in nothing but the split."""
    header: list[str] = []
    unsplit: list[str] = []
    split: list[str] = []
    for line in SOURCE_VCF.read_text(encoding="utf-8").splitlines():
        if line.startswith("##FORMAT") and not line.startswith("##FORMAT=<ID=GT,"):
            continue
        if line.startswith("#"):
            header.append(line)
            continue
        cols = line.split("\t")
        gt = cols[9].split(":")[0]
        base = cols[:7] + ["."]
        unsplit.append("\t".join(base + ["GT", gt]))
        alts = cols[4].split(",")
        for k, alt in enumerate(alts, start=1):
            ref, trimmed = _trim_suffix(cols[3], alt) if len(alts) > 1 else (cols[3], alt)
            row = base.copy()
            row[3], row[4] = ref, trimmed
            split.append("\t".join(row + ["GT", _split_gt(gt, k) if len(alts) > 1 else gt]))
    paths = []
    for name, body in (("unsplit.vcf", unsplit), ("split.vcf", split)):
        path = tmp_path / name
        path.write_text("\n".join(header + body) + "\n", encoding="utf-8")
        paths.append(path)
    return paths[0], paths[1]


def _site_rows(frame: pl.DataFrame) -> pl.DataFrame:
    """One row per site, ALTs as a sorted list: a rejoined site lists its ALTs sorted, the file may not."""
    return frame.select(
        "chrom", "start", "ref",
        pl.col("alt").str.split("|").list.sort().alias("alts"),
        "genotype",
    ).sort("chrom", "start", "ref")


def _normalized(vcf: Path, out: Path):
    result = normalize_vcf(vcf, NO_FILTERS, out, run_tag="test")
    return result, pl.read_parquet(result.output_path)


def test_a_split_file_normalizes_to_the_unsplit_files_sites(tmp_path: Path) -> None:
    unsplit_path, split_path = _write_split_and_unsplit(tmp_path)
    _, unsplit = _normalized(unsplit_path, tmp_path / "unsplit")
    split_result, split = _normalized(split_path, tmp_path / "split")
    multi = unsplit.filter(pl.col("alt").str.contains(r"\|", literal=False))
    assert multi.height > 0
    assert split_result.split_rows_flagged > multi.height
    assert split_result.split_rows_left_as_written == 0
    called = pl.col("genotype").list.len() > 0
    assert _site_rows(split.filter(called)).equals(_site_rows(unsplit.filter(called)))
    # A no-call site (`./.`) has nothing to rejoin by: its split rows stay apart, and claim nothing.
    assert split.filter(~called)["genotype"].to_list() == [[]] * split.filter(~called).height


VCF_HEADER = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=248956422>
##contig=<ID=chr2,length=242193529>
##contig=<ID=chr3,length=198295559>
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
"""


def _rows(tmp_path: Path, records: list[tuple[str, str, str]]) -> pl.DataFrame:
    """Normalize records (ref, alt, gt) all at chr1:10, returning (ref, alt, genotype) rows."""
    lines = [f"chr1\t10\t.\t{ref}\t{alt}\t50\tPASS\t.\tGT\t{gt}" for ref, alt, gt in records]
    vcf = tmp_path / "records.vcf"
    vcf.write_text(VCF_HEADER + "\n".join(lines) + "\n", encoding="utf-8")
    _, frame = _normalized(vcf, tmp_path / "out")
    return frame.select("ref", "alt", "genotype").sort("ref", "alt")


def test_a_hom_alt_split_drops_the_false_hom_ref_row(tmp_path: Path) -> None:
    # Unsplit `A>G,T 1/1`: split, the T row reads 0/0, two reference copies the sample does not have.
    rows = _rows(tmp_path, [("A", "G", "1/1"), ("A", "T", "0/0")])
    assert rows.rows() == [("A", "G|T", ["G", "G"])]


def test_a_phased_split_with_a_deletion_rejoins_in_the_longest_ref(tmp_path: Path) -> None:
    # Unsplit `AT>A,ATT 1|2`, split and trimmed to `AT>A 1|0` and `A>AT 0|1`.
    rows = _rows(tmp_path, [("AT", "A", "1|0"), ("A", "AT", "0|1")])
    assert rows.rows() == [("AT", "A|ATT", ["A", "ATT"])]


@pytest.mark.parametrize(
    "records",
    [
        # Two independent heterozygous records at one position: both claim the second slot.
        [("A", "G", "0/1"), ("A", "AT", "0/1")],
        # One REF and ALT written twice (DRAGEN's two callers at GBA): two records, not a split (S7).
        [("A", "G", "1/0"), ("A", "G", "0/1")],
    ],
)
def test_records_that_are_not_one_site_stay_as_written(tmp_path: Path, records) -> None:
    rows = _rows(tmp_path, records)
    assert rows.height == len(records)
    assert sorted(rows["alt"].to_list()) == sorted(alt for _, alt, _ in records)


def _written(tmp_path: Path, body: list[str]) -> pl.DataFrame:
    vcf = tmp_path / "reference.vcf"
    vcf.write_text(VCF_HEADER.replace("#CHROM", '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">\n'
                                                '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Quality">\n#CHROM')
                   + "\n".join(line.replace(" ", "\t") for line in body) + "\n", encoding="utf-8")
    result, frame = _normalized(vcf, tmp_path / "out")
    assert result.row_count == frame.height
    assert result.reference_rows_folded == len(body) - frame.height
    return frame


def test_a_site_split_into_reference_rows_is_one_row_in_its_place(tmp_path: Path) -> None:
    """`GA>TA,T 0/0` split is two `0/0` rows; both matched a module's row, so one result was counted twice."""
    frame = _written(tmp_path, [
        "chr2 5 rs1 C T 50 PASS . GT:DP:GQ 0/1:30:99",
        "chr1 10 rs2 GA TA 50 PASS . GT:DP:GQ 0/0:31:60",
        "chr1 10 rs3 GA T 40 PASS . GT:DP:GQ 0/0:29:70",
        "chr1 20 . A G 50 PASS . GT:DP:GQ 0/0:30:99",
    ])
    assert frame.select("chrom", "start", "ref", "alt", "rsid", "genotype", "GT", "qual", "DP", "GQ").rows() == [
        ("1", 10, "GA", "T|TA", "rs3;rs2", ["GA", "GA"], "0/0", 40.0, 29, 60),
        ("1", 20, "A", "G", "", ["A", "A"], "0/0", 50.0, 30, 99),
        ("2", 5, "C", "T", "rs1", ["C", "T"], "0/1", 50.0, 30, 99),
    ]


def test_only_rows_that_call_nothing_but_their_reference_are_folded(tmp_path: Path) -> None:
    """Another REF is another statement, a no-call states nothing, and one row is left as it is, reads included."""
    body = ["chr1 10 . GA TA 50 PASS . GT:DP:GQ 0/0:30:99", "chr1 10 . G T 50 PASS . GT:DP:GQ 0/0:30:99",
            "chr1 30 . A G 50 PASS . GT:DP:GQ ./.:3:0", "chr1 30 . A T 50 PASS . GT:DP:GQ ./.:3:0"]
    assert sorted(_written(tmp_path, body).select("ref", "alt", "genotype").rows()) == [
        ("A", "G", []), ("A", "T", []), ("G", "T", ["G", "G"]), ("GA", "TA", ["GA", "GA"])]
