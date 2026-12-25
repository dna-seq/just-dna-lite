"""Simulated families for the kinship tests: founders drawn from allele frequencies, children by meiosis with
crossovers, each person written as a sample folder the way normalization leaves one.

The truth is the simulation's own: who descends from whom, and for two children the share of the genome they
inherited identically (their realised kinship), counted from the crossovers drawn.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME, VCF_FACET_NAME
from just_dna_pipelines.kinship import NORMALIZED_PARQUET_NAME

BASES = np.array(["A", "C", "G", "T"])
CHROMOSOMES = 22
CHROMOSOME_LENGTH = 3_000_000
#: A hard-region mask no simulated site lies in: a pair read with it is read "with the mask", as an installation
#: that has fetched the real one reads it, and nothing is left out.
NO_HARD_REGIONS = pl.DataFrame({"chrom": [str(c) for c in range(1, CHROMOSOMES + 1)],
                                "region_start": [-10] * CHROMOSOMES, "region_end": [-5] * CHROMOSOMES},
                               schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})


@dataclass(frozen=True)
class Genome:
    """The sites every simulated person is typed at: sorted within each chromosome, written in the order a
    normalized file has them (chromosomes as text: 1, 10, 11, ... 2, 20, ...)."""

    chrom: np.ndarray      # 1..22
    start: np.ndarray
    ref: np.ndarray
    alt: np.ndarray
    frequency: np.ndarray

    @property
    def sites(self) -> int:
        return len(self.chrom)


@dataclass(frozen=True)
class Person:
    haplotypes: np.ndarray                 # (2, sites) of 0/1
    origin: Optional[np.ndarray] = None    # (2, sites): which of the father's, the mother's haplotypes each site came from

    @property
    def dosage(self) -> np.ndarray:
        return self.haplotypes.sum(axis=0).astype(np.int8)


def make_genome(rng: np.random.Generator, sites: int) -> Genome:
    chrom = np.sort(rng.integers(1, CHROMOSOMES + 1, size=sites))
    start = np.empty(sites, dtype=np.uint32)
    for c in range(1, CHROMOSOMES + 1):
        here = chrom == c
        start[here] = np.sort(rng.choice(CHROMOSOME_LENGTH, size=int(here.sum()), replace=False)) + 1
    ref = rng.integers(0, 4, size=sites)
    alt = (ref + rng.integers(1, 4, size=sites)) % 4
    # Mostly rare alternates with a tail of common ones, as in a person's genome.
    frequency = np.clip(rng.beta(0.6, 1.6, size=sites), 0.02, 0.98)
    return Genome(chrom=chrom, start=start, ref=BASES[ref], alt=BASES[alt], frequency=frequency)


def founder(rng: np.random.Generator, genome: Genome) -> Person:
    return Person(haplotypes=(rng.random((2, genome.sites)) < genome.frequency).astype(np.int8))


def _gamete(rng: np.random.Generator, genome: Genome, parent: Person) -> tuple[np.ndarray, np.ndarray]:
    """One haplotype passed on, with which of the parent's two each site came from (crossovers per chromosome)."""
    source = np.empty(genome.sites, dtype=np.int8)
    for c in range(1, CHROMOSOMES + 1):
        here = np.flatnonzero(genome.chrom == c)
        cuts = np.sort(rng.integers(1, CHROMOSOME_LENGTH, size=rng.poisson(1.5)))
        segment = np.searchsorted(cuts, genome.start[here])
        source[here] = (rng.integers(0, 2) + segment) % 2
    return parent.haplotypes[source, np.arange(genome.sites)], source


def child(rng: np.random.Generator, genome: Genome, father: Person, mother: Person) -> Person:
    paternal, from_father = _gamete(rng, genome, father)
    maternal, from_mother = _gamete(rng, genome, mother)
    return Person(haplotypes=np.stack([paternal, maternal]), origin=np.stack([from_father, from_mother]))


def realised_sibling_kinship(a: Person, b: Person) -> float:
    """Two full siblings' kinship as drawn: the mean number of parental haplotypes they share, over four."""
    shared = (a.origin[0] == b.origin[0]).astype(int) + (a.origin[1] == b.origin[1]).astype(int)
    return float(shared.mean()) / 4


def write_sample(folder: Path, genome: Genome, person: Person, *, all_sites: bool = False,
                 keep: Optional[np.ndarray] = None, filtered_out: Optional[np.ndarray] = None,
                 build: Optional[str] = "GRCh38", facet: bool = True, depth: Optional[int] = 30,
                 lifted_from: Optional[str] = None, input_kind: Optional[str] = None) -> Path:
    """A sample folder as normalization leaves it: the normalized parquet, the positions the quality filter set
    aside, and just-vcf's record of the build.

    Variant-only unless ``all_sites`` (then every site has a record, the reference ones as ``0/0``). ``keep``
    limits the file to those sites (an exome's targets); ``filtered_out`` sites are left out of the parquet and
    written to the filter's record instead. ``depth`` is every call's FORMAT/DP (None: the file states none);
    ``lifted_from`` marks the file as lifted from that build.
    """
    folder.mkdir(parents=True, exist_ok=True)
    dosage = person.dosage
    written = np.ones(genome.sites, dtype=bool) if all_sites else dosage > 0
    if keep is not None:
        written &= keep
    dropped = np.zeros(genome.sites, dtype=bool) if filtered_out is None else filtered_out & written
    written &= ~dropped
    gt = np.array(["0/0", "0/1", "1/1"])[dosage]

    def frame(mask: np.ndarray) -> pl.DataFrame:
        return pl.DataFrame({
            "chrom": genome.chrom[mask].astype(str), "start": genome.start[mask].astype(np.uint32),
            "ref": genome.ref[mask], "alt": genome.alt[mask], "GT": gt[mask],
            **({} if depth is None else {"DP": np.full(int(mask.sum()), depth, dtype=np.int32)}),
        }).sort("chrom", "start")

    frame(written).write_parquet(folder / NORMALIZED_PARQUET_NAME)
    frame(dropped).select("chrom", "start").write_parquet(folder / FILTERED_OUT_SITES_NAME)
    if facet:
        record = {"assembly_label": build, **({"lifted_from": lifted_from} if lifted_from else {}),
                  **({"input_kind": input_kind} if input_kind else {})}
        (folder / VCF_FACET_NAME).write_text(json.dumps(record), encoding="utf-8")
    return folder
