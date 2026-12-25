"""Synthetic genotyping-chip exports on a synthetic two-assembly reference, for the chip tests.

A source assembly (stored as GRCh37: contigs `1` and `X`), a target built from it by known edits (stored as
GRCh38: `1`, `2` holding a stretch of source `1` reverse-complemented, and `X`), and the chain describing the
edits, as `test_liftover` builds its own. `write_chip` writes a 23andMe or an AncestryDNA export whose letters
are read off the source sequence, so each probe's reference letter and its place on the target are the
construction's, never a run's (`target_of`, `target_letters`).

Not a test module: imported by name from the test files (`import chip_files`).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import just_vcf

from just_dna_pipelines.annotation.builds import TARGET_BUILD
from just_dna_pipelines.annotation.liftover import LiftoverInputs

rng = random.Random(23)

COMP = str.maketrans("ACGT", "TGCA")
#: The other letter of a transition, so no synthetic genotype is its own complement (A/T, C/G).
TRANSITION = {"A": "G", "G": "A", "C": "T", "T": "C"}


def _bases(n: int) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def revcomp(text: str) -> str:
    return text[::-1].translate(COMP)


def other(base: str) -> str:
    return TRANSITION[base]


S1 = _bases(1000)
SX = _bases(600)
# Target 1: 50 filler bases, then source 1's 100..400 (0-based, half-open). Target 2: 30 filler bases, then
# source 1's 700..800 reverse-complemented (a minus-strand chain). Target X: 20 filler bases, then source X's 0..500.
T1_HEAD, T2_HEAD, TX_HEAD = 50, 30, 20
T1 = _bases(T1_HEAD) + S1[100:400] + _bases(60)
T2 = _bases(T2_HEAD) + revcomp(S1[700:800]) + _bases(25)
TX = _bases(TX_HEAD) + SX[0:500] + _bases(10)
SOURCE = {"1": S1, "X": SX}
TARGET = {"1": T1, "2": T2, "X": TX}


def chain_text() -> str:
    q2 = len(T2)
    return "\n".join([
        f"chain 1000 1 {len(S1)} + 100 400 1 {len(T1)} + {T1_HEAD} {T1_HEAD + 300} 1",
        "300",
        "",
        f"chain 900 1 {len(S1)} + 700 800 2 {q2} - {q2 - T2_HEAD - 100} {q2 - T2_HEAD} 2",
        "100",
        "",
        f"chain 800 X {len(SX)} + 0 500 X {len(TX)} + {TX_HEAD} {TX_HEAD + 500} 3",
        "500",
        "",
    ])


def source_base(chrom: str, pos: int) -> str:
    return SOURCE[chrom][pos - 1]


def target_of(chrom: str, pos: int) -> tuple[str, int]:
    """The construction's own image of a 1-based source position: (target chrom, 1-based position)."""
    i = pos - 1
    if chrom == "X" and 0 <= i < 500:
        return "X", i + TX_HEAD + 1
    if chrom == "1" and 100 <= i < 400:
        return "1", i - 100 + T1_HEAD + 1
    if chrom == "1" and 700 <= i < 800:
        return "2", T2_HEAD + (799 - i) + 1
    raise AssertionError((chrom, pos))


def on_minus_strand(chrom: str, pos: int) -> bool:
    return chrom == "1" and 700 <= pos - 1 < 800


REF_POS, HET_POS, HOM_ALT_POS = 201, 221, 241
NO_CALL_POS, INDEL_POS, DUPLICATE_POS, CONFLICT_POS = 261, 281, 311, 331
NOT_LISTED_POS = 351          # on the source and in the chain, with no probe: the chip does not test it
UNMAPPED_POS = 50             # before the first chain block
MINUS_REF_POS, MINUS_HET_POS = 751, 761
# Genotypes that are their own complement (A/T, C/G): the reference letter beside its complement, and the
# complement twice, on a plus-strand block and on the minus-strand one. A strand slip leaves such a row looking
# right, so the fixture holds them to show each lands where the construction puts it.
PAL_HET_POS, PAL_HOM_POS, MINUS_PAL_HET_POS, MINUS_PAL_HOM_POS = 271, 291, 771, 781
X_MALE_POS, MT_POS = 101, 10


@dataclass(frozen=True)
class Probe:
    """One row of the synthetic export: where it is on the source, what the chip read, what must come of it.

    `kind` is the genotype as written (`reference`, `het`, `hom_alt`, `one_copy` for a male's X, `no_call`,
    `indel_code`, `conflict`, `unmapped`, `unreadable_contig`); `expect` is `reference` or `variant` for a row
    the normalized frame must hold, None for one it must not.
    """

    name: str
    rsid: str
    chrom: str
    pos: int
    kind: str
    genotype: str
    expect: str | None


def _letters(chrom: str, pos: int, genotype: str) -> tuple[str, ...]:
    ref = source_base(chrom, pos)
    flipped = ref.translate(COMP)
    return {"reference": (ref, ref), "het": (ref, other(ref)), "hom_alt": (other(ref), other(ref)),
            "one_copy": (ref,), "pal_het": (ref, flipped), "pal_hom_alt": (flipped, flipped)}[genotype]


PROBES: tuple[Probe, ...] = (
    Probe("ref", "rs1001", "1", REF_POS, "reference", "reference", "reference"),
    Probe("het", "rs1002", "1", HET_POS, "het", "het", "variant"),
    Probe("hom_alt", "rs1003", "1", HOM_ALT_POS, "hom_alt", "hom_alt", "variant"),
    Probe("no_call", "rs1004", "1", NO_CALL_POS, "no_call", "", None),
    Probe("indel", "rs1005", "1", INDEL_POS, "indel_code", "", None),
    Probe("duplicate_a", "rs1006", "1", DUPLICATE_POS, "het", "het", "variant"),
    Probe("duplicate_b", "i7006", "1", DUPLICATE_POS, "het", "het", "variant"),
    Probe("conflict_a", "rs1007", "1", CONFLICT_POS, "conflict", "reference", None),
    Probe("conflict_b", "i7007", "1", CONFLICT_POS, "conflict", "het", None),
    Probe("unmapped", "rs1008", "1", UNMAPPED_POS, "unmapped", "reference", None),
    Probe("minus_ref", "rs1009", "1", MINUS_REF_POS, "reference", "reference", "reference"),
    Probe("minus_het", "rs1010", "1", MINUS_HET_POS, "het", "het", "variant"),
    Probe("x_male", "rs1011", "X", X_MALE_POS, "one_copy", "one_copy", "reference"),
    Probe("mt", "rs1012", "MT", MT_POS, "unreadable_contig", "", None),
    Probe("pal_het", "rs1013", "1", PAL_HET_POS, "het", "pal_het", "variant"),
    Probe("pal_hom", "rs1014", "1", PAL_HOM_POS, "hom_alt", "pal_hom_alt", "variant"),
    Probe("minus_pal_het", "rs1015", "1", MINUS_PAL_HET_POS, "het", "pal_het", "variant"),
    Probe("minus_pal_hom", "rs1016", "1", MINUS_PAL_HOM_POS, "hom_alt", "pal_hom_alt", "variant"),
)


def probe(name: str) -> Probe:
    return next(p for p in PROBES if p.name == name)


def source_letters(found: Probe, layout: str) -> tuple[str, ...]:
    """The letters the export writes for a probe that states bases, on the source's plus strand. AncestryDNA
    writes one copy (a male's X) as the same letter twice; 23andMe writes the one letter."""
    letters = _letters(found.chrom, found.pos, found.genotype)
    return letters * 2 if layout == "ancestrydna" and len(letters) == 1 else letters


def target_letters(found: Probe, layout: str) -> tuple[str, ...]:
    """Those letters on the target's plus strand: complemented where the chain block is on the minus strand."""
    letters = source_letters(found, layout)
    return tuple(a.translate(COMP) for a in letters) if on_minus_strand(found.chrom, found.pos) else letters


def _text(found: Probe, layout: str) -> tuple[str, ...]:
    """The genotype cells of a probe's row: one cell for 23andMe, two for AncestryDNA."""
    if found.kind == "no_call":
        letters: tuple[str, ...] = ("-", "-") if layout == "23andme" else ("0", "0")
    elif found.kind == "indel_code":
        letters = ("D", "I")
    elif found.kind == "unreadable_contig":
        letters = ("A",) if layout == "23andme" else ("A", "A")
    else:
        letters = source_letters(found, layout)
    return ("".join(letters),) if layout == "23andme" else letters


PREAMBLE_23ANDME = [
    "# This data file generated by 23andMe at: Mon Jan 01 00:00:00 2018",
    "#",
    "# This file contains raw genotype data, including data that is not used in 23andMe reports.",
    "# Below is a text version of your data.  Fields are TAB-separated",
    "# Each line corresponds to a single SNP.  For each SNP, we provide its identifier",
    "# (an rsid or an internal id), its location on the reference human genome, and the",
    "# genotype call oriented with respect to the plus strand on the human reference sequence.",
    "# We are using reference human assembly build 37 (also known as Annotation Release 104).",
    "#",
]
PREAMBLE_ANCESTRYDNA = [
    "#AncestryDNA raw data download",
    "#This file was generated by AncestryDNA at: 01/01/2018 00:00:00 UTC",
    "#Data was collected using AncestryDNA array version: V2.0",
    "#Data is formatted using AncestryDNA converter version: V1.0",
    "#Genetic data is provided below as five TAB delimited columns.  Each line ",
    "#corresponds to a SNP.  Column one provides the SNP identifier (rsID where ",
    "#possible).  Columns two and three contain the chromosome and basepair position ",
    "#of the SNP using human reference build 37.1 coordinates.  Columns four and five ",
    "#contain the two alleles observed at this SNP (genotype).  The genotype is reported ",
    "#on the forward (+) strand with respect to the human reference.",
]
ANCESTRYDNA_CHROM = {"X": "23", "Y": "24", "MT": "26"}


def write_chip(path: Path, layout: str, preamble: bool = True) -> Path:
    """A synthetic export of `PROBES` in *layout* (`23andme` or `ancestrydna`); without *preamble* only the
    column line is written, which just-vcf reads as another, vendor-less format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if layout == "23andme":
        head = [*(PREAMBLE_23ANDME if preamble else []), "# rsid\tchromosome\tposition\tgenotype"]
        rows = ["\t".join([p.rsid, p.chrom, str(p.pos), *_text(p, layout)]) for p in PROBES]
    else:
        head = [*(PREAMBLE_ANCESTRYDNA if preamble else []), "rsid\tchromosome\tposition\tallele1\tallele2"]
        rows = ["\t".join([p.rsid, ANCESTRYDNA_CHROM.get(p.chrom, p.chrom), str(p.pos), *_text(p, layout)])
                for p in PROBES]
    path.write_text("\n".join([*head, *rows]) + "\n", encoding="utf-8")
    return path


def write_23andme_rows(path: Path, rows: list[tuple[str, str, int, str]]) -> Path:
    """A 23andMe export of the given rows, each `(id, chromosome, position, genotype text as written)`: for the
    cases a real export holds that `PROBES` does not (half-calls, unsplittable text, files that fit no build)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    head = [*PREAMBLE_23ANDME, "# rsid\tchromosome\tposition\tgenotype"]
    path.write_text("\n".join([*head, *("\t".join([i, c, str(pos), g]) for i, c, pos, g in rows)]) + "\n", encoding="utf-8")
    return path


def mixed_strand_rows() -> list[tuple[str, str, int, str]]:
    """A file just-vcf reads as mixed-strand: 299 heterozygous rows on the plus strand of the plus block, and 99
    on the minus-strand chain block written as the complement of their letters (minus-strand probes)."""
    plus = [(f"rs{20000 + n}", "1", pos, source_base("1", pos) + other(source_base("1", pos)))
            for n, pos in enumerate(range(101, 400))]
    flipped = [(f"rs{30000 + n}", "1", pos, (source_base("1", pos) + other(source_base("1", pos))).translate(COMP))
               for n, pos in enumerate(range(701, 800))]
    return plus + flipped


def write_fasta(path: Path, seqs: dict[str, str]) -> Path:
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in seqs.items()))
    return path


def write_store(folder: Path) -> LiftoverInputs:
    """The two assemblies as a just-vcf reference store and the chain between them, under *folder*."""
    folder.mkdir(parents=True, exist_ok=True)
    store_dir = folder / "store"
    store = just_vcf.ReferenceStore.open(store_dir)
    store.add_fasta(write_fasta(folder / "source.fa", SOURCE), assembly_label="GRCh37")
    store.add_fasta(write_fasta(folder / "target.fa", TARGET), assembly_label=TARGET_BUILD)
    chain = folder / "synthetic.chain"
    chain.write_text(chain_text())
    return LiftoverInputs(chain=chain, reference=store_dir)
