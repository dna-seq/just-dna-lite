"""A sample's ancestry as mixture proportions over gnomAD's groups, by maximum likelihood (roadmap RM23).

The model is supervised ADMIXTURE's (Alexander et al. 2009; iAdmix, Bansal & Libiger 2015) with the group
frequencies fixed to gnomAD's: with proportions ``q`` over the groups and a marker's alternate-allele
frequency ``f_k`` in group ``k``, each of the sample's two alleles is alternate with probability
``p = sum_k q_k f_k`` (Hardy-Weinberg within each source group), so the number of alternate copies is
Binomial(2, p). ``q`` is fitted by EM, sped up with SQUAREM. Intervals come from a block bootstrap over
stretches of the genome (which allows for linkage between markers) and from the observed Fisher
information (which does not, so it is the narrower of the two).

**A variant-only VCF has no record where the sample matches the reference.** Three ways to read an absent
marker (``ABSENT_MODES``):

``restore`` (what a run asks for)
    the repository's own restoration rules decide (`just_dna_pipelines.annotation.restoration`): on a
    whole-genome, variant-only callset an absent marker is homozygous reference when no record was dropped
    there by the quality filter, the position lies outside the hard-region mask, and a passing call sits
    within the flank; every other absent marker is missing and leaves the likelihood. **A marker inside the
    mask leaves it whatever the file shows there**: restoration never reads an absent one as reference, so
    keeping the ones the file calls would keep carriers and drop non-carriers, and missingness that depends
    on the genotype biases the shares (1 to 3 points on real genomes; the independent review, 2026-12-24).
    When the mask could not be loaded restoration runs without it, and `SampleMarkers.hard_region_mask`
    says so. When the callset cannot be restored at all (an exome, a gVCF, a lifted file) `estimate_sample`
    falls back to ``truncated``.
``truncated``
    only markers the file calls with at least one alternate copy are read, each through the likelihood
    conditional on carrying the allele, ``P(g | g >= 1)``. Nothing is assumed about absent positions, so
    missing regions cannot bias it; it has less information and wider intervals.
``hom-ref``
    every absent marker is read as homozygous reference. Biased whenever part of the genome was not
    read; kept to show that bias in the simulation, not for use.

How it was measured, and what a share does and does not mean: ``docs/ancestry/gnomad_admixture.md``.
``pipelines ancestry simulate-mixture`` draws people from a marker table to measure bias and error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl

from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hard_regions import IN_HARD_REGION, mark_hard_regions
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
    absence_refusal,
    build_restoration_context,
    chip_refusal,
    restorable_sites,
)

#: Source groups of the mixture. gnomAD's ``remaining`` is no population; ``ami`` (Amish) is a founder
#: group of a few hundred people inside European ancestry.
DEFAULT_GROUPS: tuple[str, ...] = ("afr", "amr", "asj", "eas", "fin", "mid", "nfe", "sas")
#: Frequencies are kept this far from 0 and 1: a group's sample showing no copy does not prove there is none.
AF_FLOOR: float = 1e-3
ABSENT_MODES: tuple[str, ...] = ("restore", "truncated", "hom-ref")


# --------------------------------------------------------------------------- the likelihood and its maximum


def site_probability(freqs: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Each marker's alternate-allele probability for one allele of a person with proportions ``q``."""
    return freqs @ q


def log_likelihood(
    q: np.ndarray, copies: np.ndarray, freqs: np.ndarray, truncated: np.ndarray, weights: np.ndarray
) -> float:
    """Weighted log-likelihood of ``q``; a ``truncated`` marker contributes ``log P(g | g >= 1)``.

    The binomial coefficient is left out (it does not depend on ``q``).
    """
    p = site_probability(freqs, q)
    terms = copies * np.log(p) + (2 - copies) * np.log1p(-p)
    terms = terms - np.where(truncated, np.log1p(-((1 - p) ** 2)), 0.0)
    return float(np.sum(weights * terms))


def em_step(
    q: np.ndarray, copies: np.ndarray, freqs: np.ndarray, truncated: np.ndarray, weights: np.ndarray
) -> np.ndarray:
    """One EM update of ``q``.

    Each allele's source group is the hidden variable. A truncated marker is completed in the usual way
    for a truncated sample: before the carrier that was seen, ``(1 - p)^2 / (1 - (1 - p)^2)`` homozygous
    reference draws are expected and were not recorded, each two reference alleles.
    """
    p = site_probability(freqs, q)
    hidden = np.where(truncated, (1 - p) ** 2 / (1 - (1 - p) ** 2), 0.0)
    alt_share = weights * copies / p
    ref_share = weights * (2 - copies + 2 * hidden) / (1 - p)
    counts = q * (freqs.T @ alt_share + (1 - freqs).T @ ref_share)
    return counts / counts.sum()


@dataclass
class Fit:
    q: np.ndarray
    log_likelihood: float
    iterations: int
    converged: bool


def fit_admixture(
    copies: np.ndarray,
    freqs: np.ndarray,
    truncated: Optional[np.ndarray] = None,
    weights: Optional[np.ndarray] = None,
    start: Optional[np.ndarray] = None,
    tolerance: float = 1e-7,
    max_iterations: int = 2000,
    likelihood_tolerance: float = 1e-6,
) -> Fit:
    """Maximum-likelihood proportions over the columns of ``freqs`` for alternate-copy counts ``copies``.

    EM with SQUAREM extrapolation (Varadhan & Roland 2008); an extrapolated point that leaves the simplex is
    shortened, and one that does worse than the plain EM point is replaced by it, so a round never lowers
    the likelihood. It stops when no proportion moves by ``tolerance``, or when a round gains less than
    ``likelihood_tolerance`` in log-likelihood (a difference of 0.5 is about one standard error, so what is
    left is far below the estimate's own noise), and only once no group near zero is still being held back
    (EM moves such a group slowly; it is lifted and the search goes on).
    """
    n_groups = freqs.shape[1]
    copies = copies.astype(np.float64)
    truncated = np.zeros(len(copies), dtype=bool) if truncated is None else truncated
    weights = np.ones(len(copies)) if weights is None else weights
    q = np.full(n_groups, 1.0 / n_groups) if start is None else start / start.sum()
    args = (copies, freqs, truncated, weights)
    current = log_likelihood(q, *args)
    for iteration in range(1, max_iterations + 1):
        q1 = em_step(q, *args)
        q2 = em_step(q1, *args)
        r = q1 - q
        v = (q2 - q1) - r
        candidate, value = q2, log_likelihood(q2, *args)
        if np.any(v != 0):
            alpha = min(-1.0, -np.sqrt(r @ r) / np.sqrt(v @ v))
            extrapolated = q - 2 * alpha * r + alpha * alpha * v
            for _ in range(8):  # a step that leaves the simplex is shortened towards the plain EM point
                if np.all(extrapolated > 0):
                    break
                alpha = (alpha - 1.0) / 2.0
                extrapolated = q - 2 * alpha * r + alpha * alpha * v
            if np.all(extrapolated > 0):
                extrapolated = em_step(extrapolated / extrapolated.sum(), *args)
                extrapolated_value = log_likelihood(extrapolated, *args)
                if extrapolated_value >= value:
                    candidate, value = extrapolated, extrapolated_value
        moved = float(np.max(np.abs(candidate - q)))
        gained = value - current
        q, current = candidate, value
        if moved < tolerance or gained < likelihood_tolerance:
            # EM multiplies each share by a factor that is one at the maximum, and at most one for a group
            # that belongs at zero. A group near zero whose factor is larger has only been moving slowly:
            # it is lifted and the search goes on.
            factor = em_step(q, *args) / q
            held_back = factor > 1 + 1e-3
            if not held_back.any():
                return Fit(q, current, iteration, True)
            q = np.where(held_back, np.maximum(q, 1e-2), q)
            q = q / q.sum()
            current = log_likelihood(q, *args)
    return Fit(q, current, max_iterations, False)


def fisher_standard_errors(
    q: np.ndarray, copies: np.ndarray, freqs: np.ndarray, truncated: np.ndarray, boundary: float = 1e-4
) -> np.ndarray:
    """Standard errors from the observed information, on the simplex, for the groups above ``boundary``.

    A group estimated at (nearly) zero sits on the boundary, where this approximation does not hold; it gets
    ``nan``. Markers are treated as independent, so linkage makes these too small.
    """
    copies = copies.astype(np.float64)
    p = site_probability(freqs, q)
    info = copies / p**2 + (2 - copies) / (1 - p) ** 2
    carrier = 1 - (1 - p) ** 2
    info = info - np.where(truncated, 2 * (carrier + 2 * (1 - p) ** 2) / carrier**2, 0.0)
    hessian = (freqs * info[:, None]).T @ freqs
    active = np.flatnonzero(q > boundary)
    errors = np.full(len(q), np.nan)
    if len(active) < 2:
        if len(active) == 1:
            errors[active] = 0.0
        return errors
    # Directions that keep the sum at one: every active group but the last, paid for by the last.
    basis = np.zeros((len(q), len(active) - 1))
    for column, group in enumerate(active[:-1]):
        basis[group, column] = 1.0
        basis[active[-1], column] = -1.0
    reduced = basis.T @ hessian @ basis
    if np.linalg.cond(reduced) > 1e12:
        return errors
    covariance = basis @ np.linalg.inv(reduced) @ basis.T
    errors[active] = np.sqrt(np.clip(np.diag(covariance)[active], 0.0, None))
    return errors


def block_bootstrap(
    fit: Fit,
    copies: np.ndarray,
    freqs: np.ndarray,
    truncated: np.ndarray,
    blocks: np.ndarray,
    replicates: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """``replicates`` re-estimates of ``q``, each on genome blocks drawn with replacement (rows by groups)."""
    _, block_index = np.unique(blocks, return_inverse=True)
    n_blocks = int(block_index.max()) + 1 if len(block_index) else 0
    n_groups = freqs.shape[1]
    start = 0.9 * fit.q + 0.1 / n_groups  # EM cannot leave an exact zero
    out = np.empty((replicates, n_groups))
    for i in range(replicates):
        draws = np.bincount(rng.integers(0, n_blocks, n_blocks), minlength=n_blocks)
        weights = draws[block_index].astype(np.float64)
        used = weights > 0
        out[i] = fit_admixture(copies[used], freqs[used], truncated[used], weights[used], start,
                               tolerance=1e-6, max_iterations=500).q
    return out


# --------------------------------------------------------------------------- markers and the sample


def read_markers(path: Path, groups: tuple[str, ...]) -> pl.DataFrame:
    """The marker table with the chosen groups' frequencies, one row per ``(chrom, pos)``."""
    columns = ["chrom", "pos", "ref", "alt", *[f"AF_{g}" for g in groups]]
    return (
        pl.read_parquet(path, columns=columns)
        .with_columns(pl.col("chrom").cast(pl.String).str.replace("^chr", ""), pl.col("pos").cast(pl.Int64))
        .unique(["chrom", "pos"], keep="first", maintain_order=True)
        .sort(["chrom", "pos"])
    )


def frequency_matrix(markers: pl.DataFrame, groups: tuple[str, ...], floor: float = AF_FLOOR) -> np.ndarray:
    """Markers by groups, each frequency kept within ``[floor, 1 - floor]``."""
    freqs = markers.select([f"AF_{g}" for g in groups]).to_numpy().astype(np.float64)
    return np.clip(freqs, floor, 1 - floor)


def genome_blocks(markers: pl.DataFrame, block_bp: int) -> np.ndarray:
    """A label per marker naming its stretch of ``block_bp`` base pairs, for the bootstrap."""
    return (markers["chrom"] + ":" + (markers["pos"] // block_bp).cast(pl.String)).to_numpy()


@dataclass
class SampleMarkers:
    """What a sample's file says at each marker: ``status`` is called, restored, absent or unreadable."""

    frame: pl.DataFrame  # markers plus ``copies`` (null where not read), ``status`` and ``in_hard_region``
    restoration_enabled: bool
    restoration_reason: str
    counts: dict[str, int] = field(default_factory=dict)
    #: Whether restoration ran with the hard-region mask. False while restoration is on means absent markers
    #: inside hard regions were read as reference: the mask could not be loaded (`hard_regions_reason`).
    hard_region_mask: bool = False
    hard_regions_reason: str = ""
    #: Markers the file calls inside the mask; ``restore`` leaves them out, as it leaves the absent ones there.
    called_in_hard_regions: int = 0


def called_copies(markers: pl.DataFrame, normalized: Path) -> pl.DataFrame:
    """Markers joined to the sample's passing calls: ``copies`` of the marker's allele, ``status`` per marker.

    A call is read only when its ``ref`` is the marker's and its two alleles are the marker's ``ref`` or
    ``alt``; any other record at the position (another allele, an indel starting there, two records that
    disagree) makes the marker ``unreadable``. A marker with no record is ``absent``.
    """
    first = pl.col("genotype").list.get(0, null_on_oob=True)
    second = pl.col("genotype").list.get(1, null_on_oob=True)
    per_row = (
        pl.scan_parquet(normalized)
        .select(
            pl.col("chrom").cast(pl.String).str.replace("^chr", ""),
            pl.col("start").cast(pl.Int64).alias("pos"),
            pl.col("ref").alias("sample_ref"),
            pl.col("genotype"),
        )
        .join(markers.lazy().select("chrom", "pos", "ref", "alt"), on=["chrom", "pos"], how="inner")
        .with_columns(
            n_alt=(first == pl.col("alt")).fill_null(False).cast(pl.Int64)
            + (second == pl.col("alt")).fill_null(False).cast(pl.Int64),
            n_ref=(first == pl.col("ref")).fill_null(False).cast(pl.Int64)
            + (second == pl.col("ref")).fill_null(False).cast(pl.Int64),
        )
        .with_columns(
            ok=(pl.col("sample_ref") == pl.col("ref")).fill_null(False)
            & (pl.col("genotype").list.len() == 2).fill_null(False)
            & (pl.col("n_alt") + pl.col("n_ref") == 2)
        )
        .collect()
    )
    per_site = per_row.group_by(["chrom", "pos"]).agg(
        records=pl.len(), all_ok=pl.col("ok").all(), copies=pl.col("n_alt").first()
    ).with_columns(
        status=pl.when((pl.col("records") == 1) & pl.col("all_ok")).then(pl.lit("called")).otherwise(pl.lit("unreadable")),
    ).with_columns(copies=pl.when(pl.col("status") == "called").then(pl.col("copies")).otherwise(None).cast(pl.Int64))
    return (
        markers.join(per_site.select("chrom", "pos", "copies", "status"), on=["chrom", "pos"], how="left")
        .with_columns(pl.col("status").fill_null("absent"))
        .sort(["chrom", "pos"])
    )


def read_sample(markers: pl.DataFrame, normalized: Path, max_flank_bp: Optional[int] = None) -> SampleMarkers:
    """The sample at every marker, absent markers restored to reference where the repository's rules allow.

    The gates are `restoration.restorable_sites` itself, on the context the annotation engine builds: the
    callset is variant-only and whole-genome, the file's own facet does not refuse it, the position was not
    dropped by the quality filter, lies outside the hard-region mask, and has a passing call within the flank.
    Every marker also says whether it lies inside that mask (``in_hard_region``; false throughout when the
    mask did not run), because ``restore`` must leave out the called ones there too.
    """
    flank = (max_flank_bp if max_flank_bp is not None
             else HfModuleAnnotationConfig.model_fields["restoration_max_flank_bp"].default)
    frame = called_copies(markers, normalized)
    vcf_lf = pl.scan_parquet(normalized).with_columns(pl.col("chrom").cast(pl.String).str.replace("^chr", ""))
    filtered_path = normalized.with_name(FILTERED_OUT_SITES_NAME)
    filtered_lf = (
        pl.scan_parquet(filtered_path).with_columns(pl.col("chrom").cast(pl.String).str.replace("^chr", ""))
        if filtered_path.exists() else None
    )
    context = build_restoration_context(
        vcf_lf, flank, filtered_lf,
        "" if filtered_lf is not None else f"no {FILTERED_OUT_SITES_NAME} beside the normalized parquet",
        absence_refusal(normalized.with_name(VCF_FACET_NAME)),
        chip_refused=chip_refusal(normalized.with_name(VCF_FACET_NAME)),
    )
    reason = (
        context.chip_refused or context.absence_refused or context.filtered_out_unknown
        or f"{context.mode.value}, {context.scope.value}: {context.scope_reason}"
    )
    if context.enabled:
        start_type = context.called_sites.schema["start"]
        absent = frame.filter(pl.col("status") == "absent").select("chrom", pl.col("pos").cast(start_type).alias("start"))
        restorable = (
            restorable_sites(absent.lazy(), context.called_sites, context)
            .select("chrom", pl.col("start").cast(pl.Int64).alias("pos"))
            .unique()
            .collect()
            .with_columns(restorable=pl.lit(True))
        )
        frame = (
            frame.join(restorable, on=["chrom", "pos"], how="left")
            .with_columns(
                status=pl.when((pl.col("status") == "absent") & pl.col("restorable").fill_null(False))
                .then(pl.lit("restored")).otherwise(pl.col("status")),
            )
            .with_columns(copies=pl.when(pl.col("status") == "restored").then(0).otherwise(pl.col("copies")))
            .drop("restorable")
            .sort(["chrom", "pos"])
        )
    masked = context.enabled and context.hard_regions is not None
    if masked:
        inside = (
            mark_hard_regions(frame.lazy().select("chrom", pl.col("pos").alias("start")), context.hard_regions)
            .select("chrom", pl.col("start").alias("pos"), pl.col(IN_HARD_REGION).alias("in_hard_region"))
            .collect()
        )
        frame = frame.join(inside, on=["chrom", "pos"], how="left").with_columns(
            pl.col("in_hard_region").fill_null(False)).sort(["chrom", "pos"])
    else:
        frame = frame.with_columns(in_hard_region=pl.lit(False))
    counts = {row[0]: row[1] for row in frame.group_by("status").len().iter_rows()}
    return SampleMarkers(
        frame, context.enabled, reason, counts, hard_region_mask=masked,
        hard_regions_reason=context.hard_regions_reason if context.enabled else "",
        called_in_hard_regions=frame.filter((pl.col("status") == "called") & pl.col("in_hard_region")).height,
    )


def likelihood_inputs(frame: pl.DataFrame, mode: str) -> tuple[pl.DataFrame, np.ndarray]:
    """The markers that enter the likelihood under ``mode`` and, per marker, whether it is truncated.

    ``frame`` carries ``copies`` and ``status`` (called, restored, absent, unreadable) and may carry
    ``in_hard_region``. Under ``restore`` a called marker inside the hard-region mask is left out: an absent
    one there is never restored, so reading the called ones would read carriers only.
    """
    if mode == "truncated":
        used = frame.filter((pl.col("status") == "called") & (pl.col("copies") >= 1))
        return used, np.ones(used.height, dtype=bool)
    if mode == "hom-ref":
        used = frame.filter(pl.col("status").is_in(["called", "restored", "absent"])).with_columns(
            pl.col("copies").fill_null(0)
        )
        return used, np.zeros(used.height, dtype=bool)
    if mode == "restore":
        used = frame.filter(pl.col("status").is_in(["called", "restored"]))
        if "in_hard_region" in used.columns:
            used = used.filter(~pl.col("in_hard_region"))
        return used, np.zeros(used.height, dtype=bool)
    raise ValueError(f"unknown --absent mode {mode!r}; one of {', '.join(ABSENT_MODES)}")


class TooFewMarkers(ValueError):
    """The file shows fewer markers than there are groups to estimate."""


@dataclass
class Estimate:
    groups: list[str]
    proportions: list[float]
    bootstrap_low: list[Optional[float]]
    bootstrap_high: list[Optional[float]]
    fisher_se: list[Optional[float]]
    mode: str
    markers_used: int
    log_likelihood: float
    iterations: int
    converged: bool
    #: The bootstrap's fitted shares, draws by groups (None without a bootstrap): an interval for a sum of
    #: groups is taken from the draws summed, never from the groups' interval ends added.
    bootstrap_draws: Optional[np.ndarray] = None


def estimate_from_frame(
    frame: pl.DataFrame,
    groups: tuple[str, ...],
    mode: str,
    bootstrap: int = 100,
    block_bp: int = 5_000_000,
    seed: int = 0,
) -> Estimate:
    """Fit ``q`` on ``frame`` (markers with ``copies`` and ``status``) under one way of reading absences."""
    used, truncated = likelihood_inputs(frame, mode)
    if used.height < len(groups):
        raise TooFewMarkers(f"only {used.height} markers can be read with absent markers {mode}: nothing to estimate")
    copies = used["copies"].to_numpy().astype(np.float64)
    freqs = frequency_matrix(used, groups)
    fit = fit_admixture(copies, freqs, truncated)
    errors = fisher_standard_errors(fit.q, copies, freqs, truncated)
    low: list[Optional[float]] = [None] * len(groups)
    high: list[Optional[float]] = [None] * len(groups)
    draws = None
    if bootstrap > 0:
        draws = block_bootstrap(fit, copies, freqs, truncated, genome_blocks(used, block_bp), bootstrap,
                                np.random.default_rng(seed))
        low = [float(x) for x in np.quantile(draws, 0.025, axis=0)]
        high = [float(x) for x in np.quantile(draws, 0.975, axis=0)]
    return Estimate(
        groups=list(groups), proportions=[float(x) for x in fit.q], bootstrap_low=low, bootstrap_high=high,
        fisher_se=[None if np.isnan(e) else float(e) for e in errors], mode=mode, markers_used=used.height,
        log_likelihood=fit.log_likelihood, iterations=fit.iterations, converged=fit.converged,
        bootstrap_draws=draws,
    )


def no_mask_note(reason: str) -> str:
    """What a reader is told when absent markers were restored without the hard-region mask."""
    return (
        f"The map of regions that are hard to read could not be loaded ({reason}), so a marker this file does "
        "not list inside such a region was read as matching the reference, and markers there were not left "
        "out. The shares can be off by a few points."
    )


@dataclass
class SampleEstimate:
    """One sample's mixture, with how its file was read."""

    estimate: Estimate
    requested_absent: str
    note: str  # why the run fell back from `restore`, or that it ran without the hard-region mask, or ""
    marker_status: dict[str, int]
    restoration: str
    markers_in_table: int
    #: Whether the hard-region mask ran; None when absent markers were not restored at all (no mask applies).
    hard_region_mask: Optional[bool] = None
    #: Called markers inside the mask that ``restore`` left out.
    left_out_in_hard_regions: int = 0


def estimate_sample(
    markers_path: Path,
    normalized: Path,
    groups: tuple[str, ...] = DEFAULT_GROUPS,
    absent: str = "restore",
    bootstrap: int = 0,
    block_bp: int = 5_000_000,
    seed: int = 0,
) -> SampleEstimate:
    """A sample's mixture over `groups` from its normalized parquet and the marker table.

    ``restore`` is asked for and kept where the repository's restoration allows it for this file; where it
    does not (the facet record refuses, an exome, a gVCF, a lifted file) the markers the file calls are read
    through the truncated likelihood instead, and `note` says so. Raises `TooFewMarkers` when nothing can be
    estimated.
    """
    table = read_markers(markers_path, groups)
    sample = read_sample(table, normalized)
    mode = absent
    note = ""
    if absent == "restore" and not sample.restoration_enabled:
        mode = "truncated"
        note = (
            f"A position this file does not list cannot be read as matching the reference "
            f"({sample.restoration_reason}), so only the markers the file lists were read."
        )
    restored = mode == "restore"
    if restored and not sample.hard_region_mask:
        note = no_mask_note(sample.hard_regions_reason)
    result = estimate_from_frame(sample.frame, groups, mode, bootstrap, block_bp, seed)
    return SampleEstimate(
        estimate=result, requested_absent=absent, note=note, marker_status=sample.counts,
        restoration=sample.restoration_reason, markers_in_table=table.height,
        hard_region_mask=sample.hard_region_mask if restored else None,
        left_out_in_hard_regions=sample.called_in_hard_regions if restored else 0,
    )


# --------------------------------------------------------------------------- simulation


def simulate_copies(freqs: np.ndarray, q: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Alternate-copy counts of one simulated person: each allele from group ``k`` with probability ``q_k``."""
    sources = rng.choice(len(q), size=(freqs.shape[0], 2), p=q)
    rows = np.arange(freqs.shape[0])[:, None]
    return (rng.random((freqs.shape[0], 2)) < freqs[rows, sources]).sum(axis=1)


def variant_only_frame(
    markers: pl.DataFrame, copies: np.ndarray, covered: np.ndarray, know_coverage: bool
) -> pl.DataFrame:
    """A simulated person as a variant-only file would show them.

    A covered marker with an alternate copy is ``called``. A covered marker without one has no record: it
    is ``restored`` when the reader can tell the position was covered (``know_coverage``), else ``absent``.
    A marker that was not covered is ``absent`` whatever the person carries there.
    """
    called = covered & (copies >= 1)
    status = np.where(called, "called", np.where(covered & know_coverage, "restored", "absent"))
    shown = np.where(called, copies, np.where(status == "restored", 0, -1))
    return markers.with_columns(
        status=pl.Series(status), copies=pl.Series(shown, dtype=pl.Int64).replace(-1, None)
    )


def scenario_mixtures(groups: tuple[str, ...], pairs: list[tuple[str, str]]) -> dict[str, np.ndarray]:
    """Pure groups, and for each pair a 50/50 and a 25/75 mixture, as proportions over ``groups``."""
    mixtures: dict[str, np.ndarray] = {}
    for i, group in enumerate(groups):
        q = np.zeros(len(groups))
        q[i] = 1.0
        mixtures[f"100 {group}"] = q
    for a, b in pairs:
        for share in (0.5, 0.25):
            q = np.zeros(len(groups))
            q[groups.index(a)] = share
            q[groups.index(b)] = 1 - share
            mixtures[f"{round(share * 100)} {a} / {round((1 - share) * 100)} {b}"] = q
    return mixtures


def run_simulation(
    markers: pl.DataFrame,
    groups: tuple[str, ...],
    mixtures: dict[str, np.ndarray],
    missing: tuple[float, ...],
    replicates: int,
    seed: int,
    floor: float = AF_FLOOR,
    group_alleles: Optional[dict[str, int]] = None,
) -> pl.DataFrame:
    """Error of each way of reading absences, per mixture and share of markers not covered.

    People are drawn from the table's own frequencies (kept off 0 and 1 as the estimator keeps them), so
    this measures the estimator, not how well gnomAD's groups describe anyone. ``restore`` is given the
    truth about which absent markers were covered, the best restoration can do.

    With ``group_alleles`` (alleles genotyped per group), each person is drawn instead from frequencies
    the table could be a sample of: ``Beta(f n + 1/2, (1 - f) n + 1/2)`` per group, while the estimator
    keeps the table's. That shows what a small group's sampling noise costs; it does not show the bias
    of having chosen the markers on those same noisy frequencies.
    """
    rng = np.random.default_rng(seed)
    freqs = frequency_matrix(markers, groups, floor)
    alleles = None if group_alleles is None else np.array([group_alleles[g] for g in groups], dtype=np.float64)
    rows: list[dict] = []
    for name, truth in mixtures.items():
        for share in missing:
            errors: dict[str, list[np.ndarray]] = {mode: [] for mode in ABSENT_MODES}
            for _ in range(replicates):
                drawn_from = freqs if alleles is None else np.clip(
                    rng.beta(freqs * alleles + 0.5, (1 - freqs) * alleles + 0.5), floor, 1 - floor)
                copies = simulate_copies(drawn_from, truth, rng)
                covered = rng.random(len(copies)) >= share
                for mode in ABSENT_MODES:
                    frame = variant_only_frame(markers, copies, covered, know_coverage=(mode == "restore"))
                    estimate = estimate_from_frame(frame, groups, mode, bootstrap=0)
                    errors[mode].append(np.array(estimate.proportions) - truth)
            for mode in ABSENT_MODES:
                stacked = np.vstack(errors[mode])
                present = truth > 0
                mean_error = stacked.mean(axis=0)
                rows.append({
                    "mixture": name, "missing": share, "absent": mode,
                    # The mean error of the group, among those the person has, that is furthest off.
                    "bias": float(mean_error[present][np.argmax(np.abs(mean_error[present]))]),
                    "rmse": float(np.sqrt((stacked**2).mean())),
                    "max_abs_error": float(np.abs(stacked).max()),
                    # The share given, on average, to groups the person has nothing of.
                    "wrongly_assigned": float(stacked[:, ~present].sum(axis=1).mean()),
                })
    return pl.DataFrame(rows)


