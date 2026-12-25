"""How two samples are related, estimated from their normalized parquets (KING-robust).

A cohort holds several people's files, and nothing checked that the files are whose they are said to be: a child's
file uploaded under a parent's name, or one file uploaded twice, gave a comparison that read as a finding. This
module estimates the kinship coefficient of a pair from the genotypes alone and names the relation the usual
thresholds give it. It is a check on the files and an estimate of relatedness; it is not a paternity test.

**The estimator** is KING-robust (Manichaikul et al. 2010, Bioinformatics 26:2867, equation 11), which needs no
allele frequencies and so no reference population, the property that makes it usable on two files alone::

    kinship = (N_het,het - 2 * N_opposite) / (2 * min(H_a, H_b)) + 1/2 - (H_a + H_b) / (4 * min(H_a, H_b))

over the sites genotyped in both people, where ``N_het,het`` counts sites heterozygous in both, ``N_opposite``
sites where the two are homozygous for different alleles (identity by state 0), and ``H_a``, ``H_b`` each person's
heterozygous sites. **No count of sites where both people are homozygous for the same allele enters it**, neither
both reference nor both alternate. That is what lets a variant-only file be read: such a file is silent exactly
where the person matches the reference, and at a site where *both* files are silent the estimator asks nothing.

What a variant-only file does not state and the estimator does need is the genotype at a site the *other* person
varies at. There the silent file is read as homozygous reference: a site heterozygous in A and absent from B counts
toward ``H_a``, and a site homozygous alternate in A and absent from B is an opposite-homozygote site. That reading
is valid only where B's caller would have emitted a record had B differed from the reference, so it is made only

* at positions outside GIAB's low-mappability and segmental-duplication mask (`hard_regions`), where a
  whole-genome caller emits nothing whatever the sample carries;
* never at a position where B's own record was set aside by the quality filter (`FILTERED_OUT_SITES_NAME`: a
  rejected ``0/1`` is not evidence of ``0/0``) or where B has a record this module does not read (an indel, a site
  with several alternate alleles, a no-call, a second record);
* for a file that is not a whole genome (an exome, a panel; `restoration.detect_callset_scope`), only inside what
  that file reached. With ``regions`` (the capture kit's BED) that is the kit's targets, and the pair is read
  on their intersection with the mask taken out. Without it the app does not know the kit, and
  `_reads_absence` says what is done: two such files are read as if they reached the same positions (one kit;
  the result says so, and two kits look less related than they are); such a file beside a whole genome is
  silent about everything the genome varies at outside its targets, so the pair is read from the exome's side
  alone (`pair_kinship`);
* never for a file that states its reference genotypes as records (`states_reference`: an array export, an
  all-sites VCF). There a missing position was not genotyped, so only positions the file has a record at count.

**Not tried twice: "reached where the file has a call nearby".** Reading an exome's silence as reference only
within 50 bases of one of its own calls looked like a kit-free gate. It keeps a site by whether the person
carries a variant beside it, and neighbouring variants travel together, so it kept the sites two people share
and dropped the ones they differ at: unrelated exomes read as kinship 0.17 to 0.30 (2026-12-24, the Genome in a
Bottle exomes; with the kit's BED the same pairs read -0.02). No rule that picks sites by either person's own
calls is blind to the genotypes it then counts.

A wrong reference reading biases the estimate downwards (a missed heterozygote looks like a discordance, a
position never covered where the other is homozygous alternate looks like identity by state 0). Only autosomal
biallelic single-nucleotide sites that passed the quality filter are read; where both files carry a record the
reference and alternate alleles must agree.

**Parent and child against full siblings.** Both have a kinship near 1/4. A parent and child share one allele
everywhere, so they are never opposite homozygotes; siblings share none over a quarter of the genome. The files
do not count the sites where both match the reference, so KING's share of all markers cannot be formed; the share
used here is of the *informative* sites (those where at least one of the two differs from the reference), and
`PARENT_CHILD_MAX_IBS0` is on that scale (docs/KINSHIP.md has the measurement behind it).

**Every error in the files pulls the estimate down and the opposite-homozygote share up**: a call a shallow file
missed, a position a lift could not carry, a target one exome kit has and the other lacks, a hard region read
without the mask. So a pair says whether its reading is clean (`PairKinship.lower_bound` false) or can only
understate relatedness (true, with the reasons in ``notes``), and three things follow. A first-degree pair with a
*low* opposite share is parent and child whatever the reading, but with a high one it is full siblings only on a
clean reading; otherwise it is named ``first_degree``, the two not told apart (a child by one caller beside a
parent by another, read without the mask, crossed the cut in three of six real pairs). A file with a stated
reason to doubt it (`SampleSites.doubts`: a typical depth under `MIN_MEDIAN_DEPTH`, no depth stated at all, too
few heterozygous calls)
gives no "unrelated" and no distant relation at all: the pair is ``not_assessed``. And a kinship below
`IMPLAUSIBLE_KINSHIP` is never "unrelated": no two people differ that much, the files do not describe the same
positions (two builds, chromosomes named differently). What the files cannot show stays undetected: a file that
states a good depth and still misses a tenth of its heterozygous calls reads as a clean, lower estimate.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from typing import Literal, Mapping, Optional

import numpy as np
import polars as pl
from eliot import start_action
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.builds import read_parquet_build
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hard_regions import (
    IN_HARD_REGION,
    load_hard_regions,
    mark_hard_regions,
)
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
    chip_refusal,
    CallsetScope,
    detect_callset_scope,
)
from just_dna_pipelines.family import (
    RELATION_WORDS,
    Agreement,
    ExpectedFrom,
    FamilyLabels,
    Relation,
    agreement,
    expected_relation,
)
from just_dna_pipelines.species import HUMAN_ID, resolve_species

NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"

#: Raise when the same two files would now get another answer; a stored pair of another version is computed again.
KINSHIP_VERSION = 2  # 2: no names in the stored text, a reading's lower bound, first degree undecided
#: Where a pair's result is kept: ``<first sample>/kinship/<name>.json`` (`pair_cache_path`).
KINSHIP_DIR_NAME = "kinship"

AUTOSOMES: tuple[str, ...] = tuple(str(i) for i in range(1, 23))

#: KING's kinship bounds (Manichaikul et al. 2010, table 1): the geometric midpoints between the expected values
#: 1/2, 1/4, 1/8, 1/16 and 1/32.
DUPLICATE_MIN = 0.354
FIRST_DEGREE_MIN = 0.177
SECOND_DEGREE_MIN = 0.0884
THIRD_DEGREE_MIN = 0.0442

#: A first-degree pair with a smaller share of opposite homozygotes among its informative sites is parent and
#: child, a larger one full siblings. Parent and child have none but genotyping errors (measured 0.0004 to 0.002 on
#: the Genome in a Bottle trios, whole genomes and exomes); full siblings have a quarter of an unrelated pair's
#: (unrelated pairs measured 0.07 to 0.11, so about 0.02). docs/KINSHIP.md.
PARENT_CHILD_MAX_IBS0 = 0.006

#: Below this the estimate is not of two people at all. Unrelated people of different continents measured down to
#: -0.18 (Genome in a Bottle, European against Han Chinese); files on shifted coordinates read -0.6 to -0.99.
IMPLAUSIBLE_KINSHIP = -0.4
#: A file whose calls have a typical depth under this misses heterozygous calls, and relatives then look less
#: related than they are.
MIN_MEDIAN_DEPTH = 15.0
#: Heterozygous calls per homozygous alternate one. People measure 1.3 to 2.1; a file under this has lost
#: heterozygous calls (or its person's parents are close relatives, which shifts the estimate as well).
MIN_HET_HOM_RATIO = 1.0

#: Fewer informative sites than this and the pair is not assessed: the estimate's standard error is about
#: 0.55 / sqrt(heterozygous sites), which at 2,000 sites is already half the width of the third-degree band.
MIN_SITES = 2_000

#: The flank `detect_callset_scope` measures breadth with: restoration's own, so the two read one scope.
FLANK_BP: int = HfModuleAnnotationConfig.model_fields["restoration_max_flank_bp"].default

#: A file whose single-base records are homozygous reference at this share or more states its reference genotypes
#: itself (an array export, an all-sites VCF): a missing position is then unknown, never reference. A variant-only
#: file has almost none (13 of 4.2 million in a DeepVariant genome).
STATES_REFERENCE_MIN_SHARE = 0.2

_BASES = {"A": 1, "C": 2, "G": 3, "T": 4}


class PairKinship(BaseModel):
    """One pair's result. ``status`` is ``computed`` or ``not_assessed`` (then ``reason`` says why and the numbers
    are null); a pair nobody has computed yet is ``not_computed`` only in a reader's view (`stored_pair`)."""

    a: str = Field(description="The first sample, as the caller names it")
    b: str
    status: Literal["computed", "not_assessed", "not_computed"]
    reason: str = ""
    kinship: Optional[float] = Field(None, description="KING-robust kinship coefficient: about 0.5 for one person "
                                     "twice, 0.25 for parent and child or full siblings, 0 for unrelated people")
    ibs0: Optional[float] = Field(None, description="Share of the informative sites where the two are homozygous "
                                  "for different alleles")
    relation: Optional[Relation] = None
    relation_words: str = ""
    sites: int = Field(0, description="Informative sites used: autosomal biallelic SNVs known in both, where at "
                       "least one differs from the reference")
    het_a: int = 0
    het_b: int = 0
    het_both: int = 0
    opposite_homozygous: int = 0
    region: str = Field("", description="Which part of the genome the pair was read on")
    lower_bound: bool = Field(False, description="The reading can only make the two look less related than they "
                              "are (the reasons are in notes); false for a clean reading")
    notes: list[str] = Field(default_factory=list)
    seconds: Optional[float] = None
    computed_at: Optional[str] = None


@dataclass(frozen=True)
class SampleSites:
    """One sample's autosomal sites, read once and used for every pair it is in.

    ``keys`` are the positions with exactly one record that is a biallelic SNV with a called diploid genotype,
    each as ``chromosome << 32 | position``, sorted; ``dosage`` counts the alternate allele there. ``excluded``
    are positions the file has a record at that is not read (filtered out, an indel, several alleles, a
    no-call): never reference. ``usable`` is false for a site in the hard-region mask or outside ``regions``.
    """

    name: str
    sample_dir: Path
    source: dict[str, int]
    refusal: str = ""
    build: Optional[str] = None
    scope: CallsetScope = CallsetScope.TARGETED
    scope_reason: str = ""
    states_reference: bool = False
    masked: bool = False
    in_regions: bool = False
    keys: np.ndarray = field(default_factory=lambda: np.empty(0, np.uint64))
    dosage: np.ndarray = field(default_factory=lambda: np.empty(0, np.int8))
    ref: np.ndarray = field(default_factory=lambda: np.empty(0, np.int8))
    alt: np.ndarray = field(default_factory=lambda: np.empty(0, np.int8))
    usable: np.ndarray = field(default_factory=lambda: np.empty(0, bool))
    excluded: np.ndarray = field(default_factory=lambda: np.empty(0, np.uint64))
    #: Typical FORMAT/DP of the sites read, None when the file states no depth; heterozygous per homozygous
    #: alternate sites, None when it has none of the latter.
    median_depth: Optional[float] = None
    het_hom_ratio: Optional[float] = None
    lifted_from: str = ""
    #: A genotyping-chip export (`restoration.chip_refusal`): it states its reference genotypes, so it is read
    #: only at the positions it tested, and a pair with it is a lower bound.
    chip: bool = False
    #: Reasons to doubt the file itself (`MIN_MEDIAN_DEPTH`, `MIN_HET_HOM_RATIO`), each with ``{name}`` for the
    #: sample's name: with one, a low estimate is not assessed.
    doubts: tuple[str, ...] = ()

    @property
    def reads_absence_everywhere(self) -> bool:
        """A whole genome that states only its differences: silent means reference (outside the mask)."""
        return self.scope == CallsetScope.WGS and not self.states_reference


def source_key(sample_dir: Path) -> dict[str, int]:
    stat = (sample_dir / NORMALIZED_PARQUET_NAME).stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _site_key(frame: pl.DataFrame) -> np.ndarray:
    chrom = frame.get_column("chrom").cast(pl.UInt64).to_numpy()
    return (chrom << np.uint64(32)) | frame.get_column("start").cast(pl.UInt64).to_numpy()


def _in_regions(frame: pl.DataFrame, regions: pl.DataFrame) -> np.ndarray:
    """Whether each ``(chrom, start)`` row lies in a BED-style ``regions`` frame, in the frame's own order."""
    marked = mark_hard_regions(frame.lazy().select("chrom", "start").with_row_index("_row"), regions)
    return marked.sort("_row").collect().get_column(IN_HARD_REGION).to_numpy()


def read_regions(path: Path) -> pl.DataFrame:
    """A BED file as ``chrom`` (no ``chr``), ``region_start`` (0-based) and ``region_end``, the mask's shape."""
    return (
        pl.read_csv(path, separator="\t", has_header=False, comment_prefix="#", columns=[0, 1, 2],
                    new_columns=["chrom", "region_start", "region_end"],
                    schema_overrides={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
        .with_columns(pl.col("chrom").str.replace(r"^chr", ""))
        .sort(["chrom", "region_start"])
    )


def prepare_sample(sample_dir: Path, name: Optional[str] = None, species: Optional[str] = None,
                   mask: Optional[pl.DataFrame] = None, regions: Optional[pl.DataFrame] = None) -> SampleSites:
    """Read one sample's sites for kinship. A sample that cannot be read comes back with ``refusal`` set, and
    every pair it is in is then ``not_assessed`` with that reason.

    ``mask`` is the hard-region mask (`hard_regions.load_hard_regions`) or None when it could not be had;
    ``regions`` the capture kit's targets when the caller knows them (`read_regions`).
    """
    name = name or sample_dir.name
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    if not normalized.is_file():
        return SampleSites(name=name, sample_dir=sample_dir, source={},
                           refusal=f"the file of {name} has not been read yet")
    source = source_key(sample_dir)

    def refused(why: str) -> SampleSites:
        return SampleSites(name=name, sample_dir=sample_dir, source=source, refusal=why)

    found = resolve_species(species)
    if found.species is None or found.species.id != HUMAN_ID:
        return refused(f"{name} is given as {found.label}; relatedness is read on the 22 human autosomes only")
    build = read_parquet_build(sample_dir)
    if build is None or not build.assembly_label:
        return refused(f"{name} has no record of which reference its positions are on, so its positions cannot "
                       "be matched to another file's; prepare the sample again")
    if build.species:
        return refused(f"{name} was prepared as {build.species}; relatedness is read on the 22 human autosomes only")
    filtered_path = sample_dir / FILTERED_OUT_SITES_NAME
    if not filtered_path.is_file():
        return refused(f"{name} has no record of the positions its quality filter set aside, so a position "
                       "missing from it cannot be read as matching the reference; prepare the sample again")

    lf = pl.scan_parquet(normalized)
    depth = pl.col("DP").cast(pl.Float64) if "DP" in lf.collect_schema().names() else pl.lit(None, dtype=pl.Float64)
    scope, scope_reason = detect_callset_scope(lf.select("chrom", "start").unique().collect(), FLANK_BP)
    autosomal = lf.filter(pl.col("chrom").is_in(AUTOSOMES))
    gt = pl.col("GT").fill_null("").str.replace_all("|", "/", literal=True).str.split("/")
    first, second = gt.list.get(0, null_on_oob=True), gt.list.get(1, null_on_oob=True)
    alt = pl.col("alt").fill_null("")
    hom_ref = (first == "0") & (second == "0")
    one_alt = alt.is_in(list(_BASES)) & first.is_in(["0", "1"]) & second.is_in(["0", "1"])
    frame = autosomal.select(
        pl.col("chrom"), pl.col("start"),
        pl.col("ref").replace_strict(_BASES, default=0, return_dtype=pl.Int8).alias("ref"),
        pl.when(alt.is_in(list(_BASES))).then(alt.replace_strict(_BASES, default=0, return_dtype=pl.Int8))
        .otherwise(pl.lit(0, dtype=pl.Int8)).alias("alt"),
        ((gt.list.len() == 2) & pl.col("ref").is_in(list(_BASES)) & (hom_ref | one_alt)).alias("read"),
        ((first == "1").cast(pl.Int8) + (second == "1").cast(pl.Int8)).alias("dosage"),
        (pl.len().over("chrom", "start") == 1).alias("alone"),
        depth.alias("depth"),
    ).collect()
    # By chromosome number, not its text ("10" before "2"): the keys below must rise, every search relies on it.
    good = frame.filter(pl.col("read") & pl.col("alone")).sort(pl.col("chrom").cast(pl.UInt8), "start")
    unread = frame.filter(~(pl.col("read") & pl.col("alone"))).select("chrom", "start").unique()
    filtered = (pl.scan_parquet(filtered_path).select("chrom", "start").filter(pl.col("chrom").is_in(AUTOSOMES))
                .unique().collect())
    excluded = np.unique(np.concatenate([_site_key(unread), _site_key(filtered)]))
    keys = _site_key(good)
    dosage = good.get_column("dosage").to_numpy()
    usable = np.ones(len(keys), dtype=bool)
    if mask is not None and good.height:
        usable &= ~_in_regions(good, mask)
    if regions is not None and good.height:
        usable &= _in_regions(good, regions)
    single_base = int((dosage >= 0).sum())
    states_reference = bool(single_base and (dosage == 0).sum() / single_base >= STATES_REFERENCE_MIN_SHARE)
    median_depth = good.filter(pl.col("dosage") > 0).get_column("depth").median()
    hets, hom_alts = int((dosage == 1).sum()), int((dosage == 2).sum())
    het_hom_ratio = hets / hom_alts if hom_alts else None
    doubts: list[str] = []
    if median_depth is not None and median_depth < MIN_MEDIAN_DEPTH:
        doubts.append(f"{{name}}'s calls have a typical depth of {median_depth:.0f} reads (under "
                      f"{MIN_MEDIAN_DEPTH:.0f}), and a file that shallow misses variants")
    if median_depth is None and not states_reference:
        # Nothing says how deeply the file was read (a file that states its reference genotypes, an array, has
        # no depth to state and misses no call for want of it).
        doubts.append("{name} states no read depth, so whether it misses variants cannot be judged")
    if het_hom_ratio is not None and het_hom_ratio < MIN_HET_HOM_RATIO and not states_reference:
        doubts.append(f"{{name}} has {het_hom_ratio:.2f} heterozygous calls for each homozygous one (under "
                      f"{MIN_HET_HOM_RATIO:.1f}), as a file that misses heterozygous calls has")
    return SampleSites(
        median_depth=None if median_depth is None else float(median_depth), het_hom_ratio=het_hom_ratio,
        lifted_from=build.lifted_from or "", doubts=tuple(doubts),
        chip=bool(chip_refusal(sample_dir / VCF_FACET_NAME)),
        name=name, sample_dir=sample_dir, source=source, build=build.assembly_label, scope=scope,
        scope_reason=scope_reason, states_reference=states_reference, masked=mask is not None,
        in_regions=regions is not None, keys=keys, dosage=dosage, ref=good.get_column("ref").to_numpy(),
        alt=good.get_column("alt").to_numpy(), usable=usable, excluded=excluded,
    )


def with_mask(sample: SampleSites, mask: pl.DataFrame) -> SampleSites:
    """The sample with its sites inside the hard-region mask set aside. Applied after reading, so the mask is
    fetched only once a whole genome is among the samples (an exome or a test frame never asks the network)."""
    if sample.masked or not len(sample.keys):
        return replace(sample, masked=True)
    frame = pl.DataFrame({"chrom": (sample.keys >> np.uint64(32)).astype(np.uint8),
                          "start": (sample.keys & np.uint64(0xFFFFFFFF)).astype(np.uint32)}
                         ).with_columns(pl.col("chrom").cast(pl.String))
    return replace(sample, masked=True, usable=sample.usable & ~_in_regions(frame, mask))


def _positions_in(queries: np.ndarray, sorted_keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where each of ``queries`` sits in ``sorted_keys`` (sorted, unique), and whether it is there at all.

    A binary search per query: both arrays are sorted already, and `numpy.intersect1d` sorts their
    concatenation again, which for two genomes of 3.5 million sites was most of a pair's time.
    """
    if not len(sorted_keys):
        return np.zeros(len(queries), dtype=np.int64), np.zeros(len(queries), dtype=bool)
    at = np.minimum(np.searchsorted(sorted_keys, queries), len(sorted_keys) - 1)
    return at, sorted_keys[at] == queries


def _reads_absence(sample: SampleSites, other: SampleSites) -> bool:
    """Whether a position missing from ``sample`` may be read as homozygous reference in a pair with ``other``.

    Never for a file that states its reference genotypes. Always for a whole genome, and inside the capture
    regions when they were given. A file that is not a whole genome, with no regions: only beside another such
    file, read as if the two reached the same positions (one kit); beside a whole genome its silence means
    nothing, and the pair is read from its side alone (`pair_kinship`).
    """
    if sample.states_reference:
        return False
    if sample.in_regions or sample.scope == CallsetScope.WGS:
        return True
    return other.scope != CallsetScope.WGS and not other.states_reference


def classify(kinship: float, ibs0: float, clean: bool = True) -> Relation:
    """The relation KING's bounds give a kinship coefficient, parent and child told from siblings by ``ibs0``.

    A low ``ibs0`` is parent and child on any reading, since no error lowers it. A high one is full siblings
    only on a ``clean`` reading; on one that can only understate relatedness the same errors raise ``ibs0``, and
    the pair is ``first_degree``, the two not told apart."""
    if kinship > DUPLICATE_MIN:
        return "duplicate_or_identical_twin"
    if kinship > FIRST_DEGREE_MIN:
        if ibs0 < PARENT_CHILD_MAX_IBS0:
            return "parent_child"
        return "full_siblings" if clean else "first_degree"
    if kinship > SECOND_DEGREE_MIN:
        return "second_degree"
    if kinship > THIRD_DEGREE_MIN:
        return "third_degree"
    return "unrelated"


def _understated(a: SampleSites, b: SampleSites) -> list[str]:
    """Why the pair's reading can only make the two look less related than they are, apart from how the pair
    itself was read (`pair_kinship` adds that); empty for a clean reading."""
    why = [d.format(name=s.name) for s in (a, b) for d in s.doubts]
    for s in (a, b):
        if s.chip:
            why.append(f"{s.name} is a genotyping-chip export, read only at the positions it tested; a chip states "
                       "no depth or quality, so its miscalls cannot be judged from the file")
        if s.lifted_from and not s.states_reference:      # a file that states its reference is silent where a row is lost
            why.append(f"{s.name} was lifted from {s.lifted_from}: positions the lift could not carry are missing "
                       "from it and are read as matching the reference")
    if not (a.masked and b.masked):
        why.append("the hard-region mask was not available, so positions callers often miss were read too")
    return why


def _region_words(a: SampleSites, b: SampleSites, one_sided: Optional[SampleSites]) -> str:
    if a.in_regions:
        return "the regions given for the capture kit"
    if one_sided is not None:
        return f"the positions {one_sided.name} differs from the reference at"
    if a.states_reference or b.states_reference:
        return "the positions a file that states its reference genotypes has a record at"
    if a.scope == CallsetScope.WGS and b.scope == CallsetScope.WGS:
        return ("the autosomes outside hard-to-read regions" if a.masked
                else "the autosomes (the hard-region mask was not available)")
    return "the positions either file has a call at, read as if both files reached the same positions"


def pair_kinship(a: SampleSites, b: SampleSites, min_sites: int = MIN_SITES) -> PairKinship:
    """KING-robust kinship of two prepared samples (the module docstring has the reading of a missing site).

    Where only one of the two files can be read at the positions the other varies at (an exome beside a whole
    genome, with no capture regions), the pair is read **from one side**: on the positions the exome varies at,
    where the genome is known everywhere. The counts the other side would give (the genome's heterozygous sites
    and homozygous alternate sites where the exome matches the reference) are taken to equal this side's, which
    holds for two people of like heterozygosity and makes the estimator
    ``(N_het,het - 4 * N_opposite) / (2 * H)``; the result says so.
    """
    started = time.monotonic()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def not_assessed(why: str) -> PairKinship:
        return PairKinship(a=a.name, b=b.name, status="not_assessed", reason=why, computed_at=now,
                           seconds=round(time.monotonic() - started, 3))

    for sample in (a, b):
        if sample.refusal:
            return not_assessed(sample.refusal)
    if a.build != b.build:
        return not_assessed(f"{a.name} is on {a.build or 'an unnamed reference'} and {b.name} on "
                            f"{b.build or 'an unnamed reference'}; positions of different references cannot be matched")

    at_b_of_a, in_b = _positions_in(a.keys, b.keys)
    at_a, at_b = np.flatnonzero(in_b), at_b_of_a[in_b]
    da, db = a.dosage[at_a], b.dosage[at_b]
    # One site, one pair of alleles: a different reference, or two different alternates both carried, is another
    # variant at the same position and is left out.
    same = (a.ref[at_a] == b.ref[at_b]) & ((da == 0) | (db == 0) | (a.alt[at_a] == b.alt[at_b]))
    both = same & a.usable[at_a] & b.usable[at_b]
    da, db = da[both], db[both]

    def alone(own: SampleSites, other: SampleSites, at_own: np.ndarray) -> np.ndarray:
        """The dosages of ``own``'s varying sites that ``other`` is silent at and may be read as reference at."""
        only = np.ones(len(own.keys), dtype=bool)
        only[at_own] = False
        only &= own.usable & (own.dosage > 0)
        if not _reads_absence(other, own):
            return np.empty(0, dtype=own.dosage.dtype)
        # Never where the other file has a record that is not read: set aside by the filter, an indel, a no-call.
        return own.dosage[only][~_positions_in(own.keys[only], other.excluded)[1]]

    alone_a, alone_b = alone(a, b, at_a), alone(b, a, at_b)
    het_both = int(((da == 1) & (db == 1)).sum())
    het_a = int((da == 1).sum() + (alone_a == 1).sum())
    het_b = int((db == 1).sum() + (alone_b == 1).sum())
    # Homozygous alternate in one, reference in the other, by which of the two carries the alternate.
    opposite_a = int(((da == 2) & (db == 0)).sum() + (alone_a == 2).sum())
    opposite_b = int(((da == 0) & (db == 2)).sum() + (alone_b == 2).sum())
    both_vary = int(((da > 0) & (db > 0)).sum())
    # Can the pair be seen where A varies and B matches the reference, and the other way round?
    sees_b_reference = b.states_reference or _reads_absence(b, a)
    sees_a_reference = a.states_reference or _reads_absence(a, b)
    notes = _understated(a, b)
    one_sided: Optional[SampleSites] = None

    if sees_a_reference and sees_b_reference:
        opposite = opposite_a + opposite_b
        sites = int(((da > 0) | (db > 0)).sum()) + len(alone_a) + len(alone_b)
        smaller = min(het_a, het_b)
        kinship = ((het_both - 2 * opposite) / (2 * smaller) + 0.5 - (het_a + het_b) / (4 * smaller)) if smaller else 0.0
        informative = sites
        if (a.scope != CallsetScope.WGS and b.scope != CallsetScope.WGS and not a.in_regions
                and not (a.states_reference or b.states_reference)):
            notes.append("neither file is a whole genome and no capture regions were given, so the two were read as "
                         "if they reached the same positions; files of two different capture kits look less "
                         "related than they are")
    elif sees_a_reference or sees_b_reference:
        one_sided = a if sees_b_reference else b
        own_het = het_a if one_sided is a else het_b
        own_opposite = opposite_a if one_sided is a else opposite_b
        own_alone = alone_a if one_sided is a else alone_b
        opposite, smaller = own_opposite, own_het
        sites = both_vary + len(own_alone)
        kinship = (het_both - 4 * own_opposite) / (2 * own_het) if own_het else 0.0
        # On the scale of a pair read from both sides: as many sites again where only the other varies.
        informative = both_vary + 2 * len(own_alone)
        opposite_for_share = 2 * own_opposite
        other = b if one_sided is a else a
        notes.append(f"{one_sided.name} is not a whole genome and {other.name} "
                     f"{'states its own reference genotypes' if other.states_reference else 'is'}, so the pair was "
                     f"read only at the positions {one_sided.name} differs from the reference at; the estimate "
                     "assumes the two people are about equally heterozygous")
    else:
        return not_assessed(f"neither {a.name} nor {b.name} says where it matches the reference at the positions "
                            "the other varies at, so only the positions both vary at are known, which cannot "
                            "tell relatives from strangers")

    if sites < min_sites or not smaller:
        return not_assessed(
            f"only {sites:,} sites could be read in both files (at least {min_sites:,} are needed), on "
            f"{_region_words(a, b, one_sided)}")
    ibs0 = (opposite_for_share if one_sided is not None else opposite) / informative
    if kinship < IMPLAUSIBLE_KINSHIP:
        return not_assessed(
            f"the two files differ at more positions than any two people do (kinship {kinship:.2f} over {sites:,} "
            "sites): they do not describe the same positions. Check that both are on the same reference build and "
            "name their chromosomes alike")
    doubted = [d.format(name=s.name) for s in (a, b) for d in s.doubts]
    if doubted and kinship <= FIRST_DEGREE_MIN:
        return not_assessed(
            f"{'; '.join(doubted)}. Relatives then look less related than they are, so a low estimate (kinship "
            f"{kinship:.2f}) says nothing about these two")
    lower_bound = bool(notes)
    relation = classify(kinship, ibs0, clean=not lower_bound)
    return PairKinship(
        a=a.name, b=b.name, status="computed", kinship=round(kinship, 4), ibs0=round(ibs0, 5), relation=relation,
        relation_words=RELATION_WORDS[relation], sites=sites, het_a=het_a, het_b=het_b, het_both=het_both,
        opposite_homozygous=opposite, region=_region_words(a, b, one_sided), lower_bound=lower_bound, notes=notes,
        computed_at=now,
        seconds=round(time.monotonic() - started, 3),
    )




# --- The cache: one file per pair, under the first sample's folder -------------------------------------------------


def _ordered(a: Path, b: Path) -> tuple[Path, Path]:
    first, second = sorted((a.resolve(), b.resolve()), key=str)
    return first, second


def pair_cache_path(a: Path, b: Path) -> Path:
    """Where the pair's result is kept: under the sample whose folder sorts first, named after the other's
    folder (its parent and name, with a short hash of the whole path so two folders of one name never meet)."""
    first, second = _ordered(a, b)
    digest = hashlib.sha256(str(second).encode("utf-8")).hexdigest()[:8]
    return first / KINSHIP_DIR_NAME / f"{second.parent.name}__{second.name}.{digest}.json"


def _cache_key(a: Path, b: Path) -> Optional[dict]:
    first, second = _ordered(a, b)
    if not all((d / NORMALIZED_PARQUET_NAME).is_file() for d in (first, second)):
        return None
    return {"version": KINSHIP_VERSION, "first": source_key(first), "second": source_key(second)}


#: The names a stored pair's text carries in place of the samples': whoever reads it puts its own in.
FIRST_NAME, SECOND_NAME = "{first}", "{second}"


def _named(pair: PairKinship, first_is_a: bool, a_name: str, b_name: str) -> PairKinship:
    """The stored pair (kept first sample, second sample, under `FIRST_NAME` and `SECOND_NAME`) as the caller's
    (a, b), every text under the caller's names."""
    first, second = (a_name, b_name) if first_is_a else (b_name, a_name)

    def say(text: str) -> str:
        return text.replace(FIRST_NAME, first).replace(SECOND_NAME, second)

    update: dict = {"a": a_name, "b": b_name, "reason": say(pair.reason), "region": say(pair.region),
                    "notes": [say(n) for n in pair.notes]}
    if not first_is_a:
        update |= {"het_a": pair.het_b, "het_b": pair.het_a}
    return pair.model_copy(update=update)


def stored_pair(a: Path, b: Path, a_name: Optional[str] = None, b_name: Optional[str] = None) -> PairKinship:
    """What is stored for the pair and still describes both files, else ``not_computed``. Computes nothing, and
    never raises for what it finds: a file cut short or of an older shape is a pair not computed."""
    a_name, b_name = a_name or a.name, b_name or b.name
    path, key = pair_cache_path(a, b), _cache_key(a, b)
    if key is not None and path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if stored.get("key") == key:
                first, _ = _ordered(a, b)
                return _named(PairKinship.model_validate(stored["pair"]), first == a.resolve(), a_name, b_name)
        except (ValueError, KeyError, AttributeError, OSError):  # ValueError: JSON cut short, or another shape
            pass
    return PairKinship(a=a_name, b=b_name, status="not_computed",
                       reason="" if key is not None else "a sample's file has not been read yet")


def _store(first: SampleSites, second: SampleSites, pair: PairKinship) -> None:
    """Keep a pair's result, computed as (first, second) under `FIRST_NAME` and `SECOND_NAME`. A pair that names
    a sample not prepared has no key and is not kept."""
    key = _cache_key(first.sample_dir, second.sample_dir)
    if key is None:
        return
    path = pair_cache_path(first.sample_dir, second.sample_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"key": key, "pair": pair.model_dump()}, indent=1), encoding="utf-8")
    tmp.replace(path)


def cohort_kinship(sample_dirs: list[Path], names: Optional[list[str]] = None,
                   species: Optional[list[Optional[str]]] = None, regions: Optional[pl.DataFrame] = None,
                   force: bool = False, mask: Optional[pl.DataFrame] = None,
                   load_mask: bool = True) -> list[PairKinship]:
    """Every pair of ``sample_dirs``, in order, from the cache where it still describes both files, else computed
    and stored. Each sample is read once, and only when a pair of it is missing.

    ``regions`` (a capture kit's targets) changes the answer, so a run with them neither reads nor writes the
    cache. The hard-region mask is ``mask`` when given, else loaded (and fetched on first use) once a pair has to
    be computed, unless ``load_mask`` is false; without it every pair is a lower bound (`_understated`).

    A pair is computed in the order its folders sort and under placeholder names, so what is stored reads the
    same whoever asks and carries no caller's names; `_named` puts this caller's in.
    """
    names = names or [d.name for d in sample_dirs]
    species = species or [None] * len(sample_dirs)
    if not (len(names) == len(species) == len(sample_dirs)):
        raise ValueError("one name and one species per sample folder")
    use_cache = regions is None and not force
    pairs: dict[tuple[int, int], PairKinship] = {}
    todo: list[tuple[int, int]] = []
    for i, j in combinations(range(len(sample_dirs)), 2):
        found = stored_pair(sample_dirs[i], sample_dirs[j], names[i], names[j]) if use_cache else None
        if found is not None and found.status != "not_computed":
            pairs[(i, j)] = found
        else:
            todo.append((i, j))
    if todo:
        with start_action(action_type="kinship", pairs=len(todo), samples=len(sample_dirs)):
            needed = sorted({k for pair in todo for k in pair})
            prepared = {k: prepare_sample(sample_dirs[k], names[k], species[k], regions=regions) for k in needed}
            readable = [p for p in prepared.values() if not p.refusal]
            if mask is None and load_mask and readable:
                mask, _ = load_hard_regions()
            if mask is not None:
                prepared = {k: with_mask(p, mask) for k, p in prepared.items()}
            for i, j in todo:
                if prepared[i].refusal or prepared[j].refusal:
                    # A sample's own refusal (its species, a record it lacks) is not the pair's and may be put
                    # right without the file changing, so it is not kept.
                    pairs[(i, j)] = pair_kinship(prepared[i], prepared[j])
                    continue
                i_first = _ordered(sample_dirs[i], sample_dirs[j])[0] == sample_dirs[i].resolve()
                first, second = (prepared[i], prepared[j]) if i_first else (prepared[j], prepared[i])
                pair = pair_kinship(replace(first, name=FIRST_NAME), replace(second, name=SECOND_NAME))
                if regions is None:
                    _store(first, second, pair)
                pairs[(i, j)] = _named(pair, i_first, names[i], names[j])
    return [pairs[key] for key in combinations(range(len(sample_dirs)), 2)]


# --- The estimate beside the labels ---------------------------------------------------------------------------------


class LabelledPair(BaseModel):
    """One pair as the API and the report show it: what the DNA says, what the labels say, and whether they agree."""

    a: str
    b: str
    status: Literal["computed", "not_assessed", "not_computed"]
    reason: str = ""
    estimated_relation: Optional[Relation] = None
    estimated_relation_words: str = ""
    kinship: Optional[float] = None
    ibs0: Optional[float] = None
    sites: int = 0
    expected_relation: Optional[Relation] = None
    expected_relation_words: str = ""
    expected_from: ExpectedFrom = ""
    agreement: Agreement = "no_label"
    agreement_words: str = ""
    region: str = ""
    lower_bound: bool = Field(False, description="The estimate can only understate relatedness (reasons in notes)")
    notes: list[str] = Field(default_factory=list)
    computed_at: Optional[str] = None


def with_labels(pairs: list[PairKinship], sample_ids: list[str],
                labels: Mapping[str, FamilyLabels]) -> list[LabelledPair]:
    """Each estimated pair beside the relation the samples' family labels imply (`family.expected_relation`).

    ``pairs`` are every pair of ``sample_ids`` in `itertools.combinations` order, as `cohort_kinship` returns
    them; ``labels`` are keyed by sample id, the form a pedigree link names a sample in.
    """
    out: list[LabelledPair] = []
    for pair, (a_id, b_id) in zip(pairs, combinations(sample_ids, 2), strict=True):
        expected = expected_relation(a_id, b_id, labels)
        verdict, words = agreement(expected.relation, pair.relation if pair.status == "computed" else None,
                                   pair.lower_bound, pair.ibs0)
        out.append(LabelledPair(
            a=pair.a, b=pair.b, status=pair.status, reason=pair.reason, estimated_relation=pair.relation,
            estimated_relation_words=pair.relation_words, kinship=pair.kinship, ibs0=pair.ibs0, sites=pair.sites,
            expected_relation=expected.relation,
            expected_relation_words=RELATION_WORDS[expected.relation] if expected.relation else "",
            expected_from=expected.source, agreement=verdict, agreement_words=words, region=pair.region,
            lower_bound=pair.lower_bound, notes=pair.notes, computed_at=pair.computed_at,
        ))
    return out
