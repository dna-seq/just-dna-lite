"""Reference-genotype restoration: report the rows a variant-only callset cannot supply.

A module may author a row whose genotype *is* the reference genotype — `G/G` where `ref` is `G`.
Our `lactose_tolerance` module states exactly that for rs4988235 ("adult-type hypolactasia"), and it
is the most common result worldwide. A variant-only callset emits no record where the sample matches
the reference, so such a row can never match and the reader is told "no variants found" instead of
being told their result.

**Whether a hom-ref row is reachable is a property of the callset, not of the module** — a gVCF
carries the reference block, an array genotypes every probe, a variant-only VCF carries nothing. So
the module cannot mark these rows and must not try; the decision is the annotator's, which is what
this module implements.

The design is `just-prs`'s, which solved the same problem for absent PGS scoring loci
(`just_prs.reference_allele`, `just_prs.prs.RestorationScope`). Three properties are taken directly:

- **Restoration is scoped to a position set the embedder supplies**, never applied blanket-wide.
  `RestorationScope` explicitly admits a custom `(chrom, pos)` set and names just-dna-lite as the
  embedder that would inject one. A module's authored hom-ref sites are that set, and they are tiny
  (2 for `lactose_tolerance`, 193 rows for `longevitymap`).
- **Provenance is a tri-state carried on the row**, never a boolean and never silent.
  `just_prs.reference_allele.RefSource` is `panel | fasta | unresolved`; ours is the `evidence`
  column below.
- **A case that cannot be established stays unestablished** rather than being filled with a plausible
  value — the rule behind that library's refusal to stand a single FASTA base in for an indel's REF.

Where we deliberately diverge from `just-prs`: `compute_prs` fills hom-ref for *every* absent locus
with a known reference allele, with no locality gate. That is sound for a polygenic score, where one
wrong locus among thousands moves the total by a rounding error. It is not sound here, where one
restored row becomes one rendered sentence about a person. **Absence is hom-ref or absence of
coverage, and a variant-only VCF cannot tell them apart** — so we additionally require local evidence
that the callset reached the neighbourhood (`max_flank_bp`), and we label every restored row so the
report can render it as inferred rather than observed.

That flanking test is coarse and is not a callability proof: it shows the caller emitted records near
the site, not that this base was covered at depth. The rigorous answer is the format's
`requires_callable` / `callable_from` (RM6) evaluated against a gVCF's `MIN_DP` with interval
containment, and those columns are unpopulated across our whole corpus. Until they are populated this
is the strongest honest gate available, which is why the evidence column exists and why the report
must never merge the two categories.

`requires_callable` is honoured through the hard-region mask (`hard_regions.py`). On a whole-genome
callset a site the caller did not emit is homozygous reference in all but a small, mappable-in-advance
share of the genome: segmental duplications and low-mappability sequence, where reads cannot be placed
and the caller emits nothing whatever the sample carries. So a site is restored only when all three
hold — the callset is WGS, the site lies **outside** GIAB's low-mappability + segdup union, and a call
sits within the flank — and together those are the callability evidence a `requires_callable=True` row
asks for. Inside the mask nothing is restored, flagged or not. When the mask cannot be loaded the old
rule applies: `requires_callable=True` rows are withheld and the flank gate stands alone. This is the
first-order version of a probabilistic answer (per-base population coverage), not the last word.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Optional

import polars as pl
from just_dna_format.vrs import normalize_chrom
from just_prs.prs import GenotypeInputMode

from just_dna_pipelines.annotation.indel_spelling import Respellings
from just_dna_pipelines.annotation.hard_regions import (
    IN_HARD_REGION,
    load_hard_regions,
    mark_hard_regions,
)
from just_dna_pipelines.input_formats import input_kind_of_record

# Column names added to an annotated parquet by this module. Held here so the report and the
# manifest agree with the engine on one spelling.
EVIDENCE_COLUMN: str = "genotype_evidence"
FLANK_COLUMN: str = "restored_flank_bp"

#: The row carries a genotype the caller actually emitted.
EVIDENCE_CALLED: str = "called"
#: The row carries the reference genotype, inferred from the absence of any record at the site in a
#: callset that only records differences from the reference.
EVIDENCE_RESTORED: str = "restored_hom_ref"


class CallsetScope(StrEnum):
    """How much of the genome the callset attempted to call.

    This is the gate that ``GenotypeInputMode`` alone cannot supply, and it is the difference
    between a sound inference and a fabricated one. On a **whole-genome** callset, absence at a
    site means the caller looked and found nothing to report. On an **exome or gene panel**, the
    overwhelming majority of the genome was never captured, so absence carries no information at
    all — and the per-site flanking test is actively misleading there, because exonic variants
    cluster densely enough that an uncaptured intronic site a few kb away still has a neighbour.
    """

    WGS = "wgs"
    #: Exome, gene panel, or an array export — absence is uninformative outside the targeted set.
    TARGETED = "targeted"


#: A human WGS callset carries ~4.3–4.7M sites (measured across every sample in this repo). An exome
#: carries ~50–100k and a gene panel far fewer, so this sits ~4x below the WGS floor and ~10x above
#: the exome ceiling — far from either boundary rather than tuned to one file.
MIN_WGS_SITES: int = 1_000_000

#: Fraction of the callset's own span that lies within one ``max_flank_bp`` of some call — i.e. the
#: share of the genome where the per-site flanking test would pass. Deliberately the *same question*
#: that test asks, applied genome-wide, so the two gates are one rule at two scales rather than two
#: unrelated heuristics.
#:
#: Measured at **0.942–0.950** on all four WGS samples in this repo (the shortfall is centromeres and
#: assembly gaps, which no caller reaches), against **0.21** for a synthetic clustered callset of the
#: same order of magnitude in site count. 0.75 sits far from both.
#:
#: A percentile of the gap distribution was tried first and rejected: a callset of dense clusters far
#: apart — 20 calls 50 bp apart every 100 kb — puts 95% of its gaps at 50 bp, so p90 reports it as
#: dense while 79% of the genome is nowhere near a call. Breadth is not fooled by that shape because
#: it weights a gap by its length instead of counting it once.
MIN_WGS_BREADTH: float = 0.75

#: Written by ``user_vcf_normalized`` beside ``user_vcf_normalized.parquet``: the ``(chrom, start)`` of
#: every record the quality filter dropped, so restoration can tell "the caller rejected its call here"
#: from "the caller emitted nothing here" (GitHub issue 39). Always written, empty when nothing was
#: dropped; a normalized parquet without it predates the record.
FILTERED_OUT_SITES_NAME = "user_vcf_filtered_out_sites.parquet"
# The dropped records themselves, with the caller's own numbers, beside the positions above: a page can then say
# "a weak reading was set aside here: quality 12.4, 8 of 33 reads" instead of only "no reading" (Anton, 2026-12-24:
# the caller's confidence is essential; a medical geneticist asks for it first). Never read as a call.
FILTERED_OUT_CALLS_NAME = "user_vcf_filtered_out_calls.parquet"
# The columns of a dropped record carried into a module's unread-positions file, each prefixed `dropped_`.
DROPPED_CALL_COLUMNS: tuple[str, ...] = ("ref", "alt", "qual", "filter", "GT", "GQ", "DP", "AD")

#: What just-vcf says about the normalized file (`normalization.normalize_vcf` writes it beside the
#: parquet). Its `absence_means` is read before anything is restored: `blocks` means the file states its
#: reference stretches as blocks, so an absent position is a no-call, never a reference one.
VCF_FACET_NAME = "user_vcf_facet.json"

#: `absence_means` values under which an absent position may be read as reference (restoration's own
#: scope and flank gates still apply). just-vcf's `weak_reference` and `reference` say so; `unknown`
#: leaves the question to the callset measurements below, as before just-vcf read the file. `blocks`
#: is refused: a gVCF's gaps between blocks are positions nobody called.
ABSENCE_ALLOWS_RESTORATION = frozenset({"weak_reference", "reference", "unknown"})

#: Why restoration is off for a prepared copy whose record names no build (GitHub issue 54): no contig lengths, no
#: reference line, and it was normalized before the rows were asked (`build_from_rows`, normalization version 10,
#: GitHub issue 57), so it was read as GRCh38 without proof. A GRCh37 file read so has nothing at the GRCh38 places,
#: and restoration filled them with the reference letters: APOE e4/e4 was shown as e3/e3. Since version 10 such a
#: file's build is told from its rows or the file is refused, so only an older record meets this. Worded for a
#: reader too: a comparison prints it in the person's column head.
BUILD_UNKNOWN_REFUSAL = (
    "the file does not say which human reference build it is on (its header names no chromosome lengths and no "
    "reference), and it was read as GRCh38 without proof, so a place it leaves out may be one it holds on another build"
)

#: `clin_sig` tiers that assert a variant allele causes disease; a hom-ref row carrying one is never
#: restored (`hom_ref_rows`).
PATHOGENIC_TIERS = frozenset({"pathogenic", "likely_pathogenic"})

#: Scaffolds, alt contigs and decoys carry a handful of calls each and would skew the gap
#: distribution, so density is measured on the primary assembly only.
_PRIMARY_CONTIG = r"^(?:\d+|X|Y|MT)$"


@dataclass(frozen=True)
class RestorationContext:
    """Everything restoration needs about *this sample*, computed once for all modules.

    ``called_sites`` is the sample's ``(chrom, start)`` sorted by ``start`` within ``chrom``, which
    is what the flanking test joins against. Building it once matters: it is a 4.3M-row frame on a
    WGS genome and there are twelve modules in a normal run.
    """

    called_sites: pl.DataFrame
    mode: GenotypeInputMode
    scope: CallsetScope
    scope_reason: str
    max_flank_bp: int
    # The GIAB low-mappability + segdup mask (hard_regions.py), or None when it was not loaded — on
    # a callset that cannot restore anyway, or when it could not be provisioned (the reason says).
    hard_regions: Optional[pl.DataFrame] = None
    hard_regions_reason: str = ""
    # Positions the caller emitted that our quality filter then dropped (`user_vcf_normalized` keeps
    # them in FILTERED_OUT_SITES_NAME beside the parquet). They are absent from ``called_sites`` but
    # were seen: a rejected `0/1` is not evidence of `0/0`, so they are never restored (GitHub issue
    # 39). They do not count as coverage for the flank or the scope; only passing calls do.
    filtered_out_sites: Optional[pl.DataFrame] = None
    # Non-empty when the parquet was filtered but no record of what the filter dropped exists (one
    # normalized before that record was kept). Restoration is then off, with this as the reason.
    filtered_out_unknown: str = ""
    # Non-empty when the file itself says an absent position is not reference (just-vcf's
    # `absence_means`, VCF_FACET_NAME), or when that record is missing. Restoration is then off.
    absence_refused: str = ""
    # Non-empty for a sample of a species restoration is not built for (`species.capability_refusal`): the
    # mask is GIAB's for the human GRCh38, and the whole-genome thresholds (`MIN_WGS_SITES`,
    # `MIN_WGS_BREADTH`) and the primary contigs were measured on human callsets alone. Restoration is then
    # off, never run under the "mask unavailable" rule: that rule is the human one without its mask, and no
    # callset of another species has been measured against it.
    species_refused: str = ""
    # Non-empty for a genotyping-chip export (`chip_refusal`): the file lists the positions the chip tested,
    # reference genotypes included, so a position it does not list was not tested, and nothing is inferred
    # there. Coverage then says `not_on_chip`, never `restoration_off`: the reason is the chip, not a gate.
    chip_refused: str = ""
    # Positions where the file itself gives the reference genotype as a record (`reference_genotype_expr`):
    # every other row of a chip export, the `0/0` records of a VCF that writes them. A module with no row for
    # the reference genotype there has nothing to say, which coverage counts as `reference_genotype`, apart
    # from a genotype the module does not know (`other_genotype`). None when the frame cannot say (no `ref`).
    reference_sites: Optional[pl.DataFrame] = None
    # Positions where the file has a record and no complete reading in any of them (`./.`, `./1`): coverage counts
    # them as `no_reading`, never as a genotype the module does not know. They stay in ``called_sites``, so
    # nothing is ever inferred there. None when the frame carries no genotype.
    no_reading_sites: Optional[pl.DataFrame] = None

    @property
    def enabled(self) -> bool:
        """Both gates must pass, and they answer different questions.

        ``mode`` answers *does this callset omit reference-matching sites* — an ``ALL_SITES`` input
        already carries the reference genotype as a record, so restoring would duplicate a row the
        caller supplied, without the caller's depth behind it.

        ``scope`` answers *does absence mean anything here* — see :class:`CallsetScope`.

        There is deliberately **no configuration flag beside these two**. Whether a hom-ref row can
        be inferred is a fact about the callset, and the callset is in front of us; a default would
        only be a guess at what these two already measure, and a wrong one would either fabricate
        rows on an exome or withhold real results on a genome.
        """
        return (
            self.mode == GenotypeInputMode.VARIANT_ONLY
            and self.scope == CallsetScope.WGS
            and not self.filtered_out_unknown
            and not self.absence_refused
            and not self.species_refused
            and not self.chip_refused
        )

    @property
    def emitted_sites(self) -> pl.DataFrame:
        """Every position the caller emitted a record at: the passing calls plus the filtered-out."""
        if self.filtered_out_sites is None or not self.filtered_out_sites.height:
            return self.called_sites
        return pl.concat([self.called_sites, self.filtered_out_sites.select("chrom", "start")]).unique()


def _coverage_breadth(primary: pl.DataFrame, max_flank_bp: int) -> float:
    """Share of the callset's span that lies within one flank of a call.

    Each inter-call gap contributes at most ``2 * max_flank_bp`` — one flank reaching forward from
    the call before it and one reaching back from the call after — so a gap longer than that counts
    only the part a site could actually be restored in. Divided by the span the callset spreads over,
    that is the probability an arbitrary position in this callset passes the per-site flanking test.
    """
    gaps = primary.with_columns(
        pl.col("start").cast(pl.Int64).diff().over("chrom").alias("_gap")
    )
    covered = gaps.select(
        pl.min_horizontal(pl.col("_gap"), pl.lit(2 * max_flank_bp)).sum()
    ).item()
    span = (
        primary.group_by("chrom")
        .agg((pl.col("start").max() - pl.col("start").min()).cast(pl.Int64).alias("_span"))
        .select(pl.col("_span").sum())
        .item()
    )
    if not span:
        return 0.0
    return float(covered or 0) / float(span)


def detect_callset_scope(
    called_sites: pl.DataFrame, max_flank_bp: int
) -> tuple[CallsetScope, str]:
    """Classify a sorted ``(chrom, start)`` frame as whole-genome or targeted, and say why.

    Two signals, both cheap on a frame the caller has already sorted, and both chosen so that WGS and
    a targeted callset sit far from the threshold rather than either side of a tuned one: how many
    sites were called at all, and what share of the span is near a call.

    Returns ``(scope, reason)`` — the reason is logged and carried, because "we did not restore"
    with no explanation is the silent-zero failure this whole area keeps producing.
    """
    primary = called_sites.filter(pl.col("chrom").str.contains(_PRIMARY_CONTIG))
    sites = primary.height
    if sites < MIN_WGS_SITES:
        return CallsetScope.TARGETED, (
            f"only {sites:,} called sites on the primary assembly, below the {MIN_WGS_SITES:,} a "
            "whole-genome callset carries; absence outside a targeted region means nothing was "
            "attempted there, not that the sample matches the reference"
        )

    breadth = _coverage_breadth(primary.sort(["chrom", "start"]), max_flank_bp)
    if breadth < MIN_WGS_BREADTH:
        return CallsetScope.TARGETED, (
            f"only {breadth:.1%} of the callset's span lies within {max_flank_bp:,} bp of a call, "
            f"below the {MIN_WGS_BREADTH:.0%} a whole-genome callset shows; the calls are clustered, "
            "so a site having a nearby neighbour is not evidence that this site was covered"
        )

    return CallsetScope.WGS, (
        f"{sites:,} called sites on the primary assembly, {breadth:.1%} of the span within "
        f"{max_flank_bp:,} bp of a call"
    )


def infer_genotype_input_mode(vcf_lf: pl.LazyFrame) -> GenotypeInputMode:
    """Classify a prepared callset as variant-only or all-sites.

    Mirrors ``just_prs.prs._infer_genotype_input_mode`` — which is private, so it is re-derived here
    rather than imported — reading the two markers a reference-block callset leaves behind: a
    ``<NON_REF>`` symbolic allele, or a ``RefCall`` filter value.

    **Read this on the parquet we are about to annotate, not on the raw VCF.** The two can disagree,
    and when they do the parquet is the one that matters: our own quality filter drops
    ``FILTER=RefCall``, so a genuine gVCF arrives here with its reference blocks already removed and
    is variant-only *as far as annotation is concerned*. Classifying the raw file would return
    ``ALL_SITES``, disable restoration, and leave the reference rows unreportable from either
    direction.
    """
    cols = vcf_lf.collect_schema().names()
    checks: list[pl.Expr] = []
    if "alt" in cols:
        checks.append(
            (
                pl.col("alt").cast(pl.Utf8).str.contains("NON_REF", literal=True)
                | pl.col("alt").cast(pl.Utf8).str.contains("<*>", literal=True)
            ).any().alias("non_ref")
        )
    if "filter" in cols:
        checks.append(
            pl.col("filter").cast(pl.Utf8).str.contains("RefCall", literal=True).any().alias("refcall")
        )
    if not checks:
        return GenotypeInputMode.VARIANT_ONLY
    found = vcf_lf.select(checks).collect()
    if any(bool(found[c][0]) for c in found.columns):
        return GenotypeInputMode.ALL_SITES
    return GenotypeInputMode.VARIANT_ONLY


def reference_genotype_expr() -> pl.Expr:
    """True for a row whose called genotype is the reference's on every copy: `genotype` (the called alleles,
    sorted) starts and ends with `ref`. A no-call (an empty list) and a row without `ref` are not one."""
    return (
        (pl.col("genotype").list.len() > 0)
        & (pl.col("genotype").list.first() == pl.col("ref"))
        & (pl.col("genotype").list.last() == pl.col("ref"))
    ).fill_null(False)


def no_complete_genotype_expr(schema: pl.Schema) -> pl.Expr:
    """True for a record that gives no complete genotype: `./.`, or one copy missing (`./1`, whose `genotype` holds
    the one letter read and looks like a single-copy call, so the file's own `GT` text decides where there is one)."""
    empty = pl.col("genotype").list.len().fill_null(0) == 0
    if schema.get("GT") == pl.String:
        empty = empty | pl.col("GT").str.contains(r"(^|[/|])\.([/|]|$)").fill_null(False)
    return empty


def _no_reading_sites(vcf_lf: pl.LazyFrame) -> Optional[pl.DataFrame]:
    """Positions with a record of which none gives a complete genotype: `./.`, or one copy missing (`./1`)."""
    schema = vcf_lf.collect_schema()
    if schema.get("genotype") != pl.List(pl.String):
        return None
    empty = no_complete_genotype_expr(schema)
    without = vcf_lf.filter(empty).select("chrom", "start").unique().collect()
    if not without.height:
        return without
    read = vcf_lf.filter(~empty).select("chrom", "start").join(without.lazy(), on=["chrom", "start"], how="semi")
    return without.join(read.unique().collect(), on=["chrom", "start"], how="anti")


def build_restoration_context(
    vcf_lf: pl.LazyFrame,
    max_flank_bp: int,
    filtered_out_sites: Optional[pl.LazyFrame] = None,
    filtered_out_unknown: str = "",
    absence_refused: str = "",
    species_refused: str = "",
    chip_refused: str = "",
) -> RestorationContext:
    """Collect the sample-side inputs restoration needs, once per run.

    The sort is paid once here and reused by both the scope detection and every module's flanking
    test — on a WGS genome that is a 4.3M-row frame and a normal run has twelve modules. The
    hard-region mask is loaded only for a callset that can restore at all, so an exome or a test
    frame never touches the network for it.

    ``filtered_out_sites`` are the ``(chrom, start)`` the quality filter dropped, which restoration
    must treat as emitted; ``filtered_out_unknown`` says why they cannot be known, and turns
    restoration off (see :class:`RestorationContext`), as does ``absence_refused`` (`absence_refusal`)
    and ``species_refused`` (a sample of another species: the human mask is then never loaded) and
    ``chip_refused`` (`chip_refusal`: a chip export, where an absent position was not tested).
    """
    mode = infer_genotype_input_mode(vcf_lf)
    called_sites = (
        vcf_lf.select("chrom", "start")
        .unique()
        .sort(["chrom", "start"])
        .collect()
    )
    scope, reason = detect_callset_scope(called_sites, max_flank_bp)
    reference_sites: Optional[pl.DataFrame] = None
    if {"ref", "genotype"} <= set(vcf_lf.collect_schema().names()):
        reference_sites = vcf_lf.filter(reference_genotype_expr()).select("chrom", "start").unique().collect()
    no_reading_sites = _no_reading_sites(vcf_lf)
    hard_regions: Optional[pl.DataFrame] = None
    hard_regions_reason = "not loaded: this callset does not support restoration"
    filtered_out: Optional[pl.DataFrame] = None
    if filtered_out_sites is not None:
        filtered_out = filtered_out_sites.select(
            pl.col("chrom").cast(called_sites.schema["chrom"]),
            pl.col("start").cast(called_sites.schema["start"]),
        ).unique().collect()
    if (
        mode == GenotypeInputMode.VARIANT_ONLY
        and scope == CallsetScope.WGS
        and not filtered_out_unknown
        and not absence_refused
        and not species_refused
        and not chip_refused
    ):
        hard_regions, hard_regions_reason = load_hard_regions()
    return RestorationContext(
        called_sites=called_sites,
        mode=mode,
        scope=scope,
        scope_reason=reason,
        max_flank_bp=max_flank_bp,
        hard_regions=hard_regions,
        hard_regions_reason=hard_regions_reason,
        filtered_out_sites=filtered_out,
        filtered_out_unknown=filtered_out_unknown,
        absence_refused=absence_refused,
        species_refused=species_refused,
        chip_refused=chip_refused,
        reference_sites=reference_sites,
        no_reading_sites=no_reading_sites,
    )


def _any_large_change(alleles: pl.Expr) -> pl.Expr:
    """Whether a list of alleles holds one written as a symbol (`<DEL:926>`) or a breakend (`G]17:198982]`)."""
    return alleles.list.eval(pl.element().str.contains(r"[<\[\]]")).list.any().fill_null(False)


def without_large_changes(placed: pl.LazyFrame) -> pl.LazyFrame:
    """The rows that are not about a large deletion, duplication, insertion or rearrangement (GitHub issue 63).

    ``alts`` is a list in ``weights.parquet`` and the authored text (`"A,G,T"`) in ``pharm_variants.parquet``.
    A file of small variants lists none of these either way, so no record at the place says nothing about them, and
    a call nearby does not help. A row's own ``alts`` decide; where it states none, a genotype at the same place and
    ``ref`` that names such a change does."""
    schema = placed.collect_schema()
    about = _any_large_change(pl.col("genotype")).any().over("chrom", "start", "ref")
    if "alts" in schema.names():
        alts = pl.col("alts").str.split(",") if schema["alts"] == pl.String else pl.col("alts")
        stated = alts.list.eval(pl.element().filter(pl.element().str.len_chars() > 0)).list.len() > 0
        about = pl.when(stated).then(_any_large_change(alts)).otherwise(about)
    return placed.filter(~about)


def hom_ref_rows(lead_lf: pl.LazyFrame) -> Optional[pl.LazyFrame]:
    """The module rows whose authored genotype is the reference genotype.

    Returns ``None`` when the lead table cannot express the question — a 0.4 family carries no
    ``ref`` and no coordinates before format 0.6's RM43 fill, so `pharm_variants` is excluded here by
    the schema rather than by a name check.

    A genotype is hom-ref when every allele equals ``ref``. Written over the list rather than as
    ``[ref, ref]`` so a haploid contig (chrY, chrM) is handled by the same expression: a one-element
    genotype equal to ``ref`` is as hom-ref as a two-element one.
    """
    schema = lead_lf.collect_schema()
    names = set(schema.names())
    if not {"chrom", "start", "ref", "genotype"}.issubset(names):
        return None
    if schema["genotype"] != pl.List(pl.String):
        return None

    placed = lead_lf.filter(
        pl.col("chrom").is_not_null()
        & pl.col("start").is_not_null()
        & pl.col("ref").is_not_null()
    )

    # A locus the module spells with two different reference alleles is a locus the module does not
    # agree with itself about, and "which allele is the reference" is the entire question here.
    #
    # This is not hypothetical, and the cause is worth stating precisely because it is *not* a
    # curation error. ClinVar holds two real records at 5:112767222 under one rsID — Variation
    # 428095, the duplication `T -> TA`, and Variation 2583495, the deletion `TA -> T`, both
    # pathogenic. Our panel authors that faithfully and rsid-only: two rows, `T/TA` and `TA/TA`,
    # both meaning the duplication. `resolution.csv` then carries **two rows for that one
    # variant_key**, `locus_index` 0 and 1, and the compiler pairs every authored genotype with
    # every resolved locus — so `TA/TA` also lands against `ref=TA`, where it reads as hom-REF
    # instead of the hom-alt duplication the author wrote.
    #
    # Reading that literally would have restored 2,579 rows into one real genome's `pathogenic`
    # section and 1,183 into `cancer`, every one telling the reader they carry a pathogenic variant
    # they do not have — from a record the caller never emitted. The multi-locus variant_keys are
    # cancer 1,296 / cardio 540 / pathogenic 2,730, which match those hom-ref counts one for one.
    #
    # Ambiguity withholds. Two tests do it, because they see different halves of the same fan-out
    # and only one of them travels on an artifact we can already read.
    #
    # **`locus_count > 1` is the row-level predicate, and it is the complete one** (format 0.6,
    # RM87). It is stamped by the compiler at the expansion itself: `1` on any row that was not
    # expanded, `N` on every member of an `N`-way expansion. So it holds on a single row, with no
    # grouping and no comparison against siblings — which is exactly what the `ref`-spelling test
    # below cannot do.
    #
    # The `ref`-spelling test stays as the **pre-0.6 fallback**, because every module published on
    # HuggingFace today, and every one in `data/interim/v1_port/`, was compiled before the column
    # existed. It is partial by construction: it can only see an expansion whose members disagree
    # about `ref` *at one position*, which is the ClinVar dup/del shape above. A **same-`ref`**
    # expansion is invisible to it and is real — `--keep-par-twin` records a pseudoautosomal locus on
    # X and on Y with identical alleles, and a paralogous rsID can name two positions carrying the
    # same reference base. Measured on a compiled fixture of that shape: two rows, `ref="C"` on both,
    # `locus_count=2` on both, and the grouped test finds one `ref` spelling per position and passes
    # them through. Keep both tests until the last pre-0.6 artifact is gone.
    #
    # No `expanded_keys` gate is needed here, though it is needed by anything that *counts* rows: a
    # module compiled with no `resolution.csv` reads `locus_count=1` when the honest answer is
    # "nothing was checked", but those rows carry no coordinate at all and `placed` has already
    # dropped them.
    ambiguous_sites = (
        placed.group_by("chrom", "start")
        .agg(pl.col("ref").n_unique().alias("_ref_spellings"))
        .filter(pl.col("_ref_spellings") > 1)
        .select("chrom", "start")
    )

    candidates = without_large_changes(placed).join(ambiguous_sites, on=["chrom", "start"], how="anti")
    if "locus_count" in names:
        candidates = candidates.filter(pl.col("locus_count").fill_null(1) <= 1)

    # A pathogenic or likely pathogenic assertion is about a variant allele, never about the reference
    # genotype, so a hom-ref row carrying one is a misspelling and is never restored. Neither test above
    # sees it when the misspelling leaves one locus and one `ref` spelling: cancer 2.0.2, cardio 2.0.2 and
    # pathogenic 2.0.0 author a duplication `T -> TG` as `T/TG` and `TG/TG`, the second resolved against
    # `ref=TG`, where it reads as hom-ref (150, 65 and 403 rows; EXT1 rs1182900059, TP53 rs2151033977).
    # Restored, each told nearly every reader they carry a pathogenic variant (4 on one public genome
    # from cancer alone; 2026-12-16). Read as `report_logic._effective_clin_sig` does: the column first,
    # else the legacy `pathogenic` boolean.
    clin_sig = (pl.col("clin_sig").str.strip_chars().str.to_lowercase() if "clin_sig" in names
                else pl.lit(None, dtype=pl.String))
    asserted_pathogenic = clin_sig.is_in(list(PATHOGENIC_TIERS))
    if "pathogenic" in names:
        asserted_pathogenic = asserted_pathogenic | (
            (clin_sig.is_null() | (clin_sig == "")) & pl.col("pathogenic").fill_null(False)
        )
    candidates = candidates.filter(~asserted_pathogenic.fill_null(False))

    # `requires_callable` is not decided here: whether a flagged row may be restored depends on the
    # callset and on where the site lies, so it is decided with the context in `_callability_gate`.
    return candidates.filter(
        (pl.col("genotype").list.len() > 0)
        & pl.col("genotype").list.eval(pl.element() == pl.element().first()).list.all()
        & (pl.col("genotype").list.first() == pl.col("ref"))
    )


def _absent_sites(candidates: pl.LazyFrame, called: pl.DataFrame) -> pl.LazyFrame:
    """Candidate rows at sites where the callset emitted no record at all.

    A site the caller *did* emit is not restorable: it was seen, and whatever it says there — a
    different variant, a different genotype — is the observation. Restoring on top of it would
    manufacture a second, contradictory genotype for one locus.
    """
    return candidates.join(called.lazy(), on=["chrom", "start"], how="anti")


def _with_flanking_distance(
    candidates: pl.LazyFrame, called: pl.DataFrame, max_flank_bp: int
) -> pl.LazyFrame:
    """Keep candidates whose neighbourhood the callset demonstrably reached, and record how far.

    ``join_asof(strategy="nearest")`` gives the closest called position on the same contig; the
    distance to it is the evidence. A site on a contig the callset never touched gets a null and is
    dropped — which is the case this gate exists for, since a module site in an unsequenced region
    would otherwise be "restored" to hom-ref on no evidence whatsoever.
    """
    if called.is_empty():
        return candidates.head(0)

    nearest = called.rename({"start": "_called_start"}).with_columns(
        pl.col("_called_start").alias("_asof_key")
    )
    # `join_asof(by="chrom", ...)` requires the asof key sorted *within* each group. A global sort on
    # the key alone happens to satisfy that, but polars cannot verify it (the "Sortedness ... cannot
    # be checked when 'by' groups provided" warning) — so sort by `(chrom, key)` to state the
    # invariant rather than inherit it, on both sides.
    return (
        candidates.sort(["chrom", "start"])
        .join_asof(
            nearest.lazy().sort(["chrom", "_asof_key"]),
            left_on="start",
            right_on="_asof_key",
            by="chrom",
            strategy="nearest",
        )
        .with_columns(
            (pl.col("start").cast(pl.Int64) - pl.col("_called_start").cast(pl.Int64))
            .abs()
            .alias(FLANK_COLUMN)
        )
        .filter(pl.col(FLANK_COLUMN).is_not_null() & (pl.col(FLANK_COLUMN) <= max_flank_bp))
        .drop("_called_start", "_asof_key")
    )


def _filter_requires_callable(lf: pl.LazyFrame) -> pl.LazyFrame:
    """Drop rows the author marked ``requires_callable`` — the rule when no mask is available.

    ``requires_callable`` (format RM6, on the PGx locus tables since 0.7's RM70) is the author saying
    that the reference conclusion must be **withheld rather than asserted** without callability
    evidence. With no hard-region mask the only evidence left is the flank proxy, which is not enough,
    so a ``True`` row is withheld.

    Three states, one of which withholds: ``True`` excludes; ``False`` and null both keep the row,
    because a blank cell is *unknown*, never ``false`` (CONSUMING.md § "Absence is not reference").
    Written as ``is_null() | ~col`` rather than ``fill_null(False)`` so the tri-state stays visible.
    """
    if "requires_callable" not in lf.collect_schema().names():
        return lf
    return lf.filter(
        pl.col("requires_callable").is_null() | ~pl.col("requires_callable").cast(pl.Boolean)
    )


def _callability_gate(absent: pl.LazyFrame, context: RestorationContext) -> pl.LazyFrame:
    """Keep the absent sites whose absence can be read as reference on this callset.

    With the hard-region mask: every site outside it passes, ``requires_callable`` or not, and every
    site inside it is withheld — a WGS callset that emitted nothing at a well-mapped base covered it
    (the flank test that follows still requires a call nearby), while inside a segdup or
    low-mappability region the caller may emit nothing whatever the sample carries. Without the mask:
    the old rule, ``requires_callable=True`` withheld.
    """
    if context.hard_regions is None:
        return _filter_requires_callable(absent)
    return (
        mark_hard_regions(absent, context.hard_regions)
        .filter(~pl.col(IN_HARD_REGION))
        .drop(IN_HARD_REGION)
    )


def restorable_sites(
    sites_lf: pl.LazyFrame,
    called_sites: pl.DataFrame,
    context: RestorationContext,
) -> pl.LazyFrame:
    """Sites from ``sites_lf`` the callset did not emit but whose neighbourhood it reached.

    This is the site-level core the reference-genotype restoration is built on, made public so the
    compound-phenotype caller can ask the same question of a gene's *defining* sites (from
    ``haplotypes``) that :func:`restored_rows` asks of a module's authored hom-ref rows. It composes
    exactly the primitives ``restored_rows`` uses — :func:`_absent_sites`,
    :func:`_callability_gate`, :func:`_with_flanking_distance` — so the two paths cannot drift
    on what counts as a restorable position.

    ``sites_lf`` must carry ``chrom``/``start`` (and, for the callability gate, may carry
    ``requires_callable``). A site inside the hard-region mask is never restorable. Returns the surviving sites with a ``restored_flank_bp`` column giving the
    distance to the nearest call. Returns an **empty** frame — never the input unfiltered — when
    ``context.enabled`` is false, because a callset that cannot support restoration restores nothing.
    """
    if not context.enabled:
        return sites_lf.head(0)
    absent = _absent_sites(sites_lf, called_sites)
    if context.filtered_out_sites is not None and context.filtered_out_sites.height:
        absent = _absent_sites(absent, context.filtered_out_sites.select("chrom", "start"))
    absent = _callability_gate(absent, context)
    return _with_flanking_distance(absent, called_sites, context.max_flank_bp)


def restored_rows(
    vcf_lf: pl.LazyFrame,
    lead_lf: pl.LazyFrame,
    module_name: str,
    context: RestorationContext,
    seen_elsewhere: Optional[pl.DataFrame] = None,
) -> tuple[Optional[pl.LazyFrame], dict[str, int]]:
    """Synthesise the annotated rows for this module's reachable hom-ref sites.

    Returns ``(rows, stats)``; ``rows`` is ``None`` when the module states no hom-ref row this
    callset could support, so a caller can skip the concat entirely.

    The synthesised frame is built by pouring the module's own values into an **empty slice of the
    real VCF frame** (`vcf_lf.limit(0)`) and concatenating diagonally. That is what guarantees the
    restored rows carry exactly the annotated schema — column set, order and dtypes — rather than a
    hand-maintained copy of it that drifts the first time the VCF reader gains a column.

    ``seen_elsewhere`` (``chrom``, ``start``) are sites whose indel the file writes under another spelling
    (`indel_spelling.Respellings.sites`): the caller emitted that event, so the site is not absent and is
    never restored, as if the record stood at the site itself. A carrier is never shown as an inferred
    non-carrier because the file and the module spell one deletion differently.
    """
    stats = {"hom_ref_rows": 0, "absent": 0, "withheld_hard_region": 0, "restored": 0}
    if not context.enabled:
        return None, stats

    candidates = hom_ref_rows(lead_lf)
    if candidates is None:
        return None, stats

    stats["hom_ref_rows"] = candidates.select(pl.len()).collect().item()
    if not stats["hom_ref_rows"]:
        return None, stats

    absent = _absent_sites(candidates, context.emitted_sites)
    if seen_elsewhere is not None and seen_elsewhere.height:
        start_type = candidates.collect_schema()["start"]
        absent = _absent_sites(absent, seen_elsewhere.select("chrom", pl.col("start").cast(start_type)))
    stats["absent"] = absent.select(pl.len()).collect().item()
    if not stats["absent"]:
        return None, stats

    callable_sites = _callability_gate(absent, context)
    if context.hard_regions is not None:
        # Counted only where the mask ran; without it this number would mix in the
        # requires_callable withholding, which is a different reason.
        stats["withheld_hard_region"] = (
            stats["absent"] - callable_sites.select(pl.len()).collect().item()
        )
    eligible = _with_flanking_distance(
        callable_sites, context.called_sites, context.max_flank_bp
    ).collect()
    stats["restored"] = eligible.height
    if not eligible.height:
        return None, stats

    # The sample-side view of a restored site: the reference genotype the module itself states, at
    # the module's own coordinate. Everything the caller would have supplied (QUAL, DP, FILTER, GT)
    # stays null, because nothing was called — that absence is the honest record.
    vcf_shaped = eligible.select(
        pl.col("chrom"),
        pl.col("start"),
        pl.col("ref"),
        pl.col("genotype"),
    )
    module_side = eligible.drop("chrom", "start", "ref", "genotype")

    empty_vcf = vcf_lf.limit(0).collect()
    sample_rows = pl.concat([empty_vcf, vcf_shaped], how="diagonal_relaxed")

    suffix = f"_{module_name}"
    collisions = set(empty_vcf.columns) & set(module_side.columns)
    module_side = module_side.rename({c: f"{c}{suffix}" for c in collisions})

    # `hstack`, not `concat(how="horizontal")`: the two frames are the same height by construction
    # (both are `eligible` reshaped), and hstack says so and fails loudly if that ever stops being
    # true, where horizontal concat pads with nulls and is mid-deprecation for exactly that reason.
    return (
        sample_rows.hstack(module_side)
        .with_columns(
            pl.lit(EVIDENCE_RESTORED).alias(EVIDENCE_COLUMN),
            pl.col(FLANK_COLUMN).cast(pl.Int64),
        )
        .lazy()
    ), stats


#: Why a module position has no row in a run's output, in the order `site_coverage` tests them.
#: Each key is one rule of the engine or of restoration; `report_logic.COVERAGE_REASON_TEXT` words it.
COVERAGE_REASONS: tuple[str, ...] = (
    "reference_genotype",
    "no_reading",
    "other_genotype",
    "nearby_indel_unresolved",
    "quality_filtered",
    "not_on_chip",
    "restoration_off",
    "no_reference_row",
    "large_change",
    "ambiguous_position",
    "hard_region",
    "requires_callable",
    "no_nearby_call",
    "unexplained",
)


def _sites(lf: pl.LazyFrame) -> pl.LazyFrame:
    return lf.select("chrom", "start").unique()


UNREAD_SITES_SUFFIX = "_unread_sites.parquet"


def unread_sites_path(output_dir: Path, module_name: str) -> Path:
    """Where a module's per-position reasons are written beside its output (`{module}_unread_sites.parquet`)."""
    return output_dir / f"{module_name}{UNREAD_SITES_SUFFIX}"


def read_unread_sites(output_dir: Path, module_name: str) -> Optional[dict[tuple[str, int], str]]:
    """A sample's per-position reasons for one module (`site_coverage`), keyed by normalized contig and start;
    ``None`` for a run written before the record existed, so nothing is claimed for it."""
    path = unread_sites_path(output_dir, module_name)
    if not path.exists():
        return None
    return {(normalize_chrom(str(c)), int(s)): r for c, s, r in pl.read_parquet(path, columns=["chrom", "start", "reason"]).iter_rows()}


def _dropped_call_columns(dropped_calls: pl.LazyFrame, at: pl.DataFrame) -> pl.DataFrame:
    """One row per position of ``at`` that has a dropped record, its numbers renamed ``dropped_<column>``.

    A position with several dropped records keeps the one the caller was surest of (largest QUAL, nulls last), so
    the page shows the strongest reading that was still set aside. Only the positions asked for are collected: a
    genome's dropped records run to millions (a caller's own low-confidence reference calls), and collecting them
    whole cost 2 s and 200 MB for every module of a run (the independent review, 2026-12-24).
    """
    names = dropped_calls.collect_schema().names()
    kept = [c for c in DROPPED_CALL_COLUMNS if c in names]
    wanted = at.select("chrom", pl.col("start").cast(pl.UInt32)).unique().lazy()
    frame = (
        dropped_calls.select("chrom", "start", *kept)
        .with_columns(pl.col("start").cast(pl.UInt32))
        .join(wanted, on=["chrom", "start"], how="semi")
    )
    if "qual" in kept:
        frame = frame.sort("qual", descending=True, nulls_last=True)
    return (
        frame.unique(subset=["chrom", "start"], keep="first", maintain_order=True)
        .rename({c: f"dropped_{c}" for c in kept})
        .collect()
    )


def site_coverage(
    lead_lf: pl.LazyFrame,
    output_lf: pl.LazyFrame,
    context: Optional[RestorationContext],
    reasons_path: Optional[Path] = None,
    dropped_calls: Optional[pl.LazyFrame] = None,
    respellings: Optional[Respellings] = None,
) -> Optional[dict[str, int]]:
    """How many of a module's positions this run read, and why each other one has no row.

    A module position has no row in the output for one of the reasons in ``COVERAGE_REASONS``, each
    a rule the engine or restoration applies on purpose. Without this count the report was silent
    about them, so a module that read 1,519 of its 1,569 positions looked as if it had read all of
    them, and an empty panel read as an all-clear (RM14; just-dna-curation's review of Big Five
    3.0.0 counted 50 such positions on one genome, every one withheld by a rule below).

    ``lead_lf`` is the module's lead table with its genotypes normalized, as the engine joins it;
    ``output_lf`` is the written output. Counts are of distinct ``(chrom, start)``, never rows: a
    position carries one row per authored genotype. Returns ``None`` for a lead table without
    coordinates (an rsid join has no positions to count).

    With ``reasons_path``, each position not read is also written there with its reason (``chrom``, ``start``,
    ``reason``), so a comparison of several people can say why one of them has no row at a position
    (MULTI_SAMPLE_REPORT blocker 3); the counts are the same positions, counted. With ``dropped_calls`` (the
    sample's ``FILTERED_OUT_CALLS_NAME``), a ``quality_filtered`` position also carries the dropped record's own
    numbers as ``dropped_<column>`` (``DROPPED_CALL_COLUMNS``; the best-quality record where a position had several),
    null on every other row: what was set aside, never a reading.

    ``respellings`` (`indel_spelling.find_respellings`) keeps the reasons true at an indel site whose event
    the file writes under another spelling. Read there with a genotype the module has no row for, it is
    ``other_genotype``, as a call at the site itself would be. Not read because two records could be it, or
    because the one record (passing, or dropped by the quality filter) is not shown to be it, it is
    ``nearby_indel_unresolved``. Shown to be among the records the quality filter dropped, and only there, it
    is ``quality_filtered``. None of them falls through to a reason that says
    the file has nothing there.
    """
    names = set(lead_lf.collect_schema().names())
    if not {"chrom", "start"}.issubset(names):
        return None
    placed = lead_lf.filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null())
    sites = _sites(placed).collect()
    if not sites.height:
        return None
    out_names = set(output_lf.collect_schema().names())
    matched = output_lf.filter(pl.col("module").is_not_null()) if "module" in out_names else output_lf
    read = _sites(matched).collect()
    remaining = sites.join(read, on=["chrom", "start"], how="anti")
    coverage = {"sites": sites.height, "read": sites.height - remaining.height}
    counts = dict.fromkeys(COVERAGE_REASONS, 0)
    found: list[pl.DataFrame] = []

    def take(reason: str, hit: pl.DataFrame) -> None:
        nonlocal remaining
        hit = hit.select("chrom", "start").unique()
        counts[reason] = hit.height
        found.append(hit.with_columns(pl.lit(reason).alias("reason")))
        remaining = remaining.join(hit, on=["chrom", "start"], how="anti")

    def done() -> dict[str, int]:
        if remaining.height:
            take("unexplained", remaining)
        if reasons_path is not None:
            reasons_path.parent.mkdir(parents=True, exist_ok=True)
            frame = (pl.concat(found, how="vertical_relaxed") if found
                     else sites.head(0).with_columns(pl.lit("", dtype=pl.String).alias("reason")))
            if dropped_calls is not None:
                set_aside = frame.filter(pl.col("reason") == "quality_filtered")
                frame = frame.join(_dropped_call_columns(dropped_calls, set_aside), on=["chrom", "start"], how="left")
                frame = frame.with_columns(
                    pl.when(pl.col("reason") == "quality_filtered").then(pl.col(c)).otherwise(None).alias(c)
                    for c in frame.columns if c.startswith("dropped_")
                )
            frame.sort("chrom", "start").write_parquet(reasons_path)
        return {**coverage, **counts}

    if context is None:
        return done()

    start_type = sites.schema["start"]

    def spelled_elsewhere(frame: pl.DataFrame) -> pl.DataFrame:
        return frame.select("chrom", pl.col("start").cast(start_type))

    respelled_here = spelled_elsewhere(respellings.respelled_sites) if respellings is not None else None
    if context.reference_sites is not None and context.reference_sites.height:
        # The file reads the reference genotype here and the module has no row for it: read, nothing to say.
        # Not where the file spells the module's indel at another position: that is a genotype read here.
        reference_here = remaining.join(context.reference_sites, on=["chrom", "start"], how="semi")
        if respelled_here is not None:
            reference_here = reference_here.join(respelled_here, on=["chrom", "start"], how="anti")
        take("reference_genotype", reference_here)
    called_here = context.called_sites.select("chrom", "start")
    if respelled_here is not None:
        called_here = pl.concat([called_here, respelled_here], how="vertical_relaxed")
    if context.no_reading_sites is not None and context.no_reading_sites.height:
        # A record with an empty genotype is no reading; not where the file spells the module's indel elsewhere.
        empty_here = remaining.join(context.no_reading_sites, on=["chrom", "start"], how="semi")
        if respelled_here is not None:
            empty_here = empty_here.join(respelled_here, on=["chrom", "start"], how="anti")
        take("no_reading", empty_here)
    take("other_genotype", remaining.join(called_here, on=["chrom", "start"], how="semi"))
    if respellings is not None and respellings.refused.height:
        take("nearby_indel_unresolved", remaining.join(
            spelled_elsewhere(respellings.refused), on=["chrom", "start"], how="semi"))
    # Positions the file has a passing call at, whatever its genotype: the read rows that were not inferred,
    # plus the calls of a genotype the module does not author. An empty ClinVar panel says this count, so
    # "none found" is read against how much was looked at (just-dna-curation's model reviewer, 2026-12-18).
    called_rows = (matched.filter(pl.col(EVIDENCE_COLUMN).is_null() | (pl.col(EVIDENCE_COLUMN) != EVIDENCE_RESTORED))
                   if EVIDENCE_COLUMN in out_names else matched)
    coverage["called"] = _sites(called_rows).collect().height + counts["other_genotype"] + counts["reference_genotype"]
    dropped_here = [context.filtered_out_sites.select("chrom", "start")] if (
        context.filtered_out_sites is not None and context.filtered_out_sites.height) else []
    if respellings is not None and respellings.set_aside.height:
        dropped_here.append(spelled_elsewhere(respellings.set_aside))
    if dropped_here:
        take("quality_filtered", remaining.join(
            pl.concat(dropped_here, how="vertical_relaxed"), on=["chrom", "start"], how="semi"))
    if context.chip_refused:
        # A chip export: the position is not among those the chip read (not on the chip, or no result there).
        take("not_on_chip", remaining)
        return done()
    if not context.enabled:
        take("restoration_off", remaining)
        return done()

    at_remaining = placed.join(remaining.lazy(), on=["chrom", "start"], how="semi")
    if not {"ref", "genotype"}.issubset(names):
        take("no_reference_row", remaining)
        return done()
    authored_hom_ref = at_remaining.filter(
        pl.col("ref").is_not_null()
        & (pl.col("genotype").list.len() > 0)
        & pl.col("genotype").list.eval(pl.element() == pl.element().first()).list.all()
        & (pl.col("genotype").list.first() == pl.col("ref"))
    )
    take("no_reference_row", remaining.join(_sites(authored_hom_ref).collect(), on=["chrom", "start"], how="anti"))

    small = _sites(without_large_changes(at_remaining).join(authored_hom_ref, on=["chrom", "start", "ref", "genotype"], how="semi"))
    take("large_change", remaining.join(small.collect(), on=["chrom", "start"], how="anti"))

    candidates = hom_ref_rows(at_remaining)
    candidate_rows = candidates if candidates is not None else at_remaining.head(0)
    take("ambiguous_position", remaining.join(_sites(candidate_rows).collect(), on=["chrom", "start"], how="anti"))

    gated = _sites(_callability_gate(candidate_rows, context)).collect()
    take("hard_region" if context.hard_regions is not None else "requires_callable",
         remaining.join(gated, on=["chrom", "start"], how="anti"))

    reached = _sites(_with_flanking_distance(remaining.lazy(), context.called_sites, context.max_flank_bp)).collect()
    take("no_nearby_call", remaining.join(reached, on=["chrom", "start"], how="anti"))
    return done()


def _label_missing(record: dict) -> bool:
    """True when the facet record names no build. Every record since just-vcf read the file (normalization
    version 4) carries the key; a species' own record always fills it (normalization refuses a file whose assembly
    cannot be named), and since version 10 a human file's is filled from its rows where the header names none
    (`build_from_rows`), so only a human file without lengths or a reference line, normalized before that, is
    null here."""
    return record.get("assembly_label") is None


def build_unknown(facet_path: Path) -> bool:
    """True when the sample's facet record exists and names no build, so restoration is off for that reason
    (`BUILD_UNKNOWN_REFUSAL`); the report then says so where it counts the places not read."""
    if not facet_path.exists():
        return False
    record = json.loads(facet_path.read_text(encoding="utf-8"))
    absence = record.get("absence_means")
    blocks = absence is not None and absence not in ABSENCE_ALLOWS_RESTORATION
    return not record.get("lifted_from") and not blocks and _label_missing(record)


#: Why nothing is inferred for a chip export, as the engine's log and the run's metadata say it.
CHIP_REFUSAL = "this file is a genotyping chip: a position it does not list was not tested"


def chip_refusal(facet_path: Path) -> str:
    """`CHIP_REFUSAL` when the sample whose facet record is `facet_path` is a genotyping-chip export, else `""`
    (a missing record included: `absence_refusal` speaks for that). The record's `input_kind` says so, else
    just-vcf's callset type `array` (`input_formats.input_kind_of_record`)."""
    if not facet_path.exists():
        return ""
    record = json.loads(facet_path.read_text(encoding="utf-8"))
    return CHIP_REFUSAL if input_kind_of_record(record) == "chip" else ""


def absence_refusal(facet_path: Path) -> str:
    """Why restoration must stay off for the sample whose facet record is `facet_path`, or `""`.

    A missing record means the parquet was normalized before just-vcf read the file, and nothing says
    what an absent position means there; restoration is off until the sample is normalized again. A
    lifted sample (`lifted_from` in the record) is refused whatever its `absence_means` says, and so is a file
    whose build nothing names (`assembly_label` null: `build_unknown`).
    """
    if not facet_path.exists():
        return (
            f"no {VCF_FACET_NAME} beside the normalized parquet, so what an absent position means in "
            "this file is unknown; normalize the sample again"
        )
    record = json.loads(facet_path.read_text(encoding="utf-8"))
    if record.get("lifted_from"):
        # A lifted facet says `unknown`, which alone would allow restoration; but a row the chain could
        # not carry is missing from the lifted file, and restoration would read its position as reference.
        return (
            f"the file was lifted from {record['lifted_from']}, and a position the lift could not carry "
            "is absent from it without being a reference call"
        )
    absence = record.get("absence_means")
    if absence is not None and absence not in ABSENCE_ALLOWS_RESTORATION:
        return (
            f"the file states its absent positions as {absence!r} (just-vcf), so an absent position is "
            "not a reference call here"
        )
    return BUILD_UNKNOWN_REFUSAL if _label_missing(record) else ""
