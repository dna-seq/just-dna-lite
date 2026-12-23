"""The admixture estimator (scripts/ancestry/admixture_estimate.py) on a small synthetic frequency table.

Every truth is the simulation's own parameter or is worked out here; seeds are fixed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from just_dna_pipelines.annotation import restoration

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ancestry"))

import admixture_estimate as ae  # noqa: E402

GROUPS = ("north", "south", "east", "west")


def synthetic_markers(seed: int, n: int) -> pl.DataFrame:
    """Markers whose group frequencies scatter round a shared one (Balding-Nichols, F_ST 0.15)."""
    rng = np.random.default_rng(seed)
    ancestral = rng.uniform(0.05, 0.95, n)
    fst = 0.15
    freqs = rng.beta(ancestral[:, None] * (1 - fst) / fst, (1 - ancestral[:, None]) * (1 - fst) / fst,
                     size=(n, len(GROUPS)))
    chrom = np.repeat(["1", "2", "3", "4"], n // 4)
    pos = np.tile(np.arange(1, n // 4 + 1) * 10_000, 4)
    return pl.DataFrame({
        "chrom": chrom, "pos": pos, "ref": ["A"] * n, "alt": ["G"] * n,
        **{f"AF_{g}": freqs[:, i].astype(np.float32) for i, g in enumerate(GROUPS)},
    }).with_columns(pl.col("pos").cast(pl.Int64))


@pytest.fixture(scope="module")
def markers() -> pl.DataFrame:
    return synthetic_markers(seed=11, n=40_000)


@pytest.fixture(scope="module")
def freqs(markers: pl.DataFrame) -> np.ndarray:
    return ae.frequency_matrix(markers, GROUPS)


def none_truncated(n: int) -> np.ndarray:
    return np.zeros(n, dtype=bool)


@pytest.mark.parametrize("truth", [
    (1.0, 0.0, 0.0, 0.0),
    (0.5, 0.5, 0.0, 0.0),
    (0.25, 0.0, 0.75, 0.0),
    (0.4, 0.3, 0.2, 0.1),
])
def test_the_fit_recovers_the_mixture_a_person_was_drawn_from(freqs: np.ndarray, truth: tuple[float, ...]) -> None:
    q = np.array(truth)
    copies = ae.simulate_copies(freqs, q, np.random.default_rng(3))
    fit = ae.fit_admixture(copies, freqs)
    assert fit.converged
    assert fit.q.sum() == pytest.approx(1.0)
    assert (fit.q >= 0).all()
    assert np.abs(fit.q - q).max() < 0.03
    # The maximum is a maximum: no better than it at the truth, nor at other points of the simplex.
    weights, truncated = np.ones(len(copies)), none_truncated(len(copies))
    clipped = np.clip(q, 1e-9, None) / np.clip(q, 1e-9, None).sum()
    assert fit.log_likelihood >= ae.log_likelihood(clipped, copies, freqs, truncated, weights) - 1e-6
    for other in np.random.default_rng(5).dirichlet(np.ones(len(q)), 20):
        assert fit.log_likelihood >= ae.log_likelihood(other, copies, freqs, truncated, weights)


@pytest.mark.parametrize("truncate", [False, True])
def test_an_em_step_never_lowers_the_likelihood(freqs: np.ndarray, truncate: bool) -> None:
    rng = np.random.default_rng(8)
    copies = ae.simulate_copies(freqs, np.array([0.1, 0.2, 0.3, 0.4]), rng).astype(np.float64)
    keep = copies >= 1 if truncate else np.ones(len(copies), dtype=bool)
    args = (copies[keep], freqs[keep], np.full(int(keep.sum()), truncate), np.ones(int(keep.sum())))
    q = np.array([0.7, 0.1, 0.1, 0.1])
    values = [ae.log_likelihood(q, *args)]
    for _ in range(30):
        q = ae.em_step(q, *args)
        values.append(ae.log_likelihood(q, *args))
    assert q.sum() == pytest.approx(1.0)
    assert all(b >= a - 1e-9 for a, b in zip(values, values[1:]))
    assert values[-1] > values[0]


def test_squarem_reaches_the_plain_em_maximum(freqs: np.ndarray) -> None:
    copies = ae.simulate_copies(freqs, np.array([0.6, 0.0, 0.4, 0.0]), np.random.default_rng(21)).astype(np.float64)
    args = (copies, freqs, none_truncated(len(copies)), np.ones(len(copies)))
    q = np.full(4, 0.25)
    for _ in range(3000):
        q = ae.em_step(q, *args)
    fit = ae.fit_admixture(copies, freqs)
    assert np.abs(fit.q - q).max() < 1e-4
    assert fit.iterations < 3000


@pytest.mark.parametrize("truncate", [False, True])
def test_a_start_at_the_wrong_corner_still_reaches_the_maximum(freqs: np.ndarray, truncate: bool) -> None:
    """A group started at almost nothing barely moves under EM, which must not be taken for convergence."""
    truth = np.array([0.25, 0.0, 0.75, 0.0])
    copies = ae.simulate_copies(freqs, truth, np.random.default_rng(13))
    keep = copies >= 1 if truncate else np.ones(len(copies), dtype=bool)
    truncated = np.full(int(keep.sum()), truncate)
    reference = ae.fit_admixture(copies[keep], freqs[keep], truncated)
    corner = np.array([1e-12, 1.0, 1e-12, 1e-12])
    fit = ae.fit_admixture(copies[keep], freqs[keep], truncated, start=corner)
    assert fit.converged
    assert np.abs(fit.q - reference.q).max() < 1e-3
    assert np.abs(fit.q - truth).max() < 0.04
    assert fit.log_likelihood == pytest.approx(reference.log_likelihood, abs=1e-2)


def simulated_frames(markers: pl.DataFrame, freqs: np.ndarray, truth: np.ndarray, missing: float,
                     seed: int) -> dict[str, pl.DataFrame]:
    rng = np.random.default_rng(seed)
    copies = ae.simulate_copies(freqs, truth, rng)
    covered = rng.random(len(copies)) >= missing
    return {mode: ae.variant_only_frame(markers, copies, covered, know_coverage=(mode == "restore"))
            for mode in ae.ABSENT_MODES}


def test_a_variant_only_file_is_read_without_bias_unless_absence_is_taken_for_reference(
    markers: pl.DataFrame, freqs: np.ndarray
) -> None:
    """With 60% of the markers not covered: restoring only covered sites and the truncated likelihood both
    recover the mixture, and reading every absent marker as reference does not."""
    truth = np.array([0.5, 0.0, 0.5, 0.0])
    errors: dict[str, list[np.ndarray]] = {mode: [] for mode in ae.ABSENT_MODES}
    for seed in range(8):
        frames = simulated_frames(markers, freqs, truth, missing=0.6, seed=100 + seed)
        for mode, frame in frames.items():
            estimate = ae.estimate_from_frame(frame, GROUPS, mode, bootstrap=0)
            errors[mode].append(np.array(estimate.proportions) - truth)
    worst = {mode: float(np.abs(np.vstack(rows).mean(axis=0)).max()) for mode, rows in errors.items()}
    assert worst["restore"] < 0.02
    assert worst["truncated"] < 0.03
    assert worst["hom-ref"] > 5 * max(worst["restore"], worst["truncated"])


def test_with_nothing_missing_restoring_and_reading_absence_as_reference_agree(
    markers: pl.DataFrame, freqs: np.ndarray
) -> None:
    frames = simulated_frames(markers, freqs, np.array([0.25, 0.75, 0.0, 0.0]), missing=0.0, seed=4)
    restored = ae.estimate_from_frame(frames["restore"], GROUPS, "restore", bootstrap=0)
    naive = ae.estimate_from_frame(frames["hom-ref"], GROUPS, "hom-ref", bootstrap=0)
    assert restored.proportions == pytest.approx(naive.proportions, abs=1e-9)
    assert restored.markers_used == markers.height


def test_the_simulation_table_shows_each_reading_s_error(markers: pl.DataFrame) -> None:
    table = markers.head(12_000)
    mixtures = ae.scenario_mixtures(GROUPS, [("north", "east")])
    assert list(mixtures) == ["100 north", "100 south", "100 east", "100 west", "50 north / 50 east", "25 north / 75 east"]
    assert all(q.sum() == pytest.approx(1.0) for q in mixtures.values())
    assert mixtures["25 north / 75 east"].tolist() == [0.25, 0.0, 0.75, 0.0]
    chosen = {k: mixtures[k] for k in ("100 west", "25 north / 75 east")}
    result = ae.run_simulation(table, GROUPS, chosen, missing=(0.0, 0.6), replicates=4, seed=1)
    assert result.height == len(chosen) * 2 * len(ae.ABSENT_MODES)

    def rmse(mixture: str, missing: float, mode: str) -> float:
        return result.filter((pl.col("mixture") == mixture) & (pl.col("missing") == missing)
                             & (pl.col("absent") == mode))["rmse"][0]

    for mixture in chosen:
        assert rmse(mixture, 0.0, "restore") == pytest.approx(rmse(mixture, 0.0, "hom-ref"))
        assert rmse(mixture, 0.6, "hom-ref") > 3 * rmse(mixture, 0.6, "restore")
        assert rmse(mixture, 0.6, "restore") > rmse(mixture, 0.0, "restore")  # fewer markers, more error
    # Frequencies known only from 40 alleles a group mislead the estimator more than exact ones.
    noisy = ae.run_simulation(table, GROUPS, chosen, missing=(0.0,), replicates=4, seed=1,
                              group_alleles={g: 40 for g in GROUPS})
    exact = result.filter((pl.col("missing") == 0.0) & (pl.col("absent") == "restore"))["rmse"].mean()
    assert noisy.filter(pl.col("absent") == "restore")["rmse"].mean() > exact


def test_which_markers_enter_the_likelihood(markers: pl.DataFrame) -> None:
    frame = markers.head(6).with_columns(
        status=pl.Series(["called", "called", "restored", "absent", "unreadable", "called"]),
        copies=pl.Series([1, 2, 0, None, None, 0], dtype=pl.Int64),
    )
    used, truncated = ae.likelihood_inputs(frame, "restore")
    assert used["pos"].to_list() == frame["pos"].to_list()[:3] + frame["pos"].to_list()[5:]
    assert not truncated.any()
    used, truncated = ae.likelihood_inputs(frame, "truncated")
    assert used["pos"].to_list() == frame["pos"].to_list()[:2]  # a called 0/0 carries no copy
    assert truncated.all()
    used, truncated = ae.likelihood_inputs(frame, "hom-ref")
    assert used["copies"].to_list() == [1, 2, 0, 0, 0]  # the unreadable marker is never guessed
    with pytest.raises(ValueError, match="unknown --absent"):
        ae.likelihood_inputs(frame, "guess")
    with pytest.raises(ValueError, match="nothing to estimate"):
        ae.estimate_from_frame(frame.head(2), GROUPS, "restore", bootstrap=0)


def test_fisher_errors_match_the_scatter_of_repeated_estimates(freqs: np.ndarray) -> None:
    truth = np.array([0.4, 0.3, 0.2, 0.1])
    rng = np.random.default_rng(17)
    fits, stated = [], []
    for _ in range(60):
        copies = ae.simulate_copies(freqs, truth, rng)
        fit = ae.fit_admixture(copies, freqs)
        fits.append(fit.q)
        stated.append(ae.fisher_standard_errors(fit.q, copies, freqs, none_truncated(len(copies))))
    scatter = np.vstack(fits).std(axis=0, ddof=1)
    ratio = np.vstack(stated).mean(axis=0) / scatter
    assert ((ratio > 0.75) & (ratio < 1.35)).all(), ratio


def test_fisher_errors_are_not_stated_on_the_boundary(freqs: np.ndarray) -> None:
    copies = ae.simulate_copies(freqs, np.array([0.5, 0.5, 0.0, 0.0]), np.random.default_rng(2))
    q = np.array([0.5, 0.5, 0.0, 0.0])
    errors = ae.fisher_standard_errors(q, copies, freqs, none_truncated(len(copies)))
    assert np.isnan(errors[2:]).all()
    assert (errors[:2] > 0).all()
    assert errors[0] == pytest.approx(errors[1])  # two groups: what one gains the other loses


def test_the_truncated_likelihood_states_wider_errors_than_the_full_one(freqs: np.ndarray) -> None:
    truth = np.array([0.4, 0.3, 0.2, 0.1])
    copies = ae.simulate_copies(freqs, truth, np.random.default_rng(9))
    full = ae.fisher_standard_errors(truth, copies, freqs, none_truncated(len(copies)))
    carriers = copies >= 1
    cut = ae.fisher_standard_errors(truth, copies[carriers], freqs[carriers], np.ones(int(carriers.sum()), dtype=bool))
    assert (cut > full).all()


def test_bootstrap_intervals_bracket_the_estimate_and_hold_the_truth(markers: pl.DataFrame, freqs: np.ndarray) -> None:
    truth = np.array([0.5, 0.0, 0.5, 0.0])
    frame = simulated_frames(markers, freqs, truth, missing=0.3, seed=31)["restore"]
    estimate = ae.estimate_from_frame(frame, GROUPS, "restore", bootstrap=60, block_bp=500_000, seed=1)
    again = ae.estimate_from_frame(frame, GROUPS, "restore", bootstrap=60, block_bp=500_000, seed=1)
    assert estimate.bootstrap_low == again.bootstrap_low  # the seed fixes it
    for i, share in enumerate(truth):
        assert estimate.bootstrap_low[i] <= estimate.proportions[i] + 1e-3
        assert estimate.bootstrap_high[i] >= estimate.proportions[i] - 1e-3
        assert estimate.bootstrap_low[i] - 0.02 <= share <= estimate.bootstrap_high[i] + 0.02
    assert ae.genome_blocks(frame, 500_000)[0] == "1:0"
    assert len(set(ae.genome_blocks(frame, 500_000))) == len(
        {(c, p // 500_000) for c, p in frame.select("chrom", "pos").iter_rows()}
    )


def test_frequencies_are_kept_off_zero_and_one() -> None:
    table = pl.DataFrame({"chrom": ["1"], "pos": [5], "ref": ["A"], "alt": ["G"],
                          "AF_north": [0.0], "AF_south": [1.0], "AF_east": [0.5], "AF_west": [1e-9]})
    matrix = ae.frequency_matrix(table, GROUPS)
    assert matrix.tolist() == [[ae.AF_FLOOR, 1 - ae.AF_FLOOR, 0.5, ae.AF_FLOOR]]
    # A carrier of an allele one group's sample never showed still has a finite likelihood there.
    assert np.isfinite(ae.log_likelihood(np.array([1.0, 0, 0, 0]), np.array([2.0]), matrix, np.array([False]), np.ones(1)))


# --------------------------------------------------------------------------- a sample's file


def write_sample(folder: Path, rows: list[tuple[str, int, str, str, list]], facet: dict | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    frame = pl.DataFrame(
        {"chrom": [r[0] for r in rows], "start": [r[1] for r in rows], "ref": [r[2] for r in rows],
         "alt": [r[3] for r in rows], "genotype": [r[4] for r in rows]},
        schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
                "genotype": pl.List(pl.String)},
    ).with_columns(filter=pl.lit("PASS"), GT=pl.lit("0/1"))
    path = folder / "user_vcf_normalized.parquet"
    frame.write_parquet(path)
    if facet is not None:
        (folder / ae.VCF_FACET_NAME).write_text(json.dumps(facet), encoding="utf-8")
    return path


def small_table() -> pl.DataFrame:
    positions = [100, 200, 300, 400, 500, 600, 700, 800]
    return pl.DataFrame({
        "chrom": ["chr1"] * 4 + ["2"] * 4, "pos": positions, "ref": ["A"] * 8, "alt": ["G"] * 8,
        **{f"AF_{g}": [0.1 * (i + 1)] * 8 for i, g in enumerate(GROUPS)},
    })


def test_a_call_is_read_only_when_it_is_the_marker_s_own_alleles(tmp_path: Path) -> None:
    table_path = tmp_path / "markers.parquet"
    small_table().write_parquet(table_path)
    table = ae.read_markers(table_path, GROUPS)
    assert table["chrom"].unique(maintain_order=True).to_list() == ["1", "2"]  # 'chr' is taken off
    normalized = write_sample(tmp_path / "sample", [
        ("1", 100, "A", "G", ["A", "G"]),      # one copy
        ("chr1", 200, "A", "G", ["G", "G"]),   # two copies, contig spelled with chr
        ("1", 300, "A", "T", ["A", "T"]),      # another allele: not this marker's call
        ("1", 400, "A", "G|T", ["G", "T"]),    # the marker's allele beside a third one
        ("2", 500, "A", "G", ["A", "G"]),      # two records at one position...
        ("2", 500, "AT", "A", ["AT", "A"]),    # ...one of them a deletion starting there
        ("2", 600, "A", "G", ["A", "A"]),      # a called reference genotype
        ("2", 700, "A", "G", [None, "G"]),     # half a call
        ("2", 999, "A", "G", ["A", "G"]),      # no marker here
    ])
    frame = ae.called_copies(table, normalized)
    got = {(c, p): (s, k) for c, p, s, k in frame.select("chrom", "pos", "status", "copies").iter_rows()}
    assert got == {
        ("1", 100): ("called", 1), ("1", 200): ("called", 2), ("1", 300): ("unreadable", None),
        ("1", 400): ("unreadable", None), ("2", 500): ("unreadable", None), ("2", 600): ("called", 0),
        ("2", 700): ("unreadable", None), ("2", 800): ("absent", None),
    }
    assert frame.height == table.height  # a marker is never doubled by the join


def test_a_callset_that_cannot_be_restored_leaves_absent_markers_unread(tmp_path: Path) -> None:
    """A handful of calls is no whole genome: restoration's own scope gate refuses, and says why."""
    table_path = tmp_path / "markers.parquet"
    small_table().write_parquet(table_path)
    table = ae.read_markers(table_path, GROUPS)
    normalized = write_sample(tmp_path / "sample", [("1", 100, "A", "G", ["A", "G"]), ("2", 600, "A", "G", ["G", "G"])],
                              facet={"absence_means": "weak_reference"})
    pl.DataFrame({"chrom": ["1"], "start": [150]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        normalized.with_name(ae.FILTERED_OUT_SITES_NAME))
    sample = ae.read_sample(table, normalized)
    assert not sample.restoration_enabled
    assert "whole-genome" in sample.restoration_reason
    assert sample.counts == {"called": 2, "absent": 6}
    assert "restored" not in sample.frame["status"].to_list()
    used, truncated = ae.likelihood_inputs(sample.frame, "truncated")
    assert used.height == 2 and truncated.all()


def test_a_file_that_says_absence_is_no_call_is_refused_with_its_reason(tmp_path: Path) -> None:
    table_path = tmp_path / "markers.parquet"
    small_table().write_parquet(table_path)
    normalized = write_sample(tmp_path / "sample", [("1", 100, "A", "G", ["A", "G"])],
                              facet={"absence_means": "blocks"})
    sample = ae.read_sample(ae.read_markers(table_path, GROUPS), normalized)
    assert not sample.restoration_enabled
    assert "blocks" in sample.restoration_reason


def test_on_a_whole_genome_file_absent_markers_are_restored_by_the_repository_s_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reference is read only where restoration reads it: near a passing call, and never where the quality
    filter dropped a record."""
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "no mask in this test"))
    spacing = 2_000
    n_calls = restoration.MIN_WGS_SITES + 1000
    schema = {"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
              "genotype": pl.List(pl.String), "filter": pl.String, "GT": pl.String}
    called_marker, near, dropped = 10 * spacing, 20 * spacing + 700, 30 * spacing + 900
    far = n_calls * spacing + 5_000_000
    starts = np.arange(1, n_calls + 1, dtype=np.uint32) * spacing
    calls = pl.DataFrame({
        "chrom": ["1"] * n_calls, "start": starts,
        "ref": pl.Series(np.where(starts == called_marker, "A", "C")),
        "alt": pl.Series(np.where(starts == called_marker, "G", "T")),
        "genotype": [["G", "G"] if s == called_marker else ["C", "T"] for s in starts.tolist()],
        "filter": ["PASS"] * n_calls, "GT": ["0/1"] * n_calls,
    }, schema=schema)
    folder = tmp_path / "genome"
    folder.mkdir()
    normalized = folder / "user_vcf_normalized.parquet"
    calls.write_parquet(normalized)
    (folder / ae.VCF_FACET_NAME).write_text(json.dumps({"absence_means": "weak_reference"}), encoding="utf-8")
    pl.DataFrame({"chrom": ["1"], "start": [dropped]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        folder / ae.FILTERED_OUT_SITES_NAME)
    table = pl.DataFrame({
        "chrom": ["1"] * 4, "pos": [called_marker, near, dropped, far], "ref": ["A"] * 4, "alt": ["G"] * 4,
        **{f"AF_{g}": [0.2] * 4 for g in GROUPS},
    }).with_columns(pl.col("pos").cast(pl.Int64))
    sample = ae.read_sample(table, normalized)
    assert sample.restoration_enabled, sample.restoration_reason
    got = {p: (s, k) for p, s, k in sample.frame.select("pos", "status", "copies").iter_rows()}
    assert got == {called_marker: ("called", 2), near: ("restored", 0), dropped: ("absent", None), far: ("absent", None)}
    used, _ = ae.likelihood_inputs(sample.frame, "restore")
    assert used["pos"].to_list() == [called_marker, near]
