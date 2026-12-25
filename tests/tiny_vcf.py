"""A small VCF that normalization reads: GRCh38 chromosome lengths, one sample, a handful of calls."""

from pathlib import Path

CONTIGS = {"chr1": 248_956_422, "chr2": 242_193_529, "chr3": 198_295_559}
KEPT = 3


def vcf_text(contigs: dict[str, int] = CONTIGS) -> str:
    """Three passing calls and one the quality filter drops."""
    rows = [("chr1", 100, "rs1", "A", "G", "PASS", "0/1:30"), ("chr1", 200, ".", "C", "T", "PASS", "1/1:28"),
            ("chr2", 300, "rs3", "G", "A", "PASS", "0/1:31"), ("chr3", 400, "rs4", "T", "C", "LowQual", "0/1:3")]
    return "\n".join([
        "##fileformat=VCFv4.2",
        *(f"##contig=<ID={name},length={length}>" for name, length in contigs.items()),
        '##FILTER=<ID=PASS,Description="All filters passed">', '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1",
        *(f"{c}\t{p}\t{i}\t{r}\t{a}\t50\t{f}\t.\tGT:DP\t{g}" for c, p, i, r, a, f, g in rows)]) + "\n"


def write_vcf(home: Path, user: str, sample: str, contigs: dict[str, int] = CONTIGS) -> Path:
    """The file as an upload leaves it, in the user's input folder of the installation at *home*."""
    path = home / "input" / user / f"{sample}.vcf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(vcf_text(contigs), encoding="utf-8")
    return path
