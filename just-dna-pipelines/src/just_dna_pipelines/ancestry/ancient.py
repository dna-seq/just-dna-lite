"""A genome as a mixture of three ancient source populations of Europe (roadmap RM23).

The sources are groups of ancient people of the Allen Ancient DNA Resource (`ancient_panel`): Western
hunter-gatherers, early farmers and Steppe herders. The panel holds, per site, each source's count of the
alternate allele ``x`` among the ``n`` alleles read there. A person is described as the mixture of the
sources' allele frequencies that fits their genotypes best. How it was measured and what a share does and
does not mean: ``docs/ancestry/ancient_mixture.md``.

**The estimator subtracts each source's sampling noise.** A source is a few dozen people, most of them one
allele each, so a frequency rests on tens of alleles. A fit that takes such frequencies as exact (the
gnomAD mixture's likelihood, `mixture.fit_admixture`) is biased: the noise makes a source look less like its
own people than it is, the more so the fewer its alleles (a person wholly of the thinnest source came back
as 72 to 81 % of it). Here the shares ``q`` minimise, over the simplex,

    ``sum_s (y_s - sum_k q_k f_ks)^2 - sum_k q_k^2 v_ks``

where ``y`` is the person's alternate-allele share at a site (0, 0.5, 1), ``f_ks = x_ks / n_ks`` and
``v_ks = f_ks (1 - f_ks) / (n_ks - 1)`` is the unbiased estimate of the sampling variance of ``f_ks``: the
correction the f-statistics of ADMIXTOOLS make (Patterson et al. 2012). Three sources are solved exactly,
every subset of them tried. Intervals are a block bootstrap over stretches of the genome.

**Distance from the model.** With ``p = sum_k q_k f_k`` and ``h`` the heterozygous indicator,

    ``sum_s [(y_s - p_s)^2 - h_s / 4 - sum_k q_k^2 v_ks] / sum_s p_s (1 - p_s)``

estimates the squared frequency difference between the person's own population and the fitted mixture, over
heterozygosity. It is near zero for a mixture of the sources and grows with ancestry they lack. `fit_verdict`
turns it into ``inside``, ``edge`` or ``outside``.

**It needs a genotype at every site it uses**, so a file whose absent positions cannot be read as reference
(an exome, a gVCF, a lifted file) gets no estimate here: `estimate_sample` then returns no shares, and the
caller says why. Absent sites are read exactly as the gnomAD mixture reads them (`mixture.read_sample`).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

import numpy as np
import polars as pl

from just_dna_pipelines.ancestry import mixture

#: The sources, as the panel's ``x_<source>`` / ``n_<source>`` columns name them.
SOURCES: tuple[str, ...] = ("whg", "farmer", "steppe")
#: A site is used when every source has at least this many alleles counted there.
MIN_ALLELES: int = 20
BLOCK_BP: int = 5_000_000
BOOTSTRAP_REPLICATES: int = 200
#: Above this distance from the model no shares are given: just above the largest value among 254 present-day
#: Europeans read from whole genomes (0.054; docs/ancestry/ancient_mixture.md, "The out-of-range check").
DISTANCE_LIMIT: float = 0.06
#: A source whose share (or the lower end of its interval) is below this is at zero.
EDGE_SHARE: float = 0.01
#: Allele pairs that read the same on both strands; a site with one is never used.
STRAND_AMBIGUOUS: frozenset[frozenset[str]] = frozenset({frozenset("AT"), frozenset("CG")})

Fit = Literal["inside", "edge", "outside"]


# --------------------------------------------------------------------------- the panel


@dataclass
class Panel:
    """Sites and, per source, the alternate-allele count ``x`` and the alleles counted ``n`` (sites by sources)."""

    sites: pl.DataFrame  # chrom, pos, ref, alt, sorted by chrom and pos
    x: np.ndarray
    n: np.ndarray
    sources: tuple[str, ...]

    @property
    def frequencies(self) -> np.ndarray:
        """Observed frequencies ``x / n``."""
        return self.x / self.n

    @property
    def noise(self) -> np.ndarray:
        """Unbiased estimate of each frequency's sampling variance."""
        f = self.frequencies
        return f * (1 - f) / np.maximum(self.n - 1, 1)

    def frame(self) -> pl.DataFrame:
        """The sites with each source's counts as columns, so a join keeps them beside their site."""
        return self.sites.with_columns(
            [pl.Series(f"x_{s}", self.x[:, i]) for i, s in enumerate(self.sources)]
            + [pl.Series(f"n_{s}", self.n[:, i]) for i, s in enumerate(self.sources)]
        )


def panel_from_frame(table: pl.DataFrame, sources: tuple[str, ...] = SOURCES, min_alleles: int = MIN_ALLELES) -> Panel:
    """The usable sites of a count table: two-base alleles that are not a strand-ambiguous pair, and every
    source with at least `min_alleles` alleles. One row per position, sorted."""
    bases = pl.col("ref").is_in(list("ACGT")) & pl.col("alt").is_in(list("ACGT")) & (pl.col("ref") != pl.col("alt"))
    ambiguous = pl.any_horizontal([
        ((pl.col("ref") == a) & (pl.col("alt") == b)) | ((pl.col("ref") == b) & (pl.col("alt") == a))
        for a, b in (sorted(pair) for pair in STRAND_AMBIGUOUS)
    ])
    table = (
        table.with_columns(pl.col("chrom").cast(pl.String).str.replace("^chr", ""), pl.col("pos").cast(pl.Int64))
        .filter(bases & ~ambiguous)
        .filter(pl.all_horizontal([pl.col(f"n_{s}") >= min_alleles for s in sources]))
        .unique(["chrom", "pos"], keep="first", maintain_order=True)
        .sort(["chrom", "pos"])
    )
    x = table.select([f"x_{s}" for s in sources]).to_numpy().astype(np.float64)
    n = table.select([f"n_{s}" for s in sources]).to_numpy().astype(np.float64)
    return Panel(table.select("chrom", "pos", "ref", "alt"), x, n, sources)


def read_panel(path: Path, sources: tuple[str, ...] = SOURCES, min_alleles: int = MIN_ALLELES) -> Panel:
    """The panel file (`ancient_panel.write_panel`) as a `Panel`."""
    return panel_from_frame(pl.read_parquet(path), sources, min_alleles)


def genome_blocks(sites: pl.DataFrame, block_bp: int = BLOCK_BP) -> np.ndarray:
    """Each site's stretch of `block_bp` base pairs, as an index, for the bootstrap."""
    labels = (sites["chrom"] + ":" + (sites["pos"] // block_bp).cast(pl.String)).to_numpy()
    return np.unique(labels, return_inverse=True)[1]


# --------------------------------------------------------------------------- the estimator


def solve_on_simplex(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The ``q`` on the simplex minimising ``q'Aq - 2b'q``: the best stationary point over every set of sources."""
    k = len(b)
    best_value, best = np.inf, np.full(k, 1.0 / k)
    for subset in range(1, 2**k):
        active = [i for i in range(k) if subset >> i & 1]
        system = np.zeros((len(active) + 1, len(active) + 1))
        system[:-1, :-1] = 2 * a[np.ix_(active, active)]
        system[:-1, -1] = 1.0
        system[-1, :-1] = 1.0
        solution = np.linalg.lstsq(system, np.append(2 * b[active], 1.0), rcond=None)[0][:-1]
        if np.any(solution < -1e-9) or abs(solution.sum() - 1) > 1e-6:
            continue
        q = np.zeros(k)
        q[active] = np.clip(solution, 0.0, None)
        value = float(q @ a @ q - 2 * b @ q)
        if value < best_value:
            best_value, best = value, q / q.sum()
    return best


def distance_from_model(
    share: np.ndarray, heterozygous: np.ndarray, frequencies: np.ndarray, noise: np.ndarray, q: np.ndarray
) -> float:
    """Squared frequency distance between a diploid person's population and the mixture ``q``, over heterozygosity.

    It assumes the person's two alleles at a site are drawn from one population. **It does not see a person
    whose parents come from two populations**: for a child of parents with frequencies ``a`` and ``b`` the
    ``- heterozygous / 4`` term takes ``(a - b)^2 / 4`` off, so a child of a European and an East Asian parent
    scores lower than a European does (measured by the independent review, 2026-12-25). `heterozygosity_excess`
    is the statistic that sees such a person, and the run's gate on the gnomAD mixture refuses them.
    """
    p = frequencies @ q
    excess = (share - p) ** 2 - heterozygous / 4.0 - noise @ (q**2)
    return float(excess.sum() / (p * (1 - p)).sum())


def heterozygosity_excess(heterozygous: np.ndarray, frequencies: np.ndarray, noise: np.ndarray, q: np.ndarray) -> float:
    """How many more sites are heterozygous than the fitted mixture predicts, as a share of the prediction.

    A person of one randomly mating population with frequency ``p`` is heterozygous at ``2p(1 - p)`` of sites.
    A child of parents from two populations (``a`` and ``b``) is heterozygous at ``a(1 - b) + b(1 - a)``, which
    is ``(a - b)^2 / 2`` more than at their mean frequency: positive, and larger the further apart the parents.
    A grandchild keeps half of it. Parents who are related, and heterozygous positions a file misses, make it
    negative. ``2 sum_k q_k^2 v_k`` is added to the prediction because ``2f(1 - f)`` of a noisy frequency
    underestimates ``2p(1 - p)`` by twice its variance.
    """
    p = frequencies @ q
    expected = 2 * p * (1 - p) + 2 * (noise @ (q**2))
    return float((heterozygous - expected).sum() / expected.sum())


@dataclass
class MomentFit:
    """Shares over the sources, their bootstrap interval (``nan`` without draws) and the distance from the model."""

    q: np.ndarray
    low: np.ndarray
    high: np.ndarray
    distance: float
    sites: int
    het_excess: float = 0.0


def moment_fit(
    copies: np.ndarray,
    frequencies: np.ndarray,
    noise: np.ndarray,
    blocks: np.ndarray,
    bootstrap: int = 0,
    seed: int = 0,
    subtract_noise: bool = True,
) -> MomentFit:
    """Least squares on the sources' frequencies with their sampling noise subtracted, for a diploid person.

    `copies` holds the person's alternate copies per site (0, 1, 2), every site read. `subtract_noise=False`
    is the plain least squares, kept to measure what the correction is worth; nothing serves it.
    """
    share = copies.astype(np.float64) / 2.0
    n_blocks = int(blocks.max()) + 1
    k = frequencies.shape[1]
    a_blocks = np.zeros((n_blocks, k, k))
    np.add.at(a_blocks, blocks, frequencies[:, :, None] * frequencies[:, None, :])
    d_blocks = np.zeros((n_blocks, k))
    np.add.at(d_blocks, blocks, noise if subtract_noise else np.zeros_like(noise))
    b_blocks = np.zeros((n_blocks, k))
    np.add.at(b_blocks, blocks, frequencies * share[:, None])

    def solve(weights: np.ndarray) -> np.ndarray:
        a = np.tensordot(weights, a_blocks, axes=1) - np.diag(weights @ d_blocks)
        return solve_on_simplex(a, weights @ b_blocks)

    q = solve(np.ones(n_blocks))
    low = high = np.full(k, np.nan)
    if bootstrap > 0:
        rng = np.random.default_rng(seed)
        draws = np.array([
            solve(np.bincount(rng.integers(0, n_blocks, n_blocks), minlength=n_blocks).astype(np.float64))
            for _ in range(bootstrap)
        ])
        low, high = np.quantile(draws, 0.025, axis=0), np.quantile(draws, 0.975, axis=0)
    heterozygous = (copies == 1).astype(np.float64)
    return MomentFit(q, low, high, distance_from_model(share, heterozygous, frequencies, noise, q), len(share),
                     heterozygosity_excess(heterozygous, frequencies, noise, q))


def fit_verdict(distance: float, lowest: float, limit: float = DISTANCE_LIMIT) -> Fit:
    """What the shares may be taken for: ``outside`` the sources, at their ``edge``, or ``inside``.

    ``outside``: the person's population is further from every mixture of the sources than present-day
    Europeans are; the shares mean nothing. ``edge``: the fit is close, but a source sits at zero, which is
    where people with ancestry the sources lack end up (the Caucasus, the Near East). `lowest` is the smallest
    share, or the smallest lower interval end when there is one.
    """
    if distance > limit:
        return "outside"
    return "edge" if lowest < EDGE_SHARE else "inside"


def fit_copies(panel: Panel, copies: np.ndarray, bootstrap: int = 0, seed: int = 0) -> tuple[MomentFit, Fit]:
    """One diploid person from alternate copies per panel site (-1 where no genotype was read), with the verdict."""
    seen = copies >= 0
    fit = moment_fit(copies[seen], panel.frequencies[seen], panel.noise[seen], genome_blocks(panel.sites)[seen],
                     bootstrap, seed)
    lowest = float(fit.low.min()) if bootstrap > 0 else float(fit.q.min())
    return fit, fit_verdict(fit.distance, lowest)


# --------------------------------------------------------------------------- a sample


@dataclass
class SampleEstimate:
    """One sample against the panel. `fit` and `verdict` are None where the file's absences cannot be read."""

    sources: tuple[str, ...]
    fit: Optional[MomentFit]
    verdict: Optional[Fit]
    sites_in_panel: int
    sites_read: int  # called or restored, outside the hard-region mask
    marker_status: dict[str, int]
    restoration_enabled: bool
    restoration: str
    hard_region_mask: bool
    hard_regions_reason: str
    left_out_in_hard_regions: int


def estimate_sample(
    panel_path: Path, normalized: Path, bootstrap: int = BOOTSTRAP_REPLICATES, seed: int = 0, min_sites: int = 0
) -> SampleEstimate:
    """A sample's shares of the sources from its normalized parquet.

    The sites read are those `mixture.read_sample` reads and `mixture.likelihood_inputs` keeps under
    ``restore``: passing calls and absent sites restoration reads as reference, both outside the hard-region
    mask. Where restoration is off for the file, and where fewer than `min_sites` sites are read, nothing is
    fitted.
    """
    panel = read_panel(panel_path)
    sample = mixture.read_sample(panel.frame(), normalized)

    def answer(fit: Optional[MomentFit], verdict: Optional[Fit], sites_read: int) -> SampleEstimate:
        return SampleEstimate(
            sources=panel.sources, fit=fit, verdict=verdict, sites_in_panel=panel.sites.height,
            sites_read=sites_read, marker_status=sample.counts, restoration_enabled=sample.restoration_enabled,
            restoration=sample.restoration_reason, hard_region_mask=sample.hard_region_mask,
            hard_regions_reason=sample.hard_regions_reason,
            left_out_in_hard_regions=sample.called_in_hard_regions if sample.restoration_enabled else 0,
        )

    if not sample.restoration_enabled:
        return answer(None, None, 0)
    used, _ = mixture.likelihood_inputs(sample.frame, "restore")
    used = used.sort(["chrom", "pos"])
    if used.height < max(min_sites, len(panel.sources) + 1):
        return answer(None, None, used.height)
    # The counts travelled with their sites through the join, so they are taken from the rows that were read.
    read = Panel(
        used.select("chrom", "pos", "ref", "alt"),
        used.select([f"x_{s}" for s in panel.sources]).to_numpy().astype(np.float64),
        used.select([f"n_{s}" for s in panel.sources]).to_numpy().astype(np.float64),
        panel.sources,
    )
    fit, verdict = fit_copies(read, used["copies"].to_numpy().astype(np.int8), bootstrap, seed)
    return answer(fit, verdict, used.height)
