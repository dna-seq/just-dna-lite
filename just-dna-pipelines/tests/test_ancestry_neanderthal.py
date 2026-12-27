"""The Neanderthal share (`ancestry.neanderthal`). Truth is the simulation's own parameter; seeds are fixed."""

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from just_dna_pipelines.ancestry import compute, mixture, models, neanderthal
from just_dna_pipelines.ancestry.models import NEANDERTHAL_SHARE

N_SITES = 60_000
AFRICANS = 60


class World:
    """An ancestor whose descendants are Africans and Neanderthals; a person is African but for `share` of the genome."""

    def __init__(self, seed: int) -> None:
        self.rng = np.random.default_rng(seed)
        self.africa = self.rng.uniform(0.02, 0.98, N_SITES)
        self.archaic = np.where(self.rng.random(N_SITES) < 0.5, self.africa, self.rng.integers(0, 2, N_SITES))
        self.sites = pl.DataFrame({
            "chrom": np.repeat([str(c) for c in range(1, 11)], N_SITES // 10),
            "pos": np.tile(np.arange(1, N_SITES // 10 + 1) * 10_000, 10), "ref": ["A"] * N_SITES, "alt": ["C"] * N_SITES})
        draw = self.rng.binomial
        self.altai, self.vindija = draw(2, self.archaic), draw(2, self.archaic)
        self.chimp = 2 * self.rng.integers(0, 2, N_SITES)
        self.africans = draw(2, self.africa[:, None], size=(N_SITES, AFRICANS))
        self.panel = neanderthal.panel_from_copies(self.sites, self.altai, self.vindija, self.chimp, self.africans)

    def person(self, share: float) -> np.ndarray:
        """Copies at the panel's sites; each allele is Neanderthal with probability `share`."""
        copies = self.rng.binomial(2, (1 - share) * self.africa + share * self.archaic)
        return (self.sites.with_columns(pl.col("pos").cast(pl.UInt32), copies=pl.Series(copies))
                .join(self.panel, on=["chrom", "pos"], how="semi").sort(["chrom", "pos"])["copies"].to_numpy())


@pytest.fixture(scope="module")
def world() -> World:
    return World(7)


@pytest.mark.parametrize("share", [0.0, 0.02, 0.10, 0.50, 1.0])
def test_a_made_share_is_found_within_its_own_error(world: World, share: float) -> None:
    fits = [neanderthal.fit_share(world.panel, world.person(share)) for _ in range(12)]
    shares, errors = np.array([f.share for f in fits]), np.array([f.error for f in fits])
    # The error is one person's, so the mean of twelve lies well inside it, and the people scatter by about it.
    assert abs(shares.mean() - share) < errors.mean()
    assert 0.4 < shares.std(ddof=1) / errors.mean() < 1.8


def test_the_panel_keeps_only_sites_that_say_something() -> None:
    sites = pl.DataFrame({"chrom": ["2", "1", "1", "1", "1"], "pos": [5, 40, 10, 20, 30], "ref": ["A"] * 5, "alt": ["C"] * 5})
    africa = np.tile(np.array([0, 1, 2, -1], dtype=np.int8), (5, 1))
    africa[4] = -1
    built = neanderthal.panel_from_copies(
        sites, altai=np.array([2, 2, 0, -1, 2]), vindija=np.array([2, 1, 0, 0, 2]),
        chimp=np.array([0, 0, 0, 0, 0]), africa=africa, min_african_alleles=6)
    # 1:10 Altai is like the chimpanzee, 1:20 Altai is missing, 1:30 no African was read.
    assert built.select("chrom", "pos", "x_africa", "n_africa").rows() == [("1", 40, 3, 6), ("2", 5, 3, 6)]
    assert tuple(built.columns) == neanderthal.PANEL_COLUMNS


def _found(share: float, error: float, restoration: bool = True) -> neanderthal.SampleShare:
    sample = mixture.SampleMarkers(pl.DataFrame(), restoration, "the file is an exome", {"called": 3, "restored": 4},
                                   hard_region_mask=True, hard_regions_reason="", called_in_hard_regions=1)
    fit = neanderthal.ShareFit(share, error, 7) if restoration else None
    return neanderthal.SampleShare(fit, 9, 7, sample)


def test_a_served_share_never_falls_below_zero_and_keeps_its_interval() -> None:
    none = compute.neanderthal_result(_found(-0.002, 0.003))
    assert none["share"] == none["low"] == 0.0 and none["high"] == pytest.approx(0.0039, abs=1e-4)
    some = compute.neanderthal_result(_found(0.02, 0.003))
    assert (some["low"], some["share"], some["high"]) == (0.0141, 0.02, 0.0259)
    assert some["reading"] == models.NEANDERTHAL_READING and "shares" not in some
    assert some["markers"]["used"] == 7 and some["markers"]["in_table"] == 9
    assert [row["name"] for row in some["comparison"]] == [name for name, _, _ in models.NEANDERTHAL_COMPARISON]


def test_no_share_where_absent_positions_cannot_be_read_or_too_few_were(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(compute, "verified_path", lambda *_: tmp_path / "panel.parquet")
    monkeypatch.setattr(neanderthal, "estimate_sample", lambda *_, **__: _found(0.02, 0.003, restoration=False))
    refused = compute.run_neanderthal_share(tmp_path, False)
    assert (refused.status, refused.result) == ("not_assessed", None) and "the file is an exome" in refused.reason
    few = neanderthal.SampleShare(None, 185_779, 1_200, _found(0.02, 0.003).sample)
    monkeypatch.setattr(neanderthal, "estimate_sample", lambda *_, **__: few)
    refused = compute.run_neanderthal_share(tmp_path, False)
    assert refused.status == "not_assessed" and "1,200" in refused.reason and "90,000" in refused.reason


def test_the_model_is_registered_with_its_runner() -> None:
    assert compute.RUNNERS[NEANDERTHAL_SHARE.id] is compute.run_neanderthal_share
    assert NEANDERTHAL_SHARE.kind == "share" and models.NEANDERTHAL_READING in NEANDERTHAL_SHARE.caveats
