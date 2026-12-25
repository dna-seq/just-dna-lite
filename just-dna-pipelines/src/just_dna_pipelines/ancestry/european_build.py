"""Building the European model's file from reference genotypes (``pipelines ancestry build-european-model``).

The builder reads a folder of genotype matrices, not raw sequence data: the candidate markers with both reference
sets' genotypes at them. `scripts/ancestry/european_reference/` makes that folder with plink2 from the HGDP +
1000 Genomes panel (the PGS Catalog's ``pgsc_HGDP+1kGP_v1`` files) and the joint VCF of the public Ukrainian
genomes (GigaDB dataset 100835), in about an hour of 8 cores. The folder holds:

- ``sites.parquet``: one row per candidate marker (``chrom``, ``pos``, ``a1`` the alternate and ``a2`` the
  reference allele), with ``r2_02`` true for the markers kept by pruning at r2 < 0.2;
- ``G_panel.npy`` and ``G_cohort.npy``: alternate copies, markers by people, int8, -1 unknown;
- ``panel.ids`` and ``cohort.ids``: the people of the two matrices, one per line, in column order;
- ``unrelated.ids``: the panel's people left after its own relatedness cut;
- the panel's sample table (``GRCh38_HGDP+1kGP_ALL.psam``: ``#IID``, ``SuperPop``, ``Population``).

What the builder does with them: keeps the panel's unrelated Europeans and the cohort's people unrelated to the
second degree, drops the markers where the cohort's frequency is an outlier against both north-western Europeans
and Russians in the same direction (how a joint call's own artefacts look), forms the classes and fits the model
(`european.fit_model`). Every choice here is the research run's of 2026-12-25, so the same folder gives the
same model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from just_dna_pipelines.ancestry import european

#: The panel's sample table, as the PGS Catalog names it.
PANEL_SAMPLE_TABLE = "GRCh38_HGDP+1kGP_ALL.psam"
#: Panel populations joined into one class: CEU and GBR cannot be told apart, and HGDP and 1000 Genomes both
#: sampled Tuscans.
MERGED: dict[str, str] = {"CEU": "CEU_GBR", "GBR": "CEU_GBR", "Tuscan": "TSI", "BergamoItalian": "Bergamo"}
#: The panel's European populations a class is made of, in the model's order, where at least `MIN_CLASS_PEOPLE`
#: unrelated people are left (the Bergamo sample has fewer and is no class).
PANEL_CLASSES: tuple[str, ...] = ("CEU_GBR", "FIN", "IBS", "TSI", "French", "Russian", "Basque", "Sardinian",
                                  "Orcadian", "Adygei", "Bergamo")
MIN_CLASS_PEOPLE = 8
#: The class of the cohort's people, as the model's file names it.
COHORT_CLASS = "Ukrainian"
#: A prior worth this many alleles; chosen among 20, 60 and 200 by the log loss of five folds (0.58, 0.30, 0.35).
PRIOR_ALLELES = 60.0
#: Kinship above this is second degree or closer (KING's cut-off).
KINSHIP_CUTOFF = 0.0884
#: The cohort's relatedness is judged on this many of the pruned markers, drawn with this seed.
KINSHIP_MARKERS = 30_000
SEED = 20261225
#: A marker is dropped when the cohort's frequency is this many standard deviations from both comparison
#: populations in one direction, the pair's own differentiation counted in the deviation.
OUTLIER_Z = 3.5
OUTLIER_AGAINST: tuple[str, ...] = ("CEU_GBR", "Russian")


def allele_counts(copies: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Alternate alleles and alleles read per site, for sites by people copies (-1 unknown)."""
    known = copies >= 0
    return np.where(known, copies, 0).sum(axis=1, dtype=np.int64), 2 * known.sum(axis=1, dtype=np.int64)


def hudson_fst(c1: np.ndarray, n1: np.ndarray, c2: np.ndarray, n2: np.ndarray) -> float:
    """Hudson's Fst between two groups as a ratio of sums (Bhatia et al. 2013), over sites both read at four
    alleles or more."""
    use = (n1 >= 4) & (n2 >= 4)
    p1, p2 = c1 / np.maximum(n1, 1), c2 / np.maximum(n2, 1)
    num = (p1 - p2) ** 2 - p1 * (1 - p1) / np.maximum(n1 - 1, 1) - p2 * (1 - p2) / np.maximum(n2 - 1, 1)
    den = p1 * (1 - p2) + p2 * (1 - p1)
    return float(np.where(use, num, 0.0).sum() / np.where(use, den, 0.0).sum())


def unrelated(copies: np.ndarray, cutoff: float = KINSHIP_CUTOFF) -> np.ndarray:
    """Which people stay when the most related person is removed until no pair's KING-robust kinship is above
    `cutoff`: a mask over the columns of sites by people copies."""
    known = (copies >= 0).astype(np.float32)
    het = (copies == 1).astype(np.float32)
    hom_ref = (copies == 0).astype(np.float32)
    hom_alt = (copies == 2).astype(np.float32)
    opposite = hom_ref.T @ hom_alt + hom_alt.T @ hom_ref
    het_where_known = het.T @ known
    kinship = (het.T @ het - 2 * opposite) / np.maximum(het_where_known + het_where_known.T, 1)
    np.fill_diagonal(kinship, 0)
    keep = np.ones(copies.shape[1], dtype=bool)
    while True:
        among = np.where(keep[:, None] & keep[None, :], kinship, 0)
        degree = (among > cutoff).sum(axis=1)
        if degree.max() == 0:
            return keep
        keep[int(np.argmax(degree))] = False


@dataclass(frozen=True)
class Built:
    """The fitted model with what the build counted on the way."""

    fitted: european.Fitted
    people: dict[str, int]  # per class
    pruned_sites: int
    outlier_sites: int
    cohort_kept: int
    cohort_total: int


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").split("\n") if line]


def build_from_matrices(data_dir: Path, panel_sample_table: Path, prior_alleles: float = PRIOR_ALLELES) -> Built:
    """The model from the reference folder described in this module's docstring (about a minute and a half on 4 cores, 4 GB)."""
    sites = pl.read_parquet(data_dir / "sites.parquet").with_columns(pl.col("chrom").cast(pl.String))
    panel = np.load(data_dir / "G_panel.npy", mmap_mode="r")
    cohort = np.load(data_dir / "G_cohort.npy", mmap_mode="r")
    panel_ids = _lines(data_dir / "panel.ids")
    cohort_ids = _lines(data_dir / "cohort.ids")
    table = pl.DataFrame({"iid": panel_ids}).join(
        pl.read_csv(panel_sample_table, separator="\t").rename({"#IID": "iid"}), on="iid", how="left", maintain_order="left")
    population = np.array([MERGED.get(p, p) for p in table["Population"].to_list()])
    kept = set(_lines(data_dir / "unrelated.ids"))
    european_people = np.array([i in kept for i in panel_ids]) & (np.array(table["SuperPop"].to_list()) == "EUR")
    pruned = sites["r2_02"].to_numpy()

    rng = np.random.default_rng(SEED)
    judged_on = np.sort(rng.choice(np.flatnonzero(pruned), KINSHIP_MARKERS, replace=False))
    cohort_keep = unrelated(np.asarray(cohort[judged_on]))
    cohort_copies = np.asarray(cohort[:, cohort_keep])

    # The cohort was called in one joint file: a marker where it stands apart from both a western and an eastern
    # comparison population, the same way, further than their differentiation allows, is more likely the call's.
    cohort_alt, cohort_n = allele_counts(cohort_copies)
    cohort_p = cohort_alt / cohort_n
    z: dict[str, np.ndarray] = {}
    for name in OUTLIER_AGAINST:
        alt, n = allele_counts(np.asarray(panel[:, european_people & (population == name)]))
        fst = hudson_fst(cohort_alt[pruned], cohort_n[pruned], alt[pruned], n[pruned])
        pooled = (cohort_alt + alt) / (cohort_n + n)
        z[name] = (cohort_p - alt / n) / np.sqrt(
            np.maximum(pooled * (1 - pooled), 1e-4) * (1 / cohort_n + 1 / n + 2 * max(fst, 0)))
    first, second = (z[name] for name in OUTLIER_AGAINST)
    outlier = (np.abs(first) > OUTLIER_Z) & (np.abs(second) > OUTLIER_Z) & (np.sign(first) == np.sign(second))
    use = pruned & ~outlier

    blocks, classes = [], []
    for name in PANEL_CLASSES:
        members = european_people & (population == name)
        if members.sum() >= MIN_CLASS_PEOPLE:
            blocks.append(np.asarray(panel[:, members])[use])
            classes.append(name)
    blocks.append(cohort_copies[use])
    classes.append(COHORT_CLASS)
    labels = np.concatenate([np.full(block.shape[1], k) for k, block in enumerate(blocks)])
    model_sites = sites.filter(pl.Series(use)).select("chrom", "pos", ref="a2", alt="a1")
    fitted = european.fit_model(model_sites, np.concatenate(blocks, axis=1), labels, tuple(classes), prior_alleles)
    return Built(
        fitted=fitted, people={name: int((labels == k).sum()) for k, name in enumerate(classes)},
        pruned_sites=int(pruned.sum()), outlier_sites=int((pruned & outlier).sum()),
        cohort_kept=int(cohort_keep.sum()), cohort_total=len(cohort_ids),
    )
