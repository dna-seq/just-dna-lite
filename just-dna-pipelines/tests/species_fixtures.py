"""Synthetic non-human VCFs for tests: a valid VCFv4.2 whose `##contig` lines carry a real assembly's lengths.

Nothing here is a real animal's genome. The positions, alleles and genotypes are drawn from a seeded generator;
only the chromosome names and lengths are real, because they are what tells one assembly from another.

The lengths are entered here from UCSC's `chrom.sizes`, apart from the table the code holds
(`annotation.species_assemblies`, entered from NCBI's sequence reports), so a test that names the build of a
file written here compares two independent copies:

- CanFam3.1 (dog): https://hgdownload.soe.ucsc.edu/goldenPath/canFam3/bigZips/canFam3.chrom.sizes
- Felis_catus_9.0 (cat): https://hgdownload.soe.ucsc.edu/goldenPath/felCat9/bigZips/felCat9.chrom.sizes

both read 2026-12-24.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Literal, NamedTuple

import polars as pl

Naming = Literal["ucsc", "ensembl"]

#: canFam3.chrom.sizes, chr1..chr38, chrX, chrM (CanFam3.1 has no assembled Y).
CANFAM3_1: dict[str, int] = dict(zip(
    [*(str(n) for n in range(1, 39)), "X", "MT"],
    (
        122678785, 85426708, 91889043, 88276631, 88915250, 77573801, 80974532, 74330416, 61074082, 69331447,
        74389097, 72498081, 63241923, 60966679, 64190966, 59632846, 64289059, 55844845, 53741614, 58134056,
        50858623, 61439934, 52294480, 47698779, 51628933, 38964690, 45876710, 41182112, 41845238, 40214260,
        39895921, 38810281, 31377067, 42124431, 26524999, 30810995, 30902991, 23914537, 123869142, 16727,
    ),
    strict=True,
))

#: felCat9.chrom.sizes, chrA1..chrF2, chrX, chrM.
FELIS_CATUS_9_0: dict[str, int] = dict(zip(
    ["A1", "A2", "A3", "B1", "B2", "B3", "B4", "C1", "C2", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "F1", "F2",
     "X", "MT"],
    (
        242100913, 171471747, 143202405, 208212889, 155302638, 149751809, 144528695, 222790142, 161193150,
        117648028, 90186660, 96884206, 96521652, 63494689, 64340295, 44648284, 71664243, 85752456, 130557009,
        17009,
    ),
    strict=True,
))

#: The chromosomes a dog fixture puts calls on: 23 to 26 are the four names just-vcf reads as PLINK's codes.
DOG_CALL_CHROMS: tuple[str, ...] = ("1", "5", "23", "24", "25", "26", "38", "X")
CAT_CALL_CHROMS: tuple[str, ...] = ("A1", "B3", "E2", "F2", "X")

_BASES = "ACGT"


class Call(NamedTuple):
    """One record of a synthetic VCF, by the chromosome's bare name ("23", "A1", "X")."""

    chrom: str
    pos: int
    ref: str
    alt: str
    gt: str

    @property
    def genotype(self) -> list[str]:
        """The called alleles sorted, as the normalized parquet's `genotype` holds them."""
        return sorted(self.alt if allele == "1" else self.ref for allele in self.gt.split("/"))


def contig_name(chrom: str, naming: Naming) -> str:
    """A chromosome's name as UCSC writes it (`chr23`, `chrM`) or as Ensembl does (`23`, `MT`)."""
    if naming == "ensembl":
        return chrom
    return "chrM" if chrom == "MT" else f"chr{chrom}"


def synthetic_calls(lengths: dict[str, int], chroms: tuple[str, ...], per_chrom: int = 50, seed: int = 9615) -> list[Call]:
    """`per_chrom` SNV calls on each of `chroms`, at seeded positions inside the chromosome, sorted."""
    rng = random.Random(seed)
    calls: list[Call] = []
    for chrom in chroms:
        for pos in sorted(rng.sample(range(10_000, lengths[chrom] - 10_000), per_chrom)):
            ref = rng.choice(_BASES)
            alt = rng.choice([base for base in _BASES if base != ref])
            calls.append(Call(chrom, pos, ref, alt, rng.choice(["0/1", "1/1"])))
    return calls


def write_vcf(
    path: Path,
    lengths: dict[str, int],
    calls: list[Call],
    naming: Naming = "ucsc",
    contig_lengths: bool = True,
    header_names: dict[str, str] | None = None,
    row_names: dict[str, str] | None = None,
    samples: tuple[str, ...] = ("SYNTHETIC",),
    extra_header: tuple[str, ...] = (),
) -> Path:
    """Write `calls` as a VCFv4.2 (FORMAT GT:DP:GQ:AD, FILTER PASS) with `lengths` as its contigs.

    `contig_lengths=False` writes the `##contig` lines without a length, a header that names no assembly.
    `header_names` and `row_names` (chromosome to contig name) replace `naming` in the header and on the rows:
    a file aligned to NCBI's FASTA names its contigs by accession, in one place or both. Every sample of
    `samples` gets the call's genotype. `extra_header` lines follow the file format line.
    """
    def named(chrom: str, names: dict[str, str] | None) -> str:
        return names[chrom] if names is not None and chrom in names else contig_name(chrom, naming)

    lines = [
        "##fileformat=VCFv4.2",
        *extra_header,
        '##FILTER=<ID=PASS,Description="All filters passed">',
        *(
            f"##contig=<ID={named(chrom, header_names)},length={length}>" if contig_lengths
            else f"##contig=<ID={named(chrom, header_names)}>"
            for chrom, length in lengths.items()
        ),
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">',
        '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">',
        '##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + "\t".join(samples),
    ]
    for call in calls:
        depths = "15,15" if call.gt == "0/1" else "0,30"
        cell = f"{call.gt}:30:99:{depths}"
        lines.append(
            f"{named(call.chrom, row_names)}\t{call.pos}\t.\t{call.ref}\t{call.alt}\t50\tPASS\t.\t"
            f"GT:DP:GQ:AD\t" + "\t".join(cell for _ in samples)
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_module(path: Path, module: str, calls: list[Call], extra: list[dict] | None = None) -> Path:
    """A minimal weights lead table authoring `calls`' own genotypes at their positions, one row per call, each
    with an rsID-shaped id and a gene symbol (what a report would link for a person). `extra` rows are appended
    as given (a hom-ref row at a position the file does not list, for restoration)."""
    rows = [
        {
            "module": module, "rsid": f"rs{850000000 + index}", "gene": "MC1R", "chrom": call.chrom,
            "start": call.pos, "ref": call.ref, "alts": [call.alt], "genotype": call.genotype, "weight": 1.0,
            "state": "risk", "conclusion": "A synthetic row.",
        }
        for index, call in enumerate(calls)
    ]
    pl.DataFrame(
        [*rows, *(extra or [])],
        schema_overrides={"start": pl.UInt32, "rsid": pl.String, "alts": pl.List(pl.String),
                          "genotype": pl.List(pl.String)},
    ).write_parquet(path)
    return path
