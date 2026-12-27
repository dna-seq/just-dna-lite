"""How much of a genome comes from Neanderthals: one number with its error (roadmap RM23).

The estimate is the f4 ratio of two Neanderthals (Patterson et al. 2012; used with these genomes by Prüfer et al.
2017), over sites where the Altai Neanderthal differs from the chimpanzee:

    share = sum (altai - chimp)(sample - africa) / sum (altai - chimp)(vindija - africa)

each letter being the frequency of the site's ``alt``. A genome with no more in common with the Altai Neanderthal
than the African reference people have scores 0; the Vindija Neanderthal itself scores 1. The error is a jackknife
over 5 Mb stretches of the genome. What it was measured on and what it does not mean:
``docs/ancestry/neanderthal_share.md``.

The panel (`build_panel`) is made from the Allen Ancient DNA Resource as the ancient mixture's is, with its marker
lift and genotype reader. It keeps every marker, transitions too: the Neanderthal genomes used are high-coverage
diploid ones whose damage was modelled when they were called.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl

from just_dna_pipelines.ancestry import mixture
from just_dna_pipelines.ancestry.ancient import genome_blocks
from just_dna_pipelines.ancestry.ancient_panel import lift_sites, package_file, read_alt_copies, read_janno

#: package -> the single genomes read from it, as the panel's columns name them.
GENOMES: dict[str, dict[str, str]] = {
    "AADR_v62_1240K_BeyondAncient": {"altai": "AltaiNeanderthal_snpAD.DG"},
    "AADR_v62_1240K_EuropeAncientNorth": {"vindija": "Vindija_snpAD.DG"},
    "AADR_v62_1240K_Modern": {"chimp": "Chimp.REF"},
}
#: The African reference people: every person of these groups. Yoruba of Nigeria, in two public collections.
AFRICAN_PACKAGE = "AADR_v62_1240K_Modern"
AFRICAN_GROUPS: tuple[str, ...] = ("Yoruba.DG", "YRI.DG")
#: A site needs this many African alleles read.
MIN_AFRICAN_ALLELES = 50
PANEL_COLUMNS: tuple[str, ...] = ("chrom", "pos", "ref", "alt", "altai", "vindija", "chimp", "x_africa", "n_africa")


def panel_from_copies(sites: pl.DataFrame, altai: np.ndarray, vindija: np.ndarray, chimp: np.ndarray,
                      africa: np.ndarray, min_african_alleles: int = MIN_AFRICAN_ALLELES) -> pl.DataFrame:
    """The panel from copies of ``alt`` (-1 missing) in the three genomes and, sites by people, in the Africans.

    A site where Altai and chimpanzee agree adds nothing to either sum of the ratio and is left out.
    """
    seen = africa >= 0
    return (
        sites.select("chrom", pl.col("pos").cast(pl.UInt32), "ref", "alt")
        .with_columns(
            altai=pl.Series(altai.astype(np.int8)), vindija=pl.Series(vindija.astype(np.int8)),
            chimp=pl.Series(chimp.astype(np.int8)),
            x_africa=pl.Series(np.where(seen, africa, 0).sum(axis=1).astype(np.uint16)),
            n_africa=pl.Series((2 * seen.sum(axis=1)).astype(np.uint16)),
        )
        .filter((pl.min_horizontal("altai", "vindija", "chimp") >= 0) & (pl.col("altai") != pl.col("chimp"))
                & (pl.col("n_africa") >= min_african_alleles))
        .sort(["chrom", "pos"])
    )


def build_panel(aadr_dir: Path, chain: Path, fasta: Path) -> pl.DataFrame:
    """The panel from the unpacked Poseidon packages of AADR v62.0 in `aadr_dir`."""
    sites, _ = lift_sites(package_file(aadr_dir / AFRICAN_PACKAGE, ".bim"), chain, fasta)
    copies: dict[str, np.ndarray] = {}
    for package, genomes in GENOMES.items():
        ids = read_janno(aadr_dir / package)["Poseidon_ID"].to_list()
        rows = np.array([ids.index(genome) for genome in genomes.values()], dtype=np.int64)
        read = read_alt_copies(aadr_dir / package, sites, rows)
        copies |= {name: read[:, i] for i, name in enumerate(genomes)}
    groups = read_janno(aadr_dir / AFRICAN_PACKAGE)["Group_Name"]
    africans = np.flatnonzero(groups.is_in(list(AFRICAN_GROUPS)).to_numpy())
    return panel_from_copies(sites, copies["altai"], copies["vindija"], copies["chimp"],
                             read_alt_copies(aadr_dir / AFRICAN_PACKAGE, sites, africans))


@dataclass(frozen=True)
class ShareFit:
    """The ratio as it came out (it can fall below 0 for a genome with none), its standard error, sites used."""

    share: float
    error: float
    sites: int


def fit_share(panel: pl.DataFrame, copies: np.ndarray) -> ShareFit:
    """The share of a genome with these ``copies`` of ``alt`` (0, 1 or 2; one per row of `panel`)."""
    africa = panel["x_africa"].to_numpy() / panel["n_africa"].to_numpy()
    lean = (panel["altai"].to_numpy() - panel["chimp"].to_numpy()) / 2
    top, bottom = lean * (copies / 2 - africa), lean * (panel["vindija"].to_numpy() / 2 - africa)
    _, block = np.unique(genome_blocks(panel), return_inverse=True)
    tops, bottoms = np.bincount(block, top), np.bincount(block, bottom)
    left_out = (tops.sum() - tops) / (bottoms.sum() - bottoms)
    n = len(left_out)
    error = float(np.sqrt((n - 1) / n * ((left_out - left_out.mean()) ** 2).sum()))
    return ShareFit(float(tops.sum() / bottoms.sum()), error, panel.height)


@dataclass(frozen=True)
class SampleShare:
    """One sample's share. `fit` is None where the file's absent positions cannot be read, or too few sites were."""

    fit: Optional[ShareFit]
    sites_in_panel: int
    sites_read: int
    sample: mixture.SampleMarkers


def estimate_sample(panel_path: Path, normalized: Path, min_sites: int = 0) -> SampleShare:
    """A sample's share, on the sites `mixture.likelihood_inputs` keeps under ``restore`` (as the ancient mixture)."""
    panel = pl.read_parquet(panel_path, columns=list(PANEL_COLUMNS))
    sample = mixture.read_sample(panel, normalized)
    if not sample.restoration_enabled:
        return SampleShare(None, panel.height, 0, sample)
    used, _ = mixture.likelihood_inputs(sample.frame, "restore")
    used = used.sort(["chrom", "pos"])
    fit = fit_share(used, used["copies"].to_numpy()) if used.height >= max(min_sites, 2) else None
    return SampleShare(fit, panel.height, used.height, sample)
