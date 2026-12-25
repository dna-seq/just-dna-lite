"""V9, the same person as a genome, an exome and a chip: the two smaller files made from the larger one (RM17).

A result must not depend on the kind of file a person brings, except by what the file does not hold. To show
that on one person, the smaller files are made from the larger one, so every difference between the three is a
difference in what was kept, never in who was sequenced or how:

* `make_exome`: the calls of a VCF that lie inside a capture kit's regions (a real kit's BED), nothing else changed.
* `make_chip`: a 23andMe-style export (rsid, chromosome, position, genotype) at a chip's positions. A real export
  is on GRCh37 and states a genotype at every position, reference-homozygous ones included, so the source must
  know where the person is homozygous reference: a truth set with its confident-regions BED (Genome in a Bottle),
  where a position inside the confident regions with no variant is homozygous reference. Outside them the chip
  position is a no-call (`--`), as is a position an indel or a deletion covers (a chip reads those with probes of
  its own).
* `chip_to_vcf`: the export as an all-sites VCF on GRCh38, one record per genotyped position with its genotype
  written out, `0/0` included. The app takes no chip file yet; this is how V9 hands it one.

The chip's positions come from a real export (`chip_sites_from_export`): the positions it lists are the chip's,
whoever's genotypes it holds. They are GRCh37 positions, lifted to GRCh38 with the chain the app lifts with
(`annotation.liftover.LIFT_CHAIN`) to find the person's genotype, and written back at the GRCh37 position.
A position the chain carries to the other strand has its letters complemented, as the export's are plus-strand
GRCh37 letters.

Everything here reads and writes plain files; nothing calls the annotation engine.
"""

import bisect
import gzip
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional, TextIO

from just_dna_format.vrs import normalize_chrom
from pyliftover import LiftOver

NO_CALL = "--"
COMPLEMENT = str.maketrans("ACGTacgt", "TGCAtgca")
EXPORT_HEADER = "# rsid\tchromosome\tposition\tgenotype"
PRIMARY = tuple([str(i) for i in range(1, 23)] + ["X", "Y", "MT"])

#: `(chrom, 1-based position)` to the reference base there, or None where the assembly has none.
ReferenceBase = Callable[[str, int], Optional[str]]
#: `(chrom, 1-based GRCh37 position)` to `(chrom, 1-based GRCh38 position, on the minus strand)`, or None.
Lifter = Callable[[str, int], Optional[tuple[str, int, bool]]]


def open_text(path: Path, mode: str = "rt") -> TextIO:
    """A VCF, BED or export as text, gzip or plain by its name."""
    if path.name.endswith((".gz", ".bgz")):
        return gzip.open(path, mode, encoding="utf-8", newline="")
    return path.open(mode.replace("t", ""), encoding="utf-8", newline="")


def canonical(chrom: str) -> Optional[str]:
    """A contig as the app names it (`1`, `X`, `MT`), or None for a contig outside the primary assembly."""
    name = normalize_chrom(chrom)
    return name if name in PRIMARY else None


# --- regions --------------------------------------------------------------------------------------------------------


@dataclass
class Regions:
    """The intervals of a BED file, merged per contig. Positions asked are 1-based; a BED's are 0-based, half-open."""

    starts: dict[str, list[int]] = field(default_factory=dict)
    ends: dict[str, list[int]] = field(default_factory=dict)

    def contains(self, chrom: str, pos: int) -> bool:
        """Whether the 1-based `pos` lies inside a region: BED `start < pos <= end`."""
        starts = self.starts.get(chrom)
        if not starts:
            return False
        i = bisect.bisect_left(starts, pos) - 1
        return i >= 0 and pos <= self.ends[chrom][i]

    def bases(self) -> int:
        return sum(e - s for c in self.starts for s, e in zip(self.starts[c], self.ends[c]))


def read_bed(path: Path) -> Regions:
    """A BED file's intervals on the primary contigs, overlapping and touching ones merged."""
    raw: dict[str, list[tuple[int, int]]] = {}
    with open_text(path) as handle:
        for line in handle:
            if not line.strip() or line.startswith(("#", "track", "browser")):
                continue
            parts = line.rstrip("\r\n").split("\t")
            chrom = canonical(parts[0])
            if chrom is not None and int(parts[2]) > int(parts[1]):
                raw.setdefault(chrom, []).append((int(parts[1]), int(parts[2])))
    regions = Regions()
    for chrom, intervals in raw.items():
        merged: list[list[int]] = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        regions.starts[chrom] = [m[0] for m in merged]
        regions.ends[chrom] = [m[1] for m in merged]
    return regions


# --- the exome ------------------------------------------------------------------------------------------------------


def make_exome(vcf: Path, capture_bed: Path, out: Path) -> dict[str, int]:
    """Write to `out` the records of `vcf` whose position lies inside the capture regions; the header as it is.

    A record is kept by its POS alone, so the kept set is exactly "the calls inside the regions": an indel
    anchored one base before a region is outside. Returns the counts (`records`, `kept`).
    """
    regions = read_bed(capture_bed)
    counts = {"records": 0, "kept": 0}
    out.parent.mkdir(parents=True, exist_ok=True)
    with open_text(vcf) as source, open_text(out, "wt") as target:
        for line in source:
            if line.startswith("#"):
                target.write(line)
                continue
            counts["records"] += 1
            chrom, pos, _ = line.split("\t", 2)
            name = canonical(chrom)
            if name is not None and regions.contains(name, int(pos)):
                counts["kept"] += 1
                target.write(line)
    return counts


# --- the chip -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ChipSite:
    rsid: str
    chrom: str
    pos: int  # GRCh37, 1-based, as a real export states it


def chip_sites_from_export(export: Path) -> list[ChipSite]:
    """The positions a chip export lists (its rsid, chromosome and GRCh37 position columns; genotypes ignored)."""
    sites = []
    for rsid, chrom, pos, _genotype in read_export(export):
        sites.append(ChipSite(rsid, chrom, pos))
    return sites


def read_export(export: Path) -> Iterator[tuple[str, str, int, str]]:
    """The rows of a 23andMe-style export: `(rsid, chromosome, position, genotype)`, comments skipped."""
    with open_text(export) as handle:
        for line in handle:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 4 or not parts[2].isdigit():
                continue
            chrom = canonical(parts[1])
            if chrom is not None:
                yield parts[0], chrom, int(parts[2]), parts[3]


def chain_lifter(chain: Path) -> Lifter:
    """A lifter over a chain file, for either way a chain names its contigs (`1` or `chr1`)."""
    lift_over = LiftOver(str(chain))

    def lift(chrom: str, pos: int) -> Optional[tuple[str, int, bool]]:
        for name in (chrom, "chr" + chrom, "chrM" if chrom == "MT" else chrom):
            hits = lift_over.convert_coordinate(name, pos - 1)
            if hits:
                target = canonical(hits[0][0])
                return (target, hits[0][1] + 1, hits[0][2] == "-") if target is not None else None
        return None

    return lift


def fasta_reference(fasta: Path) -> ReferenceBase:
    """The reference base at a position of an indexed FASTA (upper case), or None off the assembly."""
    # Imported here: the FASTA reader loads numpy and pyfaidx, which masking an exome never needs.
    from just_dna_pipelines.predictions.reference import ReferenceGenome

    genome = ReferenceGenome(fasta)

    def base(chrom: str, pos: int) -> Optional[str]:
        found = genome.bases(chrom, pos, pos)
        return found.upper() if found else None

    return base


def _called_alleles(ref: str, alt: str, sample: str, fmt: str) -> Optional[list[str]]:
    """The alleles a record's genotype names, or None for a no-call or a half-call."""
    keys = fmt.split(":")
    if "GT" not in keys:
        return None
    gt = sample.split(":")[keys.index("GT")].replace("|", "/")
    alleles = [ref, *alt.split(",")]
    called = []
    for index in gt.split("/"):
        if not index.isdigit() or int(index) >= len(alleles):
            return None
        called.append(alleles[int(index)])
    return called


def _genotypes_at(vcf: Path, wanted: set[tuple[str, int]]) -> dict[tuple[str, int], Optional[list[str]]]:
    """For each wanted position a record touches: the two letters called there, or None where no letter pair can
    be stated (an indel or multi-base record at the position, a deletion covering it, a no-call, a failed filter)."""
    found: dict[tuple[str, int], Optional[list[str]]] = {}
    with open_text(vcf) as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            parts = line.rstrip("\r\n").split("\t")
            chrom = canonical(parts[0])
            if chrom is None:
                continue
            pos, ref, alt = int(parts[1]), parts[3], parts[4]
            # Every base a longer REF covers is changed by the record, so no reference genotype is stated there.
            for covered in range(pos + 1, pos + len(ref)):
                if (chrom, covered) in wanted:
                    found[(chrom, covered)] = None
            if (chrom, pos) not in wanted:
                continue
            simple = len(ref) == 1 and all(len(a) == 1 and a in "ACGT" for a in alt.split(","))
            passing = parts[6] in ("PASS", ".", "")
            called = _called_alleles(ref, alt, parts[9], parts[8]) if simple and passing and len(parts) > 9 else None
            # Two records at one position (an SNV beside an indel) leave it unstated.
            found[(chrom, pos)] = called if (chrom, pos) not in found else None
    return found


def make_chip(vcf: Path, confident_bed: Path, sites: list[ChipSite], lift: Lifter, reference: ReferenceBase,
              out: Path) -> dict[str, int]:
    """Write a 23andMe-style export of the person in `vcf` (GRCh38, with `confident_bed`) at the chip's positions.

    Per position, in the chip's own order and at its GRCh37 position: the two letters of a called SNV; the
    reference base twice where the truth set has no variant and the position is inside the confident regions;
    `--` otherwise (not lifted, outside the confident regions, an indel, a no-call). Returns the counts.
    """
    regions = read_bed(confident_bed)
    lifted = {site: lift(site.chrom, site.pos) for site in sites}
    genotypes = _genotypes_at(vcf, {(hit[0], hit[1]) for hit in lifted.values() if hit is not None})
    counts = dict.fromkeys(("sites", "not_lifted", "variant", "reference", "outside_confident", "unstated"), 0)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open_text(out, "wt") as target:
        target.write(EXPORT_HEADER + "\n")
        for site in sites:
            counts["sites"] += 1
            hit = lifted[site]
            letters = NO_CALL
            if hit is None:
                counts["not_lifted"] += 1
            else:
                chrom, pos, minus = hit
                if (chrom, pos) in genotypes:
                    called = genotypes[(chrom, pos)]
                    if called is None or len(called) != 2:
                        counts["unstated"] += 1
                    else:
                        counts["variant"] += 1
                        letters = "".join(sorted(called))
                elif regions.contains(chrom, pos):
                    base = reference(chrom, pos)
                    if base in ("A", "C", "G", "T"):
                        counts["reference"] += 1
                        letters = base * 2
                    else:
                        counts["unstated"] += 1
                else:
                    counts["outside_confident"] += 1
                if minus and letters != NO_CALL:
                    letters = "".join(sorted(letters.translate(COMPLEMENT)))
            target.write(f"{site.rsid}\t{site.chrom}\t{site.pos}\t{letters}\n")
    return counts


def chip_to_vcf(export: Path, lift: Lifter, reference: ReferenceBase, out: Path, sample: str = "CHIP",
                contig_lengths: Optional[dict[str, int]] = None) -> dict[str, int]:
    """Write a chip export as an all-sites VCF on GRCh38: one record per genotyped position, `0/0` included.

    A no-call is left out (the chip states nothing there), as is a position the chain does not carry, one whose
    letters are not two bases (an insertion or deletion code, a single letter on a man's X), and one two export
    rows land on. FILTER and QUAL are `.`: a chip export states neither, nor a depth. `contig_lengths` (GRCh38)
    are written to the header so a reader can name the assembly.
    """
    records: dict[tuple[int, int], tuple[str, str, str, str]] = {}
    counts = dict.fromkeys(("rows", "no_call", "not_lifted", "not_two_bases", "no_reference", "duplicate", "written",
                            "reference_genotypes"), 0)
    doubled: set[tuple[int, int]] = set()
    for rsid, chrom, pos, letters in read_export(export):
        counts["rows"] += 1
        if letters == NO_CALL:
            counts["no_call"] += 1
            continue
        if len(letters) != 2 or any(c not in "ACGT" for c in letters):
            counts["not_two_bases"] += 1
            continue
        hit = lift(chrom, pos)
        if hit is None:
            counts["not_lifted"] += 1
            continue
        target_chrom, target_pos, minus = hit
        ref = reference(target_chrom, target_pos)
        if ref not in ("A", "C", "G", "T"):
            counts["no_reference"] += 1
            continue
        called = list(letters.translate(COMPLEMENT) if minus else letters)
        alts = sorted({a for a in called if a != ref})
        pool = [ref, *alts]
        gt = "/".join(str(i) for i in sorted(pool.index(a) for a in called))
        key = (PRIMARY.index(target_chrom), target_pos)
        if key in records:
            doubled.add(key)
        records[key] = (rsid if rsid.startswith("rs") else ".", ref, ",".join(alts) or ".", gt)
    for key in doubled:
        counts["duplicate"] += 1
        del records[key]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open_text(out, "wt") as target:
        target.write("##fileformat=VCFv4.2\n##source=just-dna-lite validation.downsample.chip_to_vcf\n")
        for chrom in PRIMARY:
            if contig_lengths and chrom in contig_lengths:
                target.write(f"##contig=<ID=chr{'M' if chrom == 'MT' else chrom},length={contig_lengths[chrom]}>\n")
        target.write('##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n')
        target.write(f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{sample}\n")
        for (chrom_index, pos), (rsid, ref, alt, gt) in sorted(records.items()):
            chrom = PRIMARY[chrom_index]
            counts["written"] += 1
            counts["reference_genotypes"] += gt == "0/0"
            target.write(f"chr{'M' if chrom == 'MT' else chrom}\t{pos}\t{rsid}\t{ref}\t{alt}\t.\t.\t.\tGT\t{gt}\n")
    return counts


# --- two callsets of one person ---------------------------------------------------------------------------------------


def _passing_calls(vcf: Path, regions: Optional[Regions]) -> tuple[dict[tuple[str, int, str, str], tuple[str, ...]], int]:
    """A VCF's passing variant calls by `(chrom, pos, ref, alt)` with their sorted alleles, inside `regions` when
    given; and how many passing variant calls lie outside them."""
    calls: dict[tuple[str, int, str, str], tuple[str, ...]] = {}
    outside = 0
    with open_text(vcf) as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            parts = line.rstrip("\r\n").split("\t")
            chrom = canonical(parts[0])
            if chrom is None or parts[6] not in ("PASS", ".", "") or len(parts) < 10:
                continue
            called = _called_alleles(parts[3], parts[4], parts[9], parts[8])
            if called is None or all(a == parts[3] for a in called):
                continue
            if regions is not None and not regions.contains(chrom, int(parts[1])):
                outside += 1
                continue
            calls[(chrom, int(parts[1]), parts[3], parts[4])] = tuple(sorted(called))
    return calls, outside


def compare_callsets(a: Path, b: Path, regions_bed: Optional[Path] = None) -> dict[str, int]:
    """How two VCFs of one person overlap inside the regions: passing variant calls in both (and how many of
    those state the same genotype), in `a` only, in `b` only, and each file's passing calls outside the regions.

    A call is matched by its position, REF and ALT as written; a variant the two files spell differently (an
    indel anchored elsewhere, a site one file writes multi-allelic) counts once on each side.
    """
    regions = read_bed(regions_bed) if regions_bed is not None else None
    calls_a, outside_a = _passing_calls(a, regions)
    calls_b, outside_b = _passing_calls(b, regions)
    both = calls_a.keys() & calls_b.keys()
    return {"a": len(calls_a), "b": len(calls_b), "both": len(both),
            "same_genotype": sum(calls_a[k] == calls_b[k] for k in both),
            "a_only": len(calls_a) - len(both), "b_only": len(calls_b) - len(both),
            "a_outside_regions": outside_a, "b_outside_regions": outside_b}
