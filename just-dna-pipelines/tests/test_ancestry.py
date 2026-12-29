"""The ancestry models (`just_dna_pipelines.ancestry`) on synthetic panels and frequency tables.

Every truth here is the simulation's own parameter or is worked out in the test; seeds are fixed. Nothing reads
the real panels or the gnomAD marker table.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
import pytest
from concurrent.futures import ThreadPoolExecutor
from pydantic import ValidationError
from just_vcf.ancestry._projection import DEFAULT_MISSING, build_reference_pca
from just_vcf.ancestry.pca import build_pca_panel

from just_dna_pipelines.ancestry import artefacts, compute, fine, mixture, models, results
from just_dna_pipelines.ancestry.compute import Outcome, run_models
from just_dna_pipelines.ancestry.models import Artefact, UnknownModel
from just_dna_pipelines.annotation import restoration
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

# population -> broad group. A1 and A2 stand for two labels of one population (merged in some tests). M1 is a
# population half-way between the two broad groups, so it lies at the panel's centre, as admixed groups do in a
# real panel: a genome wrongly pulled to the centre is called M1.
POPULATIONS = {"A1": "A", "A2": "A", "A3": "A", "B1": "B", "B2": "B", "B3": "B", "M1": "M"}
DIM = 6


def balding_nichols(rng: np.random.Generator, parent: np.ndarray, fst: float, columns: int) -> np.ndarray:
    return rng.beta(parent[:, None] * (1 - fst) / fst, (1 - parent[:, None]) * (1 - fst) / fst, size=(parent.shape[0], columns))


def population_frequencies(seed: int, n_sites: int) -> np.ndarray:
    """Sites by populations: broad groups scatter round a shared frequency, populations round their group."""
    rng = np.random.default_rng(seed)
    shared = rng.uniform(0.15, 0.85, n_sites)
    broad = np.clip(balding_nichols(rng, shared, 0.10, 2), 0.02, 0.98)
    parents = {"A": broad[:, 0], "B": broad[:, 1], "M": broad.mean(axis=1)}
    columns = [np.clip(balding_nichols(rng, parents[group], 0.03, 1)[:, 0], 0.01, 0.99)
               for group in POPULATIONS.values()]
    return np.stack(columns, axis=1)


def draw_people(rng: np.random.Generator, freqs: np.ndarray, per_population: int) -> tuple[np.ndarray, np.ndarray]:
    """Genotypes (sites by people) and each person's population name."""
    genotypes = np.concatenate(
        [rng.binomial(2, freqs[:, [k]], size=(freqs.shape[0], per_population)) for k in range(freqs.shape[1])], axis=1)
    return genotypes.astype(np.float64), np.repeat(list(POPULATIONS), per_population)


class Synthetic:
    """A small panel, its fitted model and people the panel never saw."""

    def __init__(self, seed: int = 7, n_sites: int = 3000) -> None:
        rng = np.random.default_rng(seed)
        self.freqs = population_frequencies(seed, n_sites)
        reference, self.reference_labels = draw_people(rng, self.freqs, 40)
        self.pca = build_reference_pca(reference, dim_ref=DIM)
        supers = np.array([POPULATIONS[p] for p in self.reference_labels])
        self.held_out, self.truth = draw_people(rng, self.freqs, 25)
        unfitted = fine.fit_fine_model(fine.panel_coordinates(self.pca, DIM), self.reference_labels, supers,
                                       panel="synthetic", n_sites=n_sites, temperature=1.0, distance_threshold=np.inf)
        # The threshold as the real one was measured: the 95th percentile of held-out people's distance.
        distances = [fine.classify(unfitted, fine.project_dosage(self.pca, self.held_out[:, i], DIM), merges={}).distance
                     for i in range(self.held_out.shape[1])]
        self.threshold = float(np.quantile(distances, 0.95))
        self.model = fine.fit_fine_model(fine.panel_coordinates(self.pca, DIM), self.reference_labels, supers,
                                         panel="synthetic", n_sites=n_sites, temperature=1.0,
                                         distance_threshold=self.threshold)

    def accuracy(self, dosages: np.ndarray, restricted: Optional[bool] = None) -> float:
        hits = 0
        for i in range(dosages.shape[1]):
            coords = (fine.project_dosage(self.pca, dosages[:, i], DIM) if restricted is None
                      else fine.project_dosage(self.pca, dosages[:, i], DIM, restricted=restricted))
            hits += fine.classify(self.model, coords, merges={}).ranked[0][0] == self.truth[i]
        return hits / dosages.shape[1]


@pytest.fixture(scope="module")
def synthetic() -> Synthetic:
    return Synthetic()


# --- the fine model ----------------------------------------------------------------------------


def test_people_the_panel_never_saw_are_placed_in_their_own_population(synthetic: Synthetic) -> None:
    assert synthetic.accuracy(synthetic.held_out) >= 0.95
    one = fine.classify(synthetic.model, fine.project_dosage(synthetic.pca, synthetic.held_out[:, 0], DIM), merges={})
    assert sum(one.probabilities.values()) == pytest.approx(1.0)
    assert set(one.probabilities) == set(POPULATIONS)
    assert one.broad == pytest.approx({
        group: sum(p for name, p in one.probabilities.items() if POPULATIONS[name] == group) for group in "ABM"})
    assert max(one.broad, key=one.broad.get) == POPULATIONS[synthetic.truth[0]]


def test_leaving_unknown_sites_out_keeps_the_placement_and_filling_them_with_the_mean_loses_it(synthetic: Synthetic) -> None:
    """80 % of each person's sites are made unknown. What a run does (the default) keeps nearly all of the
    accuracy; setting the unknown sites to the panel's mean pulls everyone to the panel's centre, where they
    are called the population that lives there."""
    rng = np.random.default_rng(11)
    gapped = np.where(rng.random(synthetic.held_out.shape) < 0.8, DEFAULT_MISSING, synthetic.held_out)
    complete = synthetic.accuracy(synthetic.held_out)
    as_run = synthetic.accuracy(gapped)
    mean_filled = synthetic.accuracy(gapped, restricted=False)
    assert as_run >= complete - 0.10
    assert as_run >= mean_filled + 0.5
    called = [fine.classify(synthetic.model, fine.project_dosage(synthetic.pca, gapped[:, i], DIM, restricted=False),
                            merges={}).ranked[0][0] for i in range(gapped.shape[1])]
    assert called.count("M1") >= 0.9 * len(called)
    # The reason: the mean-filled projection lies nearer the panel's centre than the same person's complete one.
    centre = fine.panel_coordinates(synthetic.pca, DIM).mean(axis=0)
    full = np.linalg.norm(fine.project_dosage(synthetic.pca, synthetic.held_out[:, 0], DIM) - centre)
    filled = np.linalg.norm(fine.project_dosage(synthetic.pca, gapped[:, 0], DIM, restricted=False) - centre)
    kept = np.linalg.norm(fine.project_dosage(synthetic.pca, gapped[:, 0], DIM) - centre)
    assert filled < 0.6 * full
    assert abs(kept - full) < abs(filled - full)


def test_with_every_site_known_both_projections_agree(synthetic: Synthetic) -> None:
    person = synthetic.held_out[:, 3]
    assert fine.project_dosage(synthetic.pca, person, DIM) == pytest.approx(
        fine.project_dosage(synthetic.pca, person, DIM, restricted=False), abs=1e-6)


def test_labels_that_are_one_population_are_reported_as_one(synthetic: Synthetic) -> None:
    coords = fine.project_dosage(synthetic.pca, synthetic.held_out[:, 0], DIM)  # a person of A1
    apart = fine.classify(synthetic.model, coords, merges={})
    merged = fine.classify(synthetic.model, coords, merges={"A2": "A1"})
    assert "A2" not in merged.probabilities
    assert merged.probabilities["A1"] == pytest.approx(apart.probabilities["A1"] + apart.probabilities["A2"])
    assert {k: v for k, v in merged.probabilities.items() if k != "A1"} == pytest.approx(
        {k: v for k, v in apart.probabilities.items() if k not in ("A1", "A2")})
    assert merged.distance == apart.distance  # the distance is to the panel's own populations


def test_the_registry_names_exactly_the_merged_labels() -> None:
    """A label a result can carry has a name, and no label that is merged away is offered."""
    labels = {group.id for group in models.FINE_POPULATION.groups}
    merged_away = set(models.LABEL_MERGES) - set(models.LABEL_MERGES.values())
    assert not labels & merged_away
    assert set(models.LABEL_MERGES.values()) <= labels
    assert len(labels) == len(models.FINE_POPULATION.groups)
    assert {models.broad_group_of(label) for label in labels} == {g.id for g in models.BROAD_GROUPS}
    # CEU and GBR are one label; each HGDP twin goes to its 1000 Genomes population.
    assert models.LABEL_MERGES["CEU"] == models.LABEL_MERGES["GBR"]
    assert {models.LABEL_MERGES[twin] for twin in ("Yoruba", "Japanese", "Tuscan", "Dai")} == {"YRI", "JPT", "TSI", "CDX"}


def test_each_group_names_the_region_the_ui_groups_it_under() -> None:
    """A fine population's region is its own broad group and a continental group is its own region. Of gnomAD's
    groups only the three European ones name a region, which is what a result's continental view adds up."""
    for group in models.FINE_POPULATION.groups:
        assert group.region == models.broad_group_of(group.id)
    assert {g.region for g in models.FINE_POPULATION.groups} == {g.id for g in models.BROAD_GROUPS}
    assert [(g.id, g.region) for g in models.SUPERPOPULATION.groups] == [(g.id, g.id) for g in models.SUPERPOPULATIONS]
    # gnomAD's three European groups share a region, so a result can add them; its other groups name none.
    assert {g.id: g.region for g in models.GNOMAD_MIXTURE.groups} == {
        "afr": None, "amr": None, "asj": "EUR", "eas": None, "fin": "EUR", "mid": None, "nfe": "EUR", "sas": None}


def test_the_continental_view_adds_the_groups_of_one_region_and_takes_its_interval_from_the_draws_summed() -> None:
    """gnomAD's three European groups become one entry, every other group stays its own. The draws here move a
    share between two European groups and leave their sum where it is, as a real bootstrap largely does: the
    sum's interval is narrow, where adding the groups' own interval ends would be 0.38 wide."""
    groups = [g.id for g in models.GNOMAD_MIXTURE.groups]
    rng = np.random.default_rng(3)
    swing = rng.uniform(-0.1, 0.1, 400)
    column = {"nfe": 0.60 + swing, "fin": 0.20 - swing, "asj": np.full(400, 0.10), "mid": 0.06 + rng.uniform(-0.01, 0.01, 400)}
    draws = np.stack([column.get(g, np.zeros(400)) for g in groups], axis=1)
    draws[:, groups.index("sas")] = 1.0 - draws.sum(axis=1)
    proportions = [0.60 if g == "nfe" else 0.20 if g == "fin" else 0.10 if g == "asj" else 0.06 if g == "mid"
                   else 0.04 if g == "sas" else 0.0 for g in groups]
    low, high = np.quantile(draws, 0.025, axis=0), np.quantile(draws, 0.975, axis=0)
    estimate = mixture.Estimate(
        groups=groups, proportions=proportions, bootstrap_low=low.tolist(), bootstrap_high=high.tolist(),
        fisher_se=[None] * len(groups), mode="restore", markers_used=1000, log_likelihood=0.0, iterations=1,
        converged=True, bootstrap_draws=draws)
    coarse = compute.coarse_shares(models.GNOMAD_MIXTURE, estimate)
    by_id = {row["id"]: row for row in coarse}
    assert set(by_id) == {"EUR", "afr", "amr", "eas", "mid", "sas"}
    europe = by_id["EUR"]
    assert sorted(europe["members"]) == ["asj", "fin", "nfe"] and europe["short_name"] == "European"
    assert europe["share"] == pytest.approx(sum(proportions[groups.index(g)] for g in europe["members"])) == pytest.approx(0.90)
    assert sum(row["share"] for row in coarse) == pytest.approx(1.0) and coarse[0]["id"] == "EUR"  # largest first
    summed = draws[:, [groups.index(g) for g in ("nfe", "fin", "asj")]].sum(axis=1)
    assert (europe["low"], europe["high"]) == (pytest.approx(np.quantile(summed, 0.025), abs=1e-4),
                                               pytest.approx(np.quantile(summed, 0.975), abs=1e-4))
    ends_added = sum(high[groups.index(g)] - low[groups.index(g)] for g in ("nfe", "fin", "asj"))
    assert europe["high"] - europe["low"] < 0.001 and ends_added > 0.35  # the two ways differ, and which was used
    # A group with no region is its own entry, with its own name and interval.
    middle = by_id["mid"]
    assert middle["members"] == ["mid"] and middle["name"] == models.group_name(models.GNOMAD_MIXTURE, "mid")
    assert (middle["low"], middle["high"]) == (pytest.approx(low[groups.index("mid")], abs=1e-4),
                                               pytest.approx(high[groups.index("mid")], abs=1e-4))
    # Without a bootstrap there are no intervals, and the sums are the same.
    plain = compute.coarse_shares(models.GNOMAD_MIXTURE, mixture.Estimate(
        groups=groups, proportions=proportions, bootstrap_low=[None] * 8, bootstrap_high=[None] * 8,
        fisher_se=[None] * 8, mode="restore", markers_used=1000, log_likelihood=0.0, iterations=1, converged=True))
    assert [(r["id"], r["share"], r["low"], r["high"]) for r in plain] == [(r["id"], r["share"], None, None) for r in coarse]


def test_every_group_has_a_short_name_and_a_place_or_none() -> None:
    """What a list row and a map marker are made of: a short name of a few words, and coordinates in range or
    none at all. Only the fine model's groups are places; of those, the samples collected in another country
    than their name describes have no place."""
    for model in models.MODELS.values():
        for group in model.groups:
            assert group.short_name.strip() == group.short_name != "", (model.id, group.id)
            assert len(group.short_name) <= models.MAX_SHORT_NAME_CHARS, (model.id, group.id, group.short_name)
            assert (group.lat is None) == (group.lon is None), (model.id, group.id)
            if group.lat is not None:
                assert -90 <= group.lat <= 90 and -180 <= group.lon <= 180, (model.id, group.id)
        assert len({g.short_name for g in model.groups}) == len(model.groups), model.id  # no two rows read alike
        assert models.group_short_name(model, model.groups[0].id) == model.groups[0].short_name
        assert models.group_short_name(model, "not-a-group") == "not-a-group"
    placed = {m.id: {g.id for g in m.groups if g.lat is not None} for m in models.MODELS.values()}
    assert placed["superpopulation"] == placed["gnomad_mixture"] == placed["ancient_mixture"] == set()
    fine_ids = {g.id for g in models.FINE_POPULATION.groups}
    assert set(models.FINE_SHORT_NAMES) == set(models.FINE_COORDINATES) == fine_ids
    # No marker where a collection place would read as an origin: samples collected in another country than
    # their name describes, and the two diaspora samples.
    assert fine_ids - placed["fine_population"] == {"GIH", "ITU", "STU", "MXL", "ACB", "ASW"}
    # A label that names its city is pinned in that city, within a degree (CLM once sat at Bogota, 200 km off).
    clm = next(g for g in models.FINE_POPULATION.groups if g.id == "CLM")
    assert "Medellin" in clm.name and "Medellin" in clm.short_name
    assert abs(clm.lat - 6.25) < 0.5 and abs(clm.lon + 75.56) < 0.5
    described = models.Group.model_json_schema()["properties"]
    assert "sampled" in described["lat"]["description"] and "sampling place" in described["lon"]["description"]
    assert models.Group(id="x", name="A name").short_name == "A name"  # left out, it is the name
    with pytest.raises(ValidationError):
        models.Group(id="x", name="x", lat=91.0, lon=0.0)


def test_every_model_has_a_short_headline_of_one_sentence() -> None:
    for model in models.MODELS.values():
        assert 0 < len(model.headline) <= models.MAX_HEADLINE_CHARS, model.id
        assert model.headline.endswith(".") and ". " not in model.headline, model.id  # one sentence
    described = models.SUPERPOPULATION.model_dump()
    for headline in ("", "x" * (models.MAX_HEADLINE_CHARS + 1)):
        with pytest.raises(ValidationError):
            models.AncestryModel.model_validate({**described, "headline": headline})


def test_a_mixture_s_reading_says_what_must_stay_in_sight() -> None:
    """The gnomAD reading keeps its reason (a reader from a population gnomAD lacks sees a share of another
    group and needs to know why); the ancient reading says how rough the shares are, since the interval beside
    a share is only the method's own error. Both are the model's first caveat, and each headline says the same
    in fewer words."""
    gnomad, ancient_text = models.MIXTURE_READING, models.ANCIENT_READING
    for needed in ("like gnomAD's group", "never evidence of that ancestry", "eight coarse groups",
                   "a person from a population it lacks is fitted as a mixture of the nearest ones"):
        assert needed in gnomad, needed
    for needed in ("5,000 to 9,000 years ago", "not recent family", "5 to 10 points", "only this method's own error"):
        assert needed in ancient_text, needed
    assert models.GNOMAD_MIXTURE.caveats[0] == gnomad and models.ANCIENT_MIXTURE.caveats[0] == ancient_text
    assert "never evidence" in models.GNOMAD_MIXTURE.headline and "like gnomAD's group" in models.GNOMAD_MIXTURE.headline
    assert "5 to 10 points" in models.ANCIENT_MIXTURE.headline and "not recent family" in models.ANCIENT_MIXTURE.headline
    # A refusal says what is known, the misfit, and names every cause that was measured to produce it.
    refusal = models.ANCIENT_OUTSIDE_REASON
    assert "does not fit the model" in refusal and "too different" not in refusal
    for cause in ("outside Europe", "parents who are related", "missed positions"):
        assert cause in refusal, cause


def test_a_genome_far_from_every_population_is_said_to_be_so(synthetic: Synthetic) -> None:
    coordinates = fine.panel_coordinates(synthetic.pca, DIM)
    inside = fine.classify(synthetic.model, coordinates[0], merges={})
    assert inside.close_to_panel and inside.distance <= synthetic.threshold
    centre, spread = coordinates.mean(axis=0), coordinates.std(axis=0)
    direction = np.ones(DIM) / np.sqrt(DIM)
    far = fine.classify(synthetic.model, centre + 30 * spread * direction, merges={})
    assert not far.close_to_panel and far.distance > synthetic.threshold
    assert sum(far.probabilities.values()) == pytest.approx(1.0)  # it still names its nearest populations
    # By construction of the threshold about 5 % of people whose population is in the panel are flagged.
    flagged = np.mean([
        not fine.classify(synthetic.model, fine.project_dosage(synthetic.pca, synthetic.held_out[:, i], DIM), merges={}).close_to_panel
        for i in range(synthetic.held_out.shape[1])])
    assert 0.02 <= flagged <= 0.08


def test_a_person_of_a_population_the_panel_lacks_lies_further_than_its_own_people(synthetic: Synthetic) -> None:
    """A population drawn apart from both broad groups: its people are spread over the panel's labels and
    lie beyond the threshold far more often than the panel's own."""
    rng = np.random.default_rng(23)
    shared = rng.uniform(0.15, 0.85, synthetic.freqs.shape[0])
    outside = np.clip(balding_nichols(rng, shared, 0.10, 1), 0.02, 0.98)
    people = rng.binomial(2, outside, size=(outside.shape[0], 40)).astype(np.float64)
    far = np.mean([
        not fine.classify(synthetic.model, fine.project_dosage(synthetic.pca, people[:, i], DIM), merges={}).close_to_panel
        for i in range(people.shape[1])])
    assert far >= 0.9


def test_the_model_file_round_trips_and_its_bytes_depend_on_its_content_alone(synthetic: Synthetic, tmp_path: Path) -> None:
    first, second = tmp_path / "a.npz", tmp_path / "later" / "b.npz"
    fine.save_fine_model(synthetic.model, first)
    fine.save_fine_model(synthetic.model, second)
    assert artefacts.sha256_of(first) == artefacts.sha256_of(second)
    loaded = fine.load_fine_model(first)
    assert (loaded.panel, loaded.dim, loaded.knn_k, loaded.n_sites) == ("synthetic", DIM, fine.KNN_K, 3000)
    assert loaded.temperature == 1.0 and loaded.distance_threshold == synthetic.threshold
    assert loaded.populations == synthetic.model.populations and loaded.superpops == synthetic.model.superpops
    coords = fine.project_dosage(synthetic.pca, synthetic.held_out[:, 5], DIM)
    assert fine.classify(loaded, coords, merges={}).probabilities == fine.classify(synthetic.model, coords, merges={}).probabilities


def test_a_model_built_from_another_panel_is_refused(synthetic: Synthetic) -> None:
    class Panel:
        name = "synthetic"
        populations = synthetic.reference_labels[:-1]
        sites = pl.DataFrame({"chrom": ["1"] * 3000})

    with pytest.raises(fine.ModelMismatch, match="Rebuild"):
        fine.check_model_fits_panel(synthetic.model, Panel())
    Panel.populations = synthetic.reference_labels
    fine.check_model_fits_panel(synthetic.model, Panel())


# --- artefacts ---------------------------------------------------------------------------------


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "cache"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(directory))
    monkeypatch.setenv("PRS_CACHE_DIR", str(tmp_path / "prs-cache"))
    return directory


def registered(monkeypatch: pytest.MonkeyPatch, model: models.AncestryModel, path: Path, **changes: object) -> models.AncestryModel:
    """Register a copy of `model` whose one artefact is the file at `path` (its real size and hash)."""
    artefact = Artefact(filename=path.name, size_bytes=path.stat().st_size, sha256=artefacts.sha256_of(path), description="test")
    patched = model.model_copy(update={"artefacts": (artefact,), **changes})
    monkeypatch.setitem(models.MODELS, model.id, patched)
    return patched


def test_an_artefact_is_installed_only_when_it_is_the_registered_file(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = tmp_path / "anything.bin"
    real.write_bytes(b"the registered bytes")
    model = registered(monkeypatch, models.GNOMAD_MIXTURE, real).model_copy()
    model = model.model_copy(update={"artefacts": (model.artefacts[0].model_copy(update={"filename": "markers.parquet"}),)})
    assert not artefacts.is_installed(model)
    assert "not installed on this machine" in artefacts.not_installed_reason(model)
    with pytest.raises(artefacts.NotInstalled):
        artefacts.verified_path(model, model.artefacts[0])

    other = tmp_path / "markers.parquet"  # the right name and size, other bytes
    other.write_bytes(b"THE registered bytes")
    with pytest.raises(artefacts.ArtefactMismatch, match="is not an artefact of gnomad_mixture"):
        artefacts.install_artefact(model, other)
    assert not artefacts.is_installed(model)

    target = artefacts.install_artefact(model, real)  # installed under the registry's name, whatever the copy was called
    assert target == cache / "ancestry" / "gnomad_mixture" / "markers.parquet"
    assert artefacts.is_installed(model) and artefacts.verified_path(model, model.artefacts[0]) == target

    target.write_bytes(b"THE registered bytes")  # same size, tampered
    assert artefacts.is_installed(model)  # the listing checks the size only
    with pytest.raises(artefacts.ArtefactMismatch, match="install it again"):
        artefacts.verified_path(model, model.artefacts[0])


def test_a_model_without_artefacts_is_always_installed(cache: Path) -> None:
    assert artefacts.is_installed(models.SUPERPOPULATION)
    assert not artefacts.is_installed(models.FINE_POPULATION)
    assert not artefacts.is_installed(models.GNOMAD_MIXTURE)


# --- run_models: caching, staleness, refusals --------------------------------------------------


def sample_folder(tmp_path: Path, name: str = "person") -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"chrom": ["1"], "start": [100]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        folder / NORMALIZED_PARQUET_NAME)
    (folder / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38"}), encoding="utf-8")
    return folder


class Counting:
    """Runners that count their calls and answer what they are told to."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []
        self.answers: dict[str, Outcome] = {
            "superpopulation": Outcome("computed", result={"ranked": [], "broad_group": "EUR"}),
            "gnomad_mixture": Outcome("computed", result={"shares": [], "intervals": False}),
        }

    def runners(self) -> dict[str, compute.Runner]:
        def runner(model_id: str) -> compute.Runner:
            def run(sample_dir: Path, intervals: bool) -> Outcome:
                self.calls.append((model_id, intervals))
                answer = self.answers[model_id]
                if model_id == "gnomad_mixture" and answer.result is not None:
                    return Outcome(answer.status, answer.reason, {**answer.result, "intervals": intervals})
                return answer
            return run
        return {model_id: runner(model_id) for model_id in self.answers}


@pytest.fixture
def installed_mixture(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> models.AncestryModel:
    table = tmp_path / "table.parquet"
    table.write_bytes(b"stand-in")
    model = registered(monkeypatch, models.GNOMAD_MIXTURE, table)
    artefacts.install_artefact(model, table)
    return model


def test_a_computed_result_is_reused_until_the_file_or_the_model_changes(
    tmp_path: Path, installed_mixture: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = sample_folder(tmp_path)
    counting = Counting()
    ids = ["superpopulation", "gnomad_mixture"]
    first = run_models(folder, ids, runners=counting.runners())
    assert [r.status for r in first] == ["computed", "computed"]
    assert counting.calls == [("superpopulation", False), ("gnomad_mixture", False)]
    stored = json.loads((folder / results.ANCESTRY_FILENAME).read_text())
    assert set(stored["models"]) == set(ids)
    key = results.normalized_key(folder)
    assert stored["models"]["gnomad_mixture"]["normalized_file"] == {"size": key.size, "mtime": key.mtime}

    again = run_models(folder, ids, runners=counting.runners())
    assert again == first and len(counting.calls) == 2  # nothing ran

    state = results.sample_state(folder, None)
    assert {m.id: (m.status, m.stale) for m in state.models} == {
        "superpopulation": ("computed", False), "european_population": ("not_installed", False),
        "fine_population": ("not_installed", False), "gnomad_mixture": ("computed", False),
        "ancient_mixture": ("not_installed", False), "neanderthal_share": ("not_installed", False)}

    # The normalized file changes: what is stored is stale, and the next run computes again.
    pl.DataFrame({"chrom": ["1", "2"], "start": [100, 200]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        folder / NORMALIZED_PARQUET_NAME)
    assert {m.id: m.stale for m in results.sample_state(folder, None).models if m.status == "computed"} == {
        "superpopulation": True, "gnomad_mixture": True}
    run_models(folder, ids, runners=counting.runners())
    assert len(counting.calls) == 4
    assert not any(m.stale for m in results.sample_state(folder, None).models)

    # The model's version rises: its stored result is stale, the other model's is not.
    monkeypatch.setitem(models.MODELS, "gnomad_mixture", installed_mixture.model_copy(update={"version": installed_mixture.version + 1}))
    assert {m.id: m.stale for m in results.sample_state(folder, None).models if m.status == "computed"} == {
        "superpopulation": False, "gnomad_mixture": True}
    run_models(folder, ids, runners=counting.runners())
    assert counting.calls[4:] == [("gnomad_mixture", False)]

    # Intervals are asked for: the mixture without them is computed again, the population model is not.
    run_models(folder, ids, intervals=True, runners=counting.runners())
    assert counting.calls[5:] == [("gnomad_mixture", True)]
    run_models(folder, ids, intervals=True, runners=counting.runners())
    run_models(folder, ids, runners=counting.runners())  # a result with intervals answers a run without them
    assert len(counting.calls) == 6
    run_models(folder, ids, force=True, runners=counting.runners())
    assert len(counting.calls) == 8


def test_a_reason_is_stored_and_shown_and_the_model_is_tried_again(tmp_path: Path, installed_mixture: models.AncestryModel) -> None:
    folder = sample_folder(tmp_path)
    counting = Counting()
    counting.answers["gnomad_mixture"] = Outcome("not_assessed", "too few markers")
    record = run_models(folder, ["gnomad_mixture"], runners=counting.runners())[0]
    assert (record.status, record.reason, record.result) == ("not_assessed", "too few markers", None)
    shown = {m.id: m for m in results.sample_state(folder, None).models}["gnomad_mixture"]
    assert (shown.status, shown.reason, shown.stale, shown.result) == ("not_assessed", "too few markers", False, None)
    run_models(folder, ["gnomad_mixture"], runners=counting.runners())
    assert len(counting.calls) == 2


def test_a_sample_of_another_species_is_refused_and_nothing_is_stored(tmp_path: Path, installed_mixture: models.AncestryModel) -> None:
    folder = sample_folder(tmp_path)
    counting = Counting()
    records = run_models(folder, None, species="Canis lupus familiaris", runners=counting.runners())
    # Every registered model once, each after the models whose answer it reads (the order of a run).
    order = [r.model for r in records]
    assert sorted(order) == sorted(models.MODELS)
    assert all(order.index(needed) < order.index(m.id) for m in models.MODELS.values() for needed in m.requires)
    assert {r.status for r in records} == {"not_assessed"} and len({r.reason for r in records}) == 1
    assert "dog" in records[0].reason.lower() or "canis" in records[0].reason.lower()
    assert counting.calls == [] and not (folder / results.ANCESTRY_FILENAME).exists()
    state = results.sample_state(folder, "Canis lupus familiaris")
    assert state.species_refusal == records[0].reason
    assert [(m.status, m.reason, m.result) for m in state.models] == [("not_assessed", state.species_refusal, None)] * len(models.MODELS)
    # The same folder read as human: nothing refused.
    assert results.sample_state(folder, None).species_refusal == "" == results.sample_state(folder, "Homo sapiens").species_refusal


def test_a_stored_result_is_not_shown_for_a_sample_now_said_to_be_another_species(tmp_path: Path, installed_mixture: models.AncestryModel) -> None:
    folder = sample_folder(tmp_path)
    run_models(folder, ["superpopulation"], runners=Counting().runners())
    state = results.sample_state(folder, "Danio rerio")
    assert state.species_refusal and all(m.result is None and m.status == "not_assessed" for m in state.models)


def test_a_sample_on_another_build_is_refused(tmp_path: Path, installed_mixture: models.AncestryModel) -> None:
    folder = sample_folder(tmp_path)
    (folder / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "T2T-CHM13"}), encoding="utf-8")
    counting = Counting()
    records = run_models(folder, ["superpopulation"], runners=counting.runners())
    assert records[0].status == "not_assessed" and "T2T-CHM13" in records[0].reason and counting.calls == []


def test_a_model_that_is_not_installed_says_what_to_install_and_stores_nothing(tmp_path: Path, cache: Path) -> None:
    folder = sample_folder(tmp_path)
    counting = Counting()
    records = run_models(folder, ["ancient_mixture", "fine_population", "superpopulation"], runners=counting.runners())
    assert [(r.model, r.status) for r in records] == [
        ("ancient_mixture", "not_assessed"), ("fine_population", "not_assessed"), ("superpopulation", "computed")]
    # A file published nowhere is installed from a copy; a published one is downloaded by a run that is asked
    # to (`fetch_missing`, tests in test_ancestry_fetch.py), which this call is not.
    assert "pipelines ancestry install-artefact ancient_mixture" in records[0].reason
    assert "is downloaded on its first run" in records[1].reason
    assert set(results.read_records(folder)) == {"superpopulation"}
    shown = {m.id: m for m in results.sample_state(folder, None).models}
    for record in records[:2]:
        assert shown[record.model].status == "not_installed" and shown[record.model].reason == record.reason
    assert (shown["ancient_mixture"].downloadable, shown["fine_population"].downloadable) == (False, True)
    assert shown["gnomad_mixture"].status == "not_installed"


def test_an_unknown_model_and_a_sample_without_its_normalized_file_are_errors(tmp_path: Path, cache: Path) -> None:
    folder = sample_folder(tmp_path)
    with pytest.raises(UnknownModel, match="Known: superpopulation, european_population, fine_population, gnomad_mixture"):
        run_models(folder, ["superpopulation", "nonsense"], runners=Counting().runners())
    assert not (folder / results.ANCESTRY_FILENAME).exists()  # nothing ran before the bad id was seen
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError, match="normalize the sample first"):
        run_models(empty, ["superpopulation"], runners=Counting().runners())
    state = results.sample_state(empty, None)
    assert {m.id: (m.status, m.reason) for m in state.models}["superpopulation"] == ("not_computed", results.NOT_PREPARED)


def test_two_writers_of_one_sample_s_results_lose_nothing(tmp_path: Path) -> None:
    def record(model: str) -> results.ModelRecord:
        return results.ModelRecord(model=model, model_version=1, status="computed", reason="",
                                   computed_at="2026-01-01T00:00:00+00:00",
                                   normalized_file=results.NormalizedFile(size=1, mtime=1), result={})

    for _ in range(40):
        (tmp_path / results.ANCESTRY_FILENAME).unlink(missing_ok=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            for done in [pool.submit(results.write_record, tmp_path, record(m)) for m in ("a", "b")]:
                done.result()                                   # neither writer fails
        assert set(results.read_records(tmp_path)) == {"a", "b"}


@pytest.mark.parametrize("text", ["{ not json", "[1]", '{"models": {"a": {"model": "a"}}}', '{"version": 1}'])
def test_a_results_file_that_cannot_be_read_is_nothing_computed(tmp_path: Path, text: str) -> None:
    (tmp_path / results.ANCESTRY_FILENAME).write_text(text)
    assert results.read_records(tmp_path) == {}


# --- the superpopulation wrapper ---------------------------------------------------------------


def test_the_superpopulation_model_is_the_existing_call_reshaped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[Path] = []

    def answer(record: Optional[dict]):
        def fake(sample_dir: Path) -> Optional[dict]:
            asked.append(sample_dir)
            return record
        return fake

    monkeypatch.setattr(compute, "sample_ancestry", answer({"superpopulation": "EUR", "confidence": 0.979}))
    sure = compute.run_superpopulation(tmp_path, False)
    assert sure.status == "computed" and asked == [tmp_path]
    assert sure.result["ranked"] == [{"label": "EUR", "name": "European", "short_name": "European", "probability": 0.979}]
    assert (sure.result["broad_group"], sure.result["confident"], sure.result["note"]) == ("EUR", True, "")
    assert sure.result["distance"] is None and sure.result["close_to_panel"] is None

    monkeypatch.setattr(compute, "sample_ancestry", answer({"superpopulation": "SAS", "confidence": 0.55}))
    unsure = compute.run_superpopulation(tmp_path, False)
    assert unsure.result["confident"] is False and "0.55" in unsure.result["note"]

    for nothing in ({"superpopulation": None, "confidence": None}, {"superpopulation": "UNKNOWN"}, None):
        monkeypatch.setattr(compute, "sample_ancestry", answer(nothing))
        none = compute.run_superpopulation(tmp_path, False)
        assert none.status == "not_assessed" and none.result is None and none.reason


# --- end to end on files: a synthetic panel on disk, a synthetic marker table ------------------


def write_variant_only(folder: Path, chrom: np.ndarray, pos: np.ndarray, copies: np.ndarray) -> Path:
    """A person as a variant-only normalized parquet: a record only where they carry the alternate allele."""
    carried = copies >= 1
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "chrom": chrom[carried], "start": pos[carried].astype(np.uint32),
        "ref": ["A"] * int(carried.sum()), "alt": ["G"] * int(carried.sum()),
        "genotype": [["A", "G"] if c == 1 else ["G", "G"] for c in copies[carried].tolist()],
        "filter": ["PASS"] * int(carried.sum()),
        "GT": ["0/1" if c == 1 else "1/1" for c in copies[carried].tolist()],
    }, schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
               "genotype": pl.List(pl.String), "filter": pl.String, "GT": pl.String}).write_parquet(
        folder / NORMALIZED_PARQUET_NAME)
    return folder


def test_the_fine_model_reads_a_file_end_to_end_on_a_panel_on_disk(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A panel written by just-vcf's builder, the model fitted on it and installed, a person as a variant-only
    file: `run_models` names their population, counts the sites it read and says they are close to the panel.
    A person of a population the panel lacks is computed too, and marked as not close."""
    seed, n_sites = 5, 4000
    rng = np.random.default_rng(seed)
    freqs = population_frequencies(seed, n_sites)
    reference, labels = draw_people(rng, freqs, 30)
    chrom = np.repeat([str(c) for c in range(1, 21)], n_sites // 20)
    pos = np.tile(np.arange(1, n_sites // 20 + 1) * 5000, 20)
    panel_dir = fine.panel_dir()
    build_pca_panel(
        reference, pl.DataFrame({"chrom": chrom, "pos": pos, "ref": ["A"] * n_sites, "alt": ["G"] * n_sites}),
        pl.DataFrame({"iid": [f"p{i}" for i in range(labels.shape[0])], "superpop": [POPULATIONS[p] for p in labels],
                      "population": labels}),
        panel=fine.PANEL, assembly=fine.ASSEMBLY, panel_dir=panel_dir, dim_ref=15,
    )
    panel = fine.load_panel()
    held_out, truth = draw_people(rng, freqs, 20)
    unfitted = fine.fit_fine_model(fine.panel_coordinates(panel.pca, fine.DIM), panel.populations, panel.superpops,
                                   panel=panel.name, n_sites=n_sites, temperature=1.0, distance_threshold=np.inf)
    threshold = float(np.quantile(
        [fine.classify(unfitted, fine.project_dosage(panel.pca, held_out[:, i], fine.DIM), merges={}).distance
         for i in range(held_out.shape[1])], 0.95))
    file = tmp_path / "model.npz"
    fine.save_fine_model(fine.fit_fine_model(
        fine.panel_coordinates(panel.pca, fine.DIM), panel.populations, panel.superpops, panel=panel.name,
        n_sites=n_sites, temperature=1.0, distance_threshold=threshold), file)
    model = registered(monkeypatch, models.FINE_POPULATION, file)
    monkeypatch.setattr(compute, "FINE_POPULATION", model)
    artefacts.install_artefact(model, file)

    person = rng.binomial(2, freqs[:, 4])  # of B2
    folder = write_variant_only(tmp_path / "b2", chrom, pos, person)
    record = run_models(folder, ["fine_population"])[0]
    assert record.status == "computed", record.reason
    result = record.result
    assert result["ranked"][0]["label"] == "B2" and result["broad_group"] == "B"
    assert result["ranked"] == sorted(result["ranked"], key=lambda row: -row["probability"])
    # The synthetic populations are not in the registry, so each is named by its id, as a list shows it.
    assert all(row["short_name"] == row["label"] == row["name"] for row in result["ranked"])
    assert all(row["probability"] >= fine.MIN_REPORTED_PROBABILITY for row in result["ranked"])
    assert sum(row["probability"] for row in result["broad_groups"]) == pytest.approx(1.0, abs=0.01)
    # Every site is read: the ones the file lists, and the others as matching the reference.
    assert result["sites"] == {"panel": n_sites, "used": n_sites, "observed": int((person >= 1).sum()),
                               "absent_read_as_reference": int((person == 0).sum()), "unusable": 0}
    assert result["distance_threshold"] == threshold and result["distance"] == pytest.approx(
        fine.classify(fine.load_fine_model(file), fine.project_dosage(panel.pca, person.astype(np.float64), fine.DIM), merges={}).distance, abs=0.01)
    assert result["close_to_panel"] == (result["distance"] <= threshold)
    assert (result["note"] == "") == result["close_to_panel"]

    shared = rng.uniform(0.15, 0.85, n_sites)
    stranger = rng.binomial(2, np.clip(balding_nichols(rng, shared, 0.10, 1)[:, 0], 0.02, 0.98))
    far = run_models(write_variant_only(tmp_path / "stranger", chrom, pos, stranger), ["fine_population"])[0].result
    assert far["close_to_panel"] is False and far["distance"] > threshold
    assert far["note"] == models.NOT_CLOSE_READING and far["ranked"]

    # The same person in a file where one record carries the "any other allele" sign: it reads as listing every
    # site, so an absent one is unknown, and the sites they carry alone pass the coverage floor (issue 72).
    marked = write_variant_only(tmp_path / "marked", chrom, pos, person) / NORMALIZED_PARQUET_NAME
    pl.read_parquet(marked).with_row_index("row").with_columns(
        pl.when(pl.col("row") == 0).then(pl.lit("G|<*>")).otherwise(pl.col("alt")).alias("alt")).drop("row").write_parquet(marked)
    dosage = fine.read_panel_dosage(marked, panel)
    assert dosage.n_absent_as_reference == 0 and dosage.n_used / n_sites >= fine.MIN_SITE_COVERAGE
    carried = run_models(marked.parent, ["fine_population"])[0]
    assert carried.status == "not_assessed" and carried.result is None and "differs from the reference" in carried.reason
    # A file that lists every site with its genotype, reference ones too (a genotyping chip, an all-sites file), keeps its reading.
    listed = tmp_path / "listed" / NORMALIZED_PARQUET_NAME
    listed.parent.mkdir()
    pl.DataFrame({
        "chrom": chrom, "start": pos.astype(np.uint32), "ref": ["A"] * n_sites, "alt": ["G|<*>"] + ["G"] * (n_sites - 1),
        "genotype": [[["A", "A"], ["A", "G"], ["G", "G"]][c] for c in person.tolist()], "filter": ["PASS"] * n_sites,
        "GT": [["0/0", "0/1", "1/1"][c] for c in person.tolist()],
    }).write_parquet(listed)
    whole = run_models(listed.parent, ["fine_population"])[0]
    assert whole.status == "computed" and whole.result["ranked"][0]["label"] == "B2", whole.reason
    assert whole.result["sites"]["absent_read_as_reference"] == 0

    # A file that lists a tenth of the sites is no whole genome: its gaps are not read as reference, and
    # with so few sites no placement is made.
    sparse = np.where(rng.random(n_sites) < 0.1, person, 0)
    thin = run_models(write_variant_only(tmp_path / "thin", chrom, pos, sparse), ["fine_population"])[0]
    assert thin.status == "not_assessed" and thin.result is None
    assert "too few of them to be a whole genome" in thin.reason


def test_the_mixture_reads_a_file_end_to_end_and_recovers_a_two_way_mixture(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A person drawn half from one group and half from another, as a variant-only file with no facet record:
    restoration refuses, the listed markers are read through the truncated likelihood, and the two shares
    come back within 0.08 with the other groups near zero."""
    groups = ("north", "south", "east", "west")
    rng = np.random.default_rng(31)
    n = 40_000
    ancestral = rng.uniform(0.05, 0.95, n)
    freqs = balding_nichols(rng, ancestral, 0.15, len(groups))
    chrom = np.repeat(["1", "2", "3", "4"], n // 4)
    pos = np.tile(np.arange(1, n // 4 + 1) * 10_000, 4)
    table = tmp_path / "markers.parquet"
    pl.DataFrame({"chrom": chrom, "pos": pos.astype(np.int64), "ref": ["A"] * n, "alt": ["G"] * n,
                  **{f"AF_{g}": freqs[:, i].astype(np.float32) for i, g in enumerate(groups)}}).write_parquet(table)
    model = registered(monkeypatch, models.GNOMAD_MIXTURE, table,
                       groups=tuple(models.Group(id=g, name=f"like the {g} group", short_name=f"the {g}") for g in groups))
    monkeypatch.setattr(compute, "GNOMAD_MIXTURE", model)
    artefacts.install_artefact(model, table)

    truth = np.array([0.5, 0.0, 0.5, 0.0])
    copies = mixture.simulate_copies(mixture.frequency_matrix(mixture.read_markers(table, groups), groups), truth, rng)
    folder = write_variant_only(tmp_path / "mixed", chrom, pos, copies)
    record = run_models(folder, ["gnomad_mixture"])[0]
    assert record.status == "computed", record.reason
    result = record.result
    shares = {row["group"]: row["share"] for row in result["shares"]}
    assert set(shares) == set(groups) and sum(shares.values()) == pytest.approx(1.0, abs=0.001)
    for group, expected in zip(groups, truth.tolist()):
        assert shares[group] == pytest.approx(expected, abs=0.08), shares
    assert [row["share"] for row in result["shares"]] == sorted(shares.values(), reverse=True)
    assert all(row["low"] is None and row["high"] is None for row in result["shares"]) and result["intervals"] is False
    assert {row["name"] for row in result["shares"]} == {f"like the {g} group" for g in groups}
    assert {row["group"]: row["short_name"] for row in result["shares"]} == {g: f"the {g}" for g in groups}
    carried = int((copies >= 1).sum())
    assert result["markers"] == {"in_table": n, "used": carried, "called": carried, "restored": 0,
                                 "absent": n - carried, "unreadable": 0,
                                 "hard_region_mask": None, "left_out_in_hard_regions": 0}
    assert result["absent_read_as"] == "truncated" and "only the markers the file lists were read" in result["note"]
    assert result["reading"] == models.MIXTURE_READING  # the sentence that must travel with every mixture

    # Too few markers for a mixture: said, with the count, and no shares.
    few = np.where(np.arange(n) < 3000, copies, 0)
    thin = run_models(write_variant_only(tmp_path / "thin", chrom, pos, few), ["gnomad_mixture"])[0]
    assert thin.status == "not_assessed" and thin.result is None and f"{compute.MIN_MIXTURE_MARKERS:,}" in thin.reason


def test_intervals_bracket_each_share(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    groups = ("north", "south")
    rng = np.random.default_rng(3)
    n = 12_000
    freqs = balding_nichols(rng, rng.uniform(0.05, 0.95, n), 0.15, 2)
    chrom = np.repeat(["1", "2", "3"], n // 3)
    pos = np.tile(np.arange(1, n // 3 + 1) * 20_000, 3)
    table = tmp_path / "markers.parquet"
    pl.DataFrame({"chrom": chrom, "pos": pos.astype(np.int64), "ref": ["A"] * n, "alt": ["G"] * n,
                  "AF_north": freqs[:, 0].astype(np.float32), "AF_south": freqs[:, 1].astype(np.float32)}).write_parquet(table)
    model = registered(monkeypatch, models.GNOMAD_MIXTURE, table, groups=tuple(models.Group(id=g, name=g) for g in groups))
    monkeypatch.setattr(compute, "GNOMAD_MIXTURE", model)
    monkeypatch.setattr(compute, "BOOTSTRAP_REPLICATES", 20)
    artefacts.install_artefact(model, table)
    copies = mixture.simulate_copies(mixture.frequency_matrix(mixture.read_markers(table, groups), groups), np.array([0.3, 0.7]), rng)
    result = run_models(write_variant_only(tmp_path / "p", chrom, pos, copies), ["gnomad_mixture"], intervals=True)[0].result
    assert result["intervals"] is True
    for row in result["shares"]:
        assert 0.0 <= row["low"] <= row["share"] <= row["high"] <= 1.0 and row["high"] - row["low"] < 0.3
    # Groups that name no region are each their own continental entry, with the group's own numbers.
    assert [(r["id"], r["members"], r["share"], r["low"], r["high"]) for r in result["coarse_shares"]] == [
        (r["group"], [r["group"]], r["share"], r["low"], r["high"]) for r in result["shares"]]
