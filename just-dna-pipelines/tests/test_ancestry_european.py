"""The European population model (`ancestry/european.py`, `compute.run_european_population`; D14): its gates, its
Eastern European label and the sentence beside it, that a file is read with restoration, the details every
registered model carries, the sample's default population model and the report's order.

The synthetic world is a few populations drifted apart from one ancestor on a small genome; ground truth is
drawn at test time with fixed seeds. The real model is read only by the `slow` test at the end, which skips
without the two public genomes.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
import pytest
from markupsafe import escape

from just_dna_pipelines.ancestry import artefacts, compute, european, european_build, models, results
from just_dna_pipelines.ancestry.compute import run_models
from just_dna_pipelines.ancestry.models import Artefact
from just_dna_pipelines.annotation import ancestry_report, restoration
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.lite_mcp import ancestry_ops
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.sample_ancestry import MIN_ANCESTRY_CONFIDENCE, NORMALIZED_PARQUET_NAME

N_SITES = 24_000
CHROMS = [str(c) for c in range(1, 9)]
PER_CHROM = N_SITES // len(CHROMS)
SPACING = 3_000
#: The model file's own class names: three the registry serves under the same id, and the cohort's.
CLASSES = ("CEU_GBR", "TSI", "FIN", "Ukrainian")
PEOPLE_PER_CLASS = 40
#: A mask over the first twentieth of every chromosome of the synthetic genome.
MASK = pl.DataFrame({
    "chrom": CHROMS, "region_start": [0] * len(CHROMS), "region_end": [SPACING * PER_CHROM // 20] * len(CHROMS),
}, schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
WHOLE_GENOME = {"assembly_label": "GRCh38", "absence_means": "weak_reference"}
SCHEMA = {"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
          "genotype": pl.List(pl.String), "filter": pl.String, "GT": pl.String}


def drifted(rng: np.random.Generator, parent: np.ndarray, fst: float, columns: int) -> np.ndarray:
    """Balding-Nichols frequencies of `columns` populations that drifted from `parent`."""
    spread = (1 - fst) / fst
    return np.clip(rng.beta(parent[:, None] * spread, (1 - parent[:, None]) * spread, size=(len(parent), columns)), 0.01, 0.99)


class World:
    """Populations with their true frequencies, reference people drawn from them, and the model fitted on those."""

    def __init__(self, seed: int, frequencies: Optional[np.ndarray] = None, classes: tuple[str, ...] = CLASSES) -> None:
        self.rng = np.random.default_rng(seed)
        self.classes = classes
        ancestor = self.rng.uniform(0.05, 0.6, N_SITES)
        self.truth = drifted(self.rng, ancestor, 0.01, len(classes)) if frequencies is None else frequencies(ancestor, self.rng)
        self.chrom = np.repeat(CHROMS, PER_CHROM)
        self.pos = np.tile(np.arange(1, PER_CHROM + 1) * SPACING, len(CHROMS)).astype(np.int64)
        self.labels = np.repeat(np.arange(len(classes)), PEOPLE_PER_CLASS)
        self.reference = self.rng.binomial(2, self.truth[:, self.labels]).astype(np.int8)
        self.fitted = european.fit_model(self.sites(), self.reference, self.labels, classes, european_build.PRIOR_ALLELES)

    def sites(self) -> pl.DataFrame:
        return pl.DataFrame({"chrom": self.chrom, "pos": self.pos, "ref": ["A"] * N_SITES, "alt": ["C"] * N_SITES})

    def person(self, class_name: str) -> np.ndarray:
        return self.rng.binomial(2, self.truth[:, self.classes.index(class_name)]).astype(np.int8)


@pytest.fixture(scope="module")
def world() -> World:
    return World(seed=14)


def write_genome(folder: Path, world: World, copies: np.ndarray, facet: Optional[dict] = WHOLE_GENOME) -> Path:
    """A person as a variant-only sample folder: a record only where they carry the alternate allele, the facet
    record just-vcf leaves and the (empty) record of filtered-out sites."""
    carried = copies >= 1
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "chrom": world.chrom[carried], "start": world.pos[carried].astype(np.uint32),
        "ref": ["A"] * int(carried.sum()), "alt": ["C"] * int(carried.sum()),
        "genotype": [["A", "C"] if c == 1 else ["C", "C"] for c in copies[carried].tolist()],
        "filter": ["PASS"] * int(carried.sum()),
        "GT": ["0/1" if c == 1 else "1/1" for c in copies[carried].tolist()],
    }, schema=SCHEMA).write_parquet(folder / NORMALIZED_PARQUET_NAME)
    if facet is not None:
        (folder / restoration.VCF_FACET_NAME).write_text(json.dumps(facet), encoding="utf-8")
    pl.DataFrame(schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(folder / restoration.FILTERED_OUT_SITES_NAME)
    return folder


def mixture_says(folder: Path, absent_read_as: str = "restore", **shares: float) -> Path:
    """Store a gnomAD mixture answer for the sample in `folder`, as that model's own run would: the shares given,
    the rest as its non-Finnish European group. The European gate reads it."""
    listed = {"nfe": 1.0 - sum(shares.values()), **shares}
    key = results.normalized_key(folder)
    assert key is not None
    results.write_record(folder, results.ModelRecord(
        model="gnomad_mixture", model_version=models.MODELS["gnomad_mixture"].version, status="computed",
        computed_at="2026-12-25T10:00:00+00:00", normalized_file=key,
        result={"shares": [{"group": g, "name": models.group_name(models.GNOMAD_MIXTURE, g),
                            "short_name": models.group_short_name(models.GNOMAD_MIXTURE, g), "share": s,
                            "low": None, "high": None} for g, s in listed.items()],
                "markers": {"in_table": 100, "used": 95, "called": 60, "restored": 35, "absent": 5, "unreadable": 0},
                "converged": True, "reading": models.MIXTURE_READING, "absent_read_as": absent_read_as}))
    return folder


def continental_says(folder: Path, group: str = "EUR", confidence: float = 0.98, version: Optional[int] = None,
                     mixture: Optional[dict[str, float]] = None, no_mixture: bool = False) -> Path:
    """Store a continental call for the sample in `folder`, shaped as `compute.run_superpopulation` shapes it,
    and (unless `no_mixture`) a gnomAD mixture answer that reads it as wholly European, or with `mixture`'s shares."""
    if not no_mixture and not (folder / results.ANCESTRY_FILENAME).exists():
        mixture_says(folder, **(mixture or {}))
    key = results.normalized_key(folder)
    assert key is not None
    continental = models.SUPERPOPULATION
    results.write_record(folder, results.ModelRecord(
        model=continental.id, model_version=continental.version if version is None else version, status="computed",
        computed_at="2026-12-25T10:00:00+00:00", normalized_file=key,
        result={"ranked": [{"label": group, "name": models.group_name(continental, group),
                            "short_name": models.group_short_name(continental, group), "probability": confidence}],
                "broad_group": group, "broad_group_name": models.group_name(continental, group), "distance": None,
                "close_to_panel": None, "confident": confidence >= MIN_ANCESTRY_CONFIDENCE, "note": ""}))
    return folder


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "cache"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(directory))
    monkeypatch.setenv("PRS_CACHE_DIR", str(tmp_path / "prs-cache"))
    return directory


@pytest.fixture
def small_genomes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The synthetic genome has thousands of calls, not millions: the whole-genome floor is lowered, and the
    hard-region mask is the test's, never the network's."""
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 5_000)
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (MASK, "the test's mask"))


def install(world: World, cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> models.AncestryModel:
    """The European model registered with `world`'s fitted model as its artefact, installed in the test's cache."""
    path = tmp_path / f"european_{id(world)}.npz"
    european.save_model(world.fitted.model, path)
    artefact = Artefact(filename="european_population.npz", size_bytes=path.stat().st_size,
                        sha256=artefacts.sha256_of(path), description="test")
    model = models.EUROPEAN_POPULATION.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    monkeypatch.setattr(compute, "EUROPEAN_POPULATION", model)
    artefacts.install_artefact(model, path)
    return model


@pytest.fixture
def installed(world: World, cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, small_genomes: None) -> models.AncestryModel:
    return install(world, cache, tmp_path, monkeypatch)


def run(folder: Path, **kwargs) -> results.ModelRecord:
    """The European model's record for the sample; the stored continental call is reused, never computed."""
    records = run_models(folder, [models.EUROPEAN_POPULATION.id], **kwargs)
    assert [r.model for r in records] == [models.SUPERPOPULATION.id, models.EUROPEAN_POPULATION.id]
    return records[1]


# --------------------------------------------------------------------------- the model itself


def test_the_fitted_model_names_new_people_of_each_class_and_survives_its_file(world: World, tmp_path: Path) -> None:
    model = world.fitted.model
    assert model.classes == CLASSES and model.n_sites == N_SITES
    # Counted from the reference people themselves, not copied.
    for k in range(len(CLASSES)):
        block = world.reference[:, world.labels == k]
        assert (model.alt_counts[k] == block.sum(axis=1)).all() and (model.allele_counts[k] == 2 * PEOPLE_PER_CLASS).all()
    assert world.fitted.held_out_accuracy == 1.0
    european.save_model(model, tmp_path / "a.npz")
    european.save_model(model, tmp_path / "b.npz")
    assert artefacts.sha256_of(tmp_path / "a.npz") == artefacts.sha256_of(tmp_path / "b.npz")  # one build, one hash
    back = european.load_model(tmp_path / "a.npz")
    assert back.sites.equals(model.sites) and back.classes == model.classes
    assert (back.alt_counts == model.alt_counts).all() and (back.prior_mean == model.prior_mean).all()
    assert (back.temperature, back.prior_alleles) == (model.temperature, model.prior_alleles)
    for name in CLASSES:
        prediction = european.classify(back, world.person(name))
        assert prediction.ranked[0][0] == name and prediction.sites_read == N_SITES
        assert sum(p for _, p in prediction.ranked) == pytest.approx(1.0)


def test_sites_without_a_genotype_leave_the_score_and_a_small_class_is_pulled_to_the_mean() -> None:
    alt = np.array([[30.0, 0.0], [3.0, 0.0]], dtype=np.float32)
    alleles = np.array([[100.0, 100.0], [10.0, 0.0]], dtype=np.float32)
    mean = european.prior_mean_of(alt, alleles)
    tables = european.log_tables(alt, alleles, mean, 60.0)
    assert np.exp(tables).sum(axis=0) == pytest.approx(1.0, abs=1e-5)  # three genotypes, one distribution
    # The frequency a class is read at is its counts with the prior's 60 alleles added at the mean: the class
    # resting on 10 alleles is pulled most of the way there, the one resting on 100 less than half.
    read_at = np.exp(tables[1]) / 2 + np.exp(tables[2])
    assert read_at[0, 0] == pytest.approx((30 + 60 * mean[0]) / 160, abs=1e-5)
    assert read_at[1, 0] == pytest.approx((3 + 60 * mean[0]) / 70, abs=1e-5)
    assert read_at[1, 1] == pytest.approx(mean[1], abs=1e-5)  # nothing read in the class: the prior alone
    # An unread site adds nothing to any score.
    read = european.score_one(np.array([1, -1], dtype=np.int8), tables)
    assert read == pytest.approx(tables[1, :, 0].astype(np.float64))


def test_the_temperature_is_fitted_on_scores_that_leave_the_person_out_of_the_prior_mean_too() -> None:
    """Small classes: a person left in the prior mean leaks into their own score (the first run's fault)."""
    rng = np.random.default_rng(3)
    truth = drifted(rng, rng.uniform(0.1, 0.9, 3_000), 0.002, 3)
    labels = np.repeat(np.arange(3), 6)
    copies = rng.binomial(2, truth[:, labels]).astype(np.int8)
    sites = pl.DataFrame({"chrom": ["1"] * 3_000, "pos": np.arange(1, 3_001), "ref": ["A"] * 3_000, "alt": ["C"] * 3_000})
    fitted = european.fit_model(sites, copies, labels, ("a", "b", "c"), 60.0)
    alt, alleles = european.class_counts(copies, labels, 3)
    for person in (0, 7, 17):
        known = copies[:, person]
        alt_out, alleles_out = alt.copy(), alleles.copy()
        alt_out[labels[person]] -= known
        alleles_out[labels[person]] -= 2
        exact = european.score_one(known, european.log_tables(
            alt_out, alleles_out, european.prior_mean_of(alt_out, alleles_out), 60.0))
        assert fitted.held_out_scores[person] == pytest.approx(exact, rel=1e-6)
        leaky = european.score_one(known, european.log_tables(alt_out, alleles_out, european.prior_mean_of(alt, alleles), 60.0))
        assert not np.allclose(leaky, exact, rtol=1e-6)


# --------------------------------------------------------------------------- end to end, the label and its sentence


def test_a_whole_genome_gets_its_group_with_how_it_was_read(tmp_path: Path, world: World, installed: models.AncestryModel) -> None:
    copies = world.person("TSI")
    record = run(continental_says(write_genome(tmp_path / "tuscan", world, copies)))
    assert record.status == "computed", record.reason
    result = record.result
    assert result["ranked"][0]["label"] == "TSI" and result["ranked"][0]["short_name"] == "Tuscan"
    assert [r["probability"] for r in result["ranked"]] == sorted((r["probability"] for r in result["ranked"]), reverse=True)
    assert all(r["probability"] >= european.MIN_REPORTED_PROBABILITY for r in result["ranked"])
    assert (result["broad_group"], result["broad_group_name"], result["absent_read_as"]) == ("EUR", "European", "restore")
    # The Tuscan lead's own sentence, and that one group is named; nothing about a group it does not lead with.
    lead = result["ranked"][0]["probability"]
    assert result["reading"] == models.european_reading("TSI", lead) and result["note"] == ""
    assert result["reading"].startswith(models.EUROPEAN_GROUP_READINGS["TSI"]) and "Greeks (36 of 36)" in result["reading"]
    assert result["reading"].endswith(models.SINGLE_GROUP_READING) and "Eastern European" not in result["reading"]
    assert result["confidence_words"] == models.european_confidence_words(lead) == "strong"
    assert result["confidence_reading"] == models.european_confidence_reading(lead)
    gate = dict(result["gate"])
    mixture_gate = gate.pop("mixture")
    assert gate == {"model": "superpopulation", "model_version": models.SUPERPOPULATION.version,
                    "broad_group": "EUR", "confidence": 0.98, "confidence_required": MIN_ANCESTRY_CONFIDENCE}
    assert (mixture_gate["model"], mixture_gate["outside_europe_share"], mixture_gate["near_europe_share"]) == ("gnomad_mixture", 0.0, 0.0)
    assert record.read_from == {m: results.record_digest(results.read_records(tmp_path / "tuscan")[m])
                                for m in ("superpopulation", "gnomad_mixture")}
    # How the file was read: carriers called, the rest restored, nothing inside the mask used.
    masked = world.pos <= MASK["region_end"][0]
    sites = result["sites"]
    assert sites["panel"] == N_SITES and sites["observed"] == int((copies >= 1).sum())
    assert sites["hard_region_mask"] is True and sites["left_out_in_hard_regions"] == int(((copies >= 1) & masked).sum()) > 100
    assert sites["used"] == sites["observed"] + sites["absent_read_as_reference"] - sites["left_out_in_hard_regions"]
    assert sites["used"] <= int((~masked).sum()) and sites["unusable"] == N_SITES - sites["used"]
    assert sites["required"] == int(np.ceil(european.MIN_SITE_SHARE * N_SITES)) <= sites["used"]


def test_the_class_learned_from_ukrainians_is_served_as_eastern_european_with_its_sentence(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    record = run(continental_says(write_genome(tmp_path / "east", world, world.person("Ukrainian"))))
    assert record.status == "computed", record.reason
    top = record.result["ranked"][0]
    assert (top["label"], top["name"], top["short_name"]) == (
        "eastern_european", "Eastern European (Ukrainian reference)", "Eastern European")
    assert "Ukrainian" not in {row["label"] for row in record.result["ranked"]}
    assert record.result["reading"] == f"{models.EASTERN_EUROPEAN_READING} {models.SINGLE_GROUP_READING}"
    assert models.EASTERN_EUROPEAN_READING == (
        "Closest to our Eastern European reference, 96 people from Ukraine. People with roots in neighbouring "
        "countries get the same answer (every Belarusian, Lithuanian, Latvian, Czech and Croatian tested, and "
        "nearly every Russian and Slovak), and so did 7 of 13 Germans read from few positions; this reading "
        "cannot tell them apart.")
    assert "Poland" not in models.EASTERN_EUROPEAN_READING  # that claim rested on one genome


def test_every_leading_group_has_its_sentence_and_a_weak_lead_says_so() -> None:
    """Each group says who else is placed in it, in sight; a lead under 0.7 says the placement is weak, with the
    measured figure; every reading says that one group is named and no mixture."""
    assert set(models.EUROPEAN_GROUP_READINGS) == {g.id for g in models.EUROPEAN_GROUPS}
    for group in models.EUROPEAN_GROUPS:
        sentence = models.EUROPEAN_GROUP_READINGS[group.id]
        assert sentence.startswith("Closest to our ") and sentence.endswith(".") and re.search(r"\d+ people", sentence)
        strong, weak = models.european_reading(group.id, 0.95), models.european_reading(group.id, 0.55)
        assert strong == f"{sentence} {models.SINGLE_GROUP_READING}"
        assert weak == f"{sentence} {models.european_confidence_reading(0.55)} {models.SINGLE_GROUP_READING}"
        assert "A weak placement" in weak and "21 were placed in their own group (41%)" in weak
    assert "does not report a mixture" in models.SINGLE_GROUP_READING and "parents from two groups" in models.SINGLE_GROUP_READING
    words = {p: models.european_confidence_words(p) for p in (0.2, 0.5, 0.6999, 0.7, 0.8999, 0.9, 1.0)}
    assert words == {0.2: "weak", 0.5: "weak", 0.6999: "weak", 0.7: "fair", 0.8999: "fair", 0.9: "strong", 1.0: "strong"}
    # The bands cover every probability once, and their people are the 752 held out.
    bands = models.EUROPEAN_CONFIDENCE
    assert [b[0] for b in bands] == ["weak", "fair", "strong"] and bands[0][1] == 0.0 and bands[-1][2] == 1.0
    assert all(a[2] == b[1] for a, b in zip(bands, bands[1:])) and sum(b[4] for b in bands) == 752
    assert [round(b[3] / b[4], 2) for b in bands] == [0.41, 0.89, 0.97]
    for _, _, _, right, leads in bands:  # the model's details quote the same figures
        assert f"{right} of {leads}" in models.EUROPEAN_POPULATION.details.accuracy


def test_the_registry_entry_names_the_groups_plainly_and_is_not_published_yet() -> None:
    model = models.EUROPEAN_POPULATION
    assert model.kind == "population" and model.requires == ("superpopulation", "gnomad_mixture") and model.show_populations
    names = {g.id: g.short_name for g in model.groups}
    assert names == {"CEU_GBR": "North-western European", "FIN": "Finnish", "IBS": "Spanish", "TSI": "Tuscan",
                     "French": "French", "Russian": "Russian", "Basque": "Basque", "Sardinian": "Sardinian",
                     "Orcadian": "Orcadian", "Adygei": "Adygei", "eastern_european": "Eastern European"}
    assert all(g.region == "EUR" for g in model.groups)
    # A group the fine model also has is sampled at the same place; the Eastern European one is no point on a map.
    fine = {g.id: (g.lat, g.lon) for g in models.FINE_POPULATION.groups}
    for group in model.groups:
        assert (group.lat, group.lon) == ((None, None) if group.id == "eastern_european" else fine[group.id])
    # Every class the builder can make is a group here, under its own id or the label it is served as.
    built = {models.EUROPEAN_CLASS_LABELS.get(c, c) for c in (*european_build.PANEL_CLASSES, european_build.COHORT_CLASS)}
    assert built - {"Bergamo"} == set(names)
    assert model.artefacts[0].published is None
    assert not any("Ukrainian" == g.name or g.name.startswith("Ukrainian") for g in model.groups)


# --------------------------------------------------------------------------- the gates


@pytest.mark.parametrize(("group", "confidence", "said"), [
    ("EAS", 0.99, "continental group of this genome is East Asian"),
    ("AFR", 0.95, "continental group of this genome is African"),
    ("EUR", 0.62, "confidence of 0.62, under the 0.8"),
])
def test_a_genome_that_is_not_confidently_european_gets_no_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, group: str, confidence: float, said: str
) -> None:
    """The model has European classes only: without the gate a person from anywhere is told one of them."""
    record = run(continental_says(write_genome(tmp_path / "elsewhere", world, world.person("FIN")), group, confidence))
    assert record.status == "not_assessed" and said in record.reason
    assert "ranked" not in record.result and record.result["gate"]["broad_group"] == group


def test_without_a_current_continental_call_the_gate_names_the_model_to_run(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    folder = write_genome(tmp_path / "new", world, world.person("FIN"))
    gate = compute.continental_gate(folder)
    assert not gate.passed and gate.result is None and "Run `superpopulation` first" in gate.reason
    continental_says(folder, version=models.SUPERPOPULATION.version + 1)  # an answer of another version of that model
    assert not compute.continental_gate(folder).passed
    continental_says(folder)
    assert compute.continental_gate(folder).passed


@pytest.mark.parametrize(("facet", "said"), [
    ({"assembly_label": "GRCh38", "absence_means": "weak_reference", "callset_type": "array"}, "genotyping chip"),
    ({"assembly_label": "GRCh38", "lifted_from": "GRCh37", "absence_means": "unknown"}, "lifted from GRCh37"),
    ({"assembly_label": "GRCh38", "absence_means": "blocks"}, "blocks"),  # a gVCF
])
def test_a_chip_a_lifted_file_and_a_gvcf_get_no_answer_in_restoration_s_own_words(
    tmp_path: Path, world: World, installed: models.AncestryModel, facet: dict, said: str
) -> None:
    folder = continental_says(write_genome(tmp_path / "unreadable", world, world.person("FIN"), facet))
    record = run(folder)
    assert record.status == "not_assessed" and "ranked" not in (record.result or {})
    # The reason is the verdict the mixtures get for the same file, quoted, not a second rule.
    verdict = european.read_sample(world.fitted.model, folder / NORMALIZED_PARQUET_NAME)
    assert not verdict.restoration_enabled and verdict.copies is None
    assert verdict.restoration in record.reason and said in record.reason
    assert "It needs a whole genome on GRCh38" in record.reason


def test_a_file_whose_build_nothing_names_gets_no_answer(tmp_path: Path, world: World, installed: models.AncestryModel) -> None:
    facet = {"assembly_label": None, "absence_means": "weak_reference"}
    folder = continental_says(write_genome(tmp_path / "unlabelled", world, world.person("FIN"), facet))
    assert not european.read_sample(world.fitted.model, folder / NORMALIZED_PARQUET_NAME).restoration_enabled
    record = run(folder, declared_build="GRCh38")
    assert record.status == "not_assessed" and "ranked" not in (record.result or {})


def test_an_exome_sized_file_gets_no_answer(tmp_path: Path, world: World, installed: models.AncestryModel) -> None:
    copies = np.where(np.arange(N_SITES) < 3_000, world.person("FIN"), 0).astype(np.int8)  # calls in one corner only
    record = run(continental_says(write_genome(tmp_path / "exome", world, copies)))
    assert record.status == "not_assessed" and "ranked" not in (record.result or {})
    assert "whole-genome" in record.reason and "It needs a whole genome on GRCh38" in record.reason


def test_too_few_sites_read_gets_no_answer_and_the_floor_is_the_measured_one(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert european.MIN_SITE_SHARE == 0.75  # docs/ANCESTRY.md: the lowest share at which a leading answer stayed one
    assert compute.european_site_floor(world.fitted.model) == 18_000 == 0.75 * N_SITES
    copies = world.person("FIN")
    full = run(continental_says(write_genome(tmp_path / "full", world, copies)))
    assert full.status == "computed" and full.result["note"] == ""  # 94 % read: a full reading
    # Between the floor and a full reading the answer is given, and says its probabilities are flatter.
    monkeypatch.setattr(european, "FULL_READING_SHARE", 0.97)
    partial = run(continental_says(write_genome(tmp_path / "partial", world, copies)))
    assert partial.status == "computed" and partial.result["ranked"] == full.result["ranked"]
    assert partial.result["note"].startswith(f"Only {partial.result['sites']['used'] / N_SITES:.0%} of the model's positions")
    monkeypatch.setattr(european, "MIN_SITE_SHARE", 0.99)  # the mask alone leaves out a twentieth
    record = run(continental_says(write_genome(tmp_path / "thin", world, copies)))
    floor = int(np.ceil(0.99 * N_SITES))
    assert record.status == "not_assessed" and set(record.result) == {"gate"}
    assert f"no answer is given under {floor:,} (99%)" in record.reason
    assert f"Only {full.result['sites']['used']:,} of the model's {N_SITES:,} positions" in record.reason


def test_a_sample_without_its_record_of_filtered_out_sites_or_its_facet_record_gets_no_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    """Both are what restoration needs to read an absent position: a call the quality filter dropped is not a
    reference call, and without the facet record nothing says what an absent position means."""
    no_filtered = continental_says(write_genome(tmp_path / "a", world, world.person("FIN")))
    (no_filtered / restoration.FILTERED_OUT_SITES_NAME).unlink()
    record = run(no_filtered)
    assert record.status == "not_assessed" and set(record.result) == {"gate"}
    assert restoration.FILTERED_OUT_SITES_NAME in record.reason and "It needs a whole genome on GRCh38" in record.reason
    no_facet = continental_says(write_genome(tmp_path / "b", world, world.person("FIN"), facet=None))
    record = run(no_facet, declared_build="GRCh38")  # the build is then read from the declared one
    assert record.status == "not_assessed" and "ranked" not in (record.result or {})
    assert restoration.VCF_FACET_NAME in record.reason and "normalize the sample again" in record.reason


def test_without_the_map_of_hard_regions_no_answer_is_given(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model was measured with the positions inside hard-to-read regions left out; what it says with them
    left in was not, so offline it says nothing, and the report shows the reason."""
    folder = continental_says(write_genome(tmp_path / "offline", world, world.person("FIN")))
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "offline: could not fetch"))
    record = run(folder)
    assert record.status == "not_assessed" and set(record.result) == {"gate"}
    assert "offline: could not fetch" in record.reason and "was not measured" in record.reason
    view = ancestry_report.ancestry_models_view([("X", folder, None)])
    html = ancestry_section(view)
    assert "offline: could not fetch" in visible_text(html) and "Closest reference group" not in html
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (MASK, "the test's mask"))
    assert run(folder).status == "computed"  # a refusal is tried again


# --------------------------------------------------------------------------- the gate by the gnomAD mixture


@pytest.mark.parametrize(("shares", "passes", "said"), [
    ({}, True, ""),
    ({"mid": 0.27, "asj": 0.2}, True, ""),  # where Sardinians and Tuscans are
    ({"mid": 0.45}, False, "45% of this genome as like its Middle Eastern group"),  # a Levantine genome
    ({"eas": 0.5}, False, "50% of this genome as like groups from outside Europe (East Asian 50%)"),  # a child of two continents
    ({"sas": 0.10, "afr": 0.05}, False, "15% of this genome as like groups from outside Europe"),
])
def test_a_genome_the_gnomad_mixture_does_not_read_as_european_gets_no_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, shares: dict[str, float], passes: bool, said: str
) -> None:
    """The continental call has five groups and no Middle Eastern one: a Levantine person's nearest reference
    people there are Europeans, and without this gate the model named them Tuscan at 0.96 to 1.00."""
    folder = continental_says(write_genome(tmp_path / "person", world, world.person("TSI")), mixture=shares)
    record = run(folder)
    assert (record.status == "computed") == passes, record.reason
    stored = record.result["gate"]["mixture"]
    assert stored["outside_europe_share"] == pytest.approx(sum(v for g, v in shares.items() if g in compute.OUTSIDE_EUROPE_GROUPS))
    assert stored["near_europe_share"] == pytest.approx(shares.get("mid", 0.0))
    assert ("ranked" in record.result) == passes
    if not passes:
        assert said in record.reason and compute.EUROPEAN_GATE_WHY in record.reason
        assert record.result["gate"]["broad_group"] == "EUR"  # the continental call had let it through


def test_the_european_gate_is_the_ancient_mixture_s_own_and_needs_a_restored_mixture_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert models.EUROPEAN_POPULATION.requires == ("superpopulation", "gnomad_mixture")
    assert "gnomad_mixture" in models.ANCIENT_MIXTURE.requires
    # One rule: the verdict is the same function's for both models, on every stored answer; only the reason differs.
    for index, shares in enumerate(({}, {"mid": 0.31}, {"mid": 0.30}, {"afr": 0.14}, {"afr": 0.13}, {"eas": 0.07, "sas": 0.07})):
        folder = continental_says(write_genome(tmp_path / f"p{index}", world, world.person("FIN")), mixture=shares)
        ancient_s, european_s = compute.european_gate(folder), compute.european_gate(folder, compute.EUROPEAN_GATE_WHY)
        assert (ancient_s.passed, ancient_s.result) == (european_s.passed, european_s.result)
        assert ancient_s.passed == compute.reads_as_european({"nfe": 1 - sum(shares.values()), **shares})
        assert (run(folder).status == "computed") == european_s.passed
    asked: list[str] = []
    real = compute.european_gate
    monkeypatch.setattr(compute, "european_gate", lambda folder, why=compute.ANCIENT_GATE_WHY: asked.append(why) or real(folder, why))
    run(continental_says(write_genome(tmp_path / "spied", world, world.person("FIN"))))
    assert asked == [compute.EUROPEAN_GATE_WHY]
    # No mixture answer, or one read from the listed positions only: nothing is known, nothing is given.
    without = continental_says(write_genome(tmp_path / "without", world, world.person("FIN")), no_mixture=True)
    record = run(without)
    assert record.status == "not_assessed" and "Run `gnomad_mixture` first" in record.reason and "ranked" not in record.result
    listed = write_genome(tmp_path / "listed", world, world.person("FIN"))
    mixture_says(listed, absent_read_as="truncated")
    record = run(continental_says(listed))
    assert record.status == "not_assessed" and "only the positions the file lists" in record.reason


def test_a_stored_answer_does_not_survive_a_changed_continental_call_or_mixture(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    """The answer keeps what it read (`read_from`); when that changes it is stale, and the next run makes it anew."""
    folder = continental_says(write_genome(tmp_path / "person", world, world.person("FIN")))
    first = run(folder)
    assert first.status == "computed" and set(first.read_from) == {"superpopulation", "gnomad_mixture"}

    def state() -> results.ModelState:
        return {m.id: m for m in results.sample_state(folder, None).models}["european_population"]

    assert (state().stale, state().stale_reason) == (False, "")
    continental_says(folder)  # the same call stored again: nothing it read has changed
    assert not state().stale and run(folder) == first
    continental_says(folder, "EAS", 0.99)  # the continental model answered anew for the same file
    assert (state().status, state().stale, state().stale_reason) == ("computed", True, "inputs")
    html = ancestry_section(ancestry_report.ancestry_models_view([("X", folder, None)]))
    assert "another model's answer that has changed since" in visible_text(html)
    again = run(folder)
    assert again.status == "not_assessed" and "East Asian" in again.reason and "ranked" not in again.result
    continental_says(folder)
    back = run(folder)
    assert back.status == "computed" and back.result["ranked"] == first.result["ranked"] and not state().stale
    mixture_says(folder, mid=0.5)  # the mixture answered anew
    assert (state().stale, state().stale_reason) == (True, "inputs")
    assert run(folder).status == "not_assessed"


# --------------------------------------------------------------------------- restoration, not the listed sites


def shifted_world() -> World:
    """Two populations, the second carrying the alternate allele more often everywhere: a genome read at its
    carried sites alone looks like the second whichever it is from."""
    def frequencies(ancestor: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        first = drifted(rng, ancestor, 0.003, 1)[:, 0]
        return np.stack([first, np.clip(first + 0.04, 0.01, 0.99)], axis=1)
    return World(seed=21, frequencies=frequencies, classes=("CEU_GBR", "FIN"))


def test_a_file_is_read_with_restoration_and_reading_its_listed_sites_only_would_change_the_answer(
    tmp_path: Path, cache: Path, small_genomes: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = shifted_world()
    install(world, cache, tmp_path, monkeypatch)
    copies = world.person("CEU_GBR")
    folder = continental_says(write_genome(tmp_path / "north-west", world, copies))
    record = run(folder)
    assert record.status == "computed", record.reason
    model = world.fitted.model
    listed = european.listed_only_copies(model, folder / NORMALIZED_PARQUET_NAME)
    assert set(np.unique(listed)) == {-1, 1, 2}  # the listed sites are the non-reference ones
    wrong = european.classify(model, listed).ranked[0]
    assert wrong[0] == "FIN" and wrong[1] > 0.9  # confidently the population with more alternate alleles
    served = record.result["ranked"][0]
    assert served["label"] == "CEU_GBR" and served["probability"] > 0.9
    # The served answer is the one of the restored reading, site for site.
    restored = european.read_sample(model, folder / NORMALIZED_PARQUET_NAME)
    assert restored.sites_read > 1.5 * int((listed >= 0).sum())
    again = european.classify(model, restored.copies)
    assert (served["label"], served["probability"]) == (again.ranked[0][0], round(again.ranked[0][1], 4))
    # What was read is the person's own genotype, the reference ones included; nothing inside the mask is read,
    # and outside it only reference sites with no call nearby are left out.
    read, outside_mask = restored.copies >= 0, world.pos > MASK["region_end"][0]
    assert (restored.copies[read] == copies[read]).all() and int((copies[read] == 0).sum()) > 5_000
    assert not read[~outside_mask].any() and (copies[outside_mask & ~read] == 0).all()


# --------------------------------------------------------------------------- details for every model

#: What a details text may not hold: this project's codes, code spelling, and the trade's abbreviations.
FORBIDDEN = [
    r"\bRM\d+", r"\bD\d+\b", r"\b[SC]\d+\b", "`", "_", r"\bECE\b", r"\bPCA\b", r"\bkNN\b", r"\bFst\b", r"\bLD\b",
    r"\bSNPs?\b", r"\bMAF\b", r"\bHWE\b", r"\bHGDP\b", r"\bAADR\b", r"1240K", r"\br2\b", r"\bWGS\b", r"\bVCF\b",
    r"\bgVCF\b", r"\bGRCh\d+", r"\bbeta-binomial\b", r"\bnaive.Bayes\b", r"\bbootstrap\b", r"\bposterior\b",
]
#: Capital-letter abbreviations a details text may use as they are.
PLAIN_ABBREVIATIONS = {"BCE", "DNA", "PLoS"}  # the last a journal's name


def sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.?!])\s+(?=[A-Z0-9])", text.strip()) if part]


@pytest.mark.parametrize("model_id", list(models.MODELS))
def test_every_model_has_details_in_plain_sentences_free_of_internal_codes(model_id: str) -> None:
    model = models.MODELS[model_id]
    details = model.details.model_dump()
    assert list(details) == ["method", "training", "validation", "accuracy", "fails_on"]
    group_codes = {g.id for m in models.MODELS.values() for g in m.groups
                   if re.search(r"[A-Z]{3}|_", g.id) or (g.id.islower() and len(g.id) <= 3)}
    for field, text in details.items():
        assert 40 <= len(text) and 1 <= len(sentences(text)) <= 2, (model_id, field, sentences(text))
        assert text.endswith(".") and text == text.strip()
        for pattern in FORBIDDEN:
            assert not re.search(pattern, text), (model_id, field, pattern)
        words = set(re.findall(r"[A-Za-z0-9_]+", text))
        assert not (words & group_codes), (model_id, field, words & group_codes)
        capitals = set(re.findall(r"\b[A-Z]{2,}[A-Za-z0-9]*\b", text))
        assert capitals <= PLAIN_ABBREVIATIONS, (model_id, field, capitals)
        if "gnomAD" in text:  # a database's name, said in full where it first appears
            assert "Genome Aggregation Database (gnomAD)" in text
    # A figure, or the words that none was measured.
    for field in ("validation", "accuracy"):
        assert re.search(r"\d", details[field]) or "not measured" in details[field], (model_id, field)


FIGURE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
DOCUMENTS = ("docs/ANCESTRY.md", "docs/ancestry/european_population.md")


def test_every_figure_in_the_european_model_s_details_and_sentences_is_one_the_documents_give() -> None:
    """A figure a reader is shown is taken from somewhere: the measurement tables of the two documents, and for
    the confidence bands and the model's size the constants the code itself uses."""
    workspace = Path(__file__).resolve().parents[2]
    documented = set()
    for name in DOCUMENTS:
        documented |= set(FIGURE.findall((workspace / name).read_text(encoding="utf-8")))
    model = models.EUROPEAN_POPULATION
    shown = {**model.details.model_dump(), **{f"reading of {k}": v for k, v in models.EUROPEAN_GROUP_READINGS.items()},
             **{f"caveat {i}": c for i, c in enumerate(model.caveats)}, "description": model.description}
    for where, text in shown.items():
        missing = set(FIGURE.findall(text)) - documented
        assert not missing, (where, sorted(missing))
    # The constants behind the figures.
    details = model.details
    assert f"{len(model.groups)} European reference groups" in details.method
    assert f"{model.artefacts[0].description.split()[0]} positions" in details.method  # the file's own site count
    people = [int(n) for n in re.findall(r"(\d+) (?:north-western|Finns|Spaniards|Tuscans|French|Russians|Basques|"
                                         r"Sardinians|Orcadians|Adygei|unrelated people)", details.training)]
    assert len(people) == len(model.groups) and sum(people) == sum(b[4] for b in models.EUROPEAN_CONFIDENCE) == 752
    assert f"{sum(people)} whole genomes" in details.training and f"Each of the {sum(people)} people" in details.validation
    for group, sentence in models.EUROPEAN_GROUP_READINGS.items():  # each sentence gives its reference's own size
        size = re.search(r"(\d+) people", sentence).group(1)
        assert re.search(rf"\b{size} (?!of)", details.training), (group, size)
    assert "451" in details.validation and "one whole genome" in details.validation  # 452 people, one not on an array


def test_the_listing_serves_the_details_and_says_what_each_population_model_is_the_default_for() -> None:
    load_env()
    listed = {view.id: view for view in ancestry_ops.list_models()}
    assert set(listed) == set(models.MODELS)
    for model_id, view in listed.items():
        assert view.details == models.MODELS[model_id].details
        assert set(view.model_dump()["details"]) == {"method", "training", "validation", "accuracy", "fails_on"}
    assert listed["european_population"].show_populations and not listed["fine_population"].show_populations
    assert "European" in listed["european_population"].default_for and listed["fine_population"].default_for
    assert [v.id for v in listed.values() if v.default_for] == ["european_population", "fine_population"]
    assert listed["european_population"].requires == ["superpopulation", "gnomad_mixture"]


# --------------------------------------------------------------------------- the default model, and the report


def _sample(root: Path, name: str) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1" + name.encode() + b"PAR1")
    return folder


def _store(folder: Path, model_id: str, result: dict) -> None:
    key = results.normalized_key(folder)
    assert key is not None
    results.write_record(folder, results.ModelRecord(
        model=model_id, model_version=models.MODELS[model_id].version, status="computed",
        computed_at="2026-12-25T14:00:00+00:00", normalized_file=key, result=result))


def _european(ranked: list[tuple[str, float]]) -> dict:
    model = models.EUROPEAN_POPULATION
    return {"ranked": [{"label": label, "name": models.group_name(model, label),
                        "short_name": models.group_short_name(model, label), "probability": p} for label, p in ranked],
            "broad_group": "EUR", "broad_group_name": "European", "distance": None, "close_to_panel": None,
            "reading": models.european_reading(ranked[0][0], ranked[0][1]),
            "confidence_words": models.european_confidence_words(ranked[0][1]), "note": "",
            "sites": {"panel": 100, "used": 95, "observed": 40, "absent_read_as_reference": 57, "unusable": 5,
                      "hard_region_mask": True, "left_out_in_hard_regions": 2, "required": 75}}


@pytest.fixture
def european_here(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> models.AncestryModel:
    """The European model's file is on this machine (a stand-in registered with its own hash)."""
    path = tmp_path / "stand-in.npz"
    path.write_bytes(b"stand-in model file")
    artefact = Artefact(filename="european_population.npz", size_bytes=path.stat().st_size,
                        sha256=artefacts.sha256_of(path), description="test")
    model = models.EUROPEAN_POPULATION.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    artefacts.install_artefact(model, path)
    return model


@pytest.mark.parametrize(("group", "confidence", "default"), [
    ("EUR", 0.98, "european_population"),
    ("EUR", 0.62, "fine_population"),  # not a call the app uses
    ("EAS", 0.99, "fine_population"),
    (None, 0.0, "fine_population"),  # no continental call stored yet
])
def test_the_default_population_model_follows_the_stored_continental_call(
    tmp_path: Path, european_here: models.AncestryModel, group: Optional[str], confidence: float, default: str
) -> None:
    folder = _sample(tmp_path, "person")
    if group is not None:
        continental_says(folder, group, confidence)
    state = results.sample_state(folder, None)
    assert (state.default_population_model, state.default_population_reason) == (default, "")
    assert [m.id for m in state.models if m.default_for_sample] == [default]
    assert [m.id for m in state.models] == list(models.MODELS)


def test_the_european_model_is_no_default_on_a_machine_that_cannot_run_it(
    tmp_path: Path, cache: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its file is published nowhere yet (`published=None`), so a fresh machine has no way to compute it: the
    nearest reference populations lead there, and the state says why. Once the file is published a run
    downloads it, and the model is the default again."""
    folder = continental_says(_sample(tmp_path, "person"))
    registered = models.MODELS["european_population"]
    assert registered.artefacts[0].published is None and not artefacts.can_run(registered)
    state = results.sample_state(folder, None)
    assert state.default_population_model == "fine_population"
    assert [m.id for m in state.models if m.default_for_sample] == ["fine_population"]
    assert "Nearest European reference group" in state.default_population_reason
    assert "install-artefact european_population" in state.default_population_reason
    assert {m.id: m.status for m in state.models}["european_population"] == "not_installed"
    published = registered.artefacts[0].model_copy(update={"published": models.published_as(registered.id, "european_population.npz")})
    monkeypatch.setitem(models.MODELS, registered.id, registered.model_copy(update={"artefacts": (published,)}))
    state = results.sample_state(folder, None)
    assert (state.default_population_model, state.default_population_reason) == ("european_population", "")


def test_a_species_without_ancestry_has_no_default_model(tmp_path: Path, cache: Path) -> None:
    state = results.sample_state(_sample(tmp_path, "dog"), "Canis lupus familiaris")
    assert state.species_refusal and state.default_population_model == ""
    assert not any(m.default_for_sample for m in state.models)


def visible_text(html: str) -> str:
    """The text of an HTML fragment that is outside every <details>."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<details.*?</details>", " ", html, flags=re.S)))


def ancestry_section(view: list[dict]) -> str:
    """The report's Ancestry section for a view, cut from the page that holds it: the section's template uses the
    page's own macros (the heading's icon), so it is rendered as a report renders it, never alone."""
    page = report_environment().get_template("longevity_report.html.j2").render(
        report_title="R", report_description="", preview_row_limit=10, user_name="t", sample_name="s",
        longevity=None, other_modules=[], pgx_modules=[], credits=[], module_provenance=[], module_exclusions=[],
        module_display_names={}, umami_script_tag="", ancestry_models=view)
    opening = re.search(r'<section\b[^>]*\bid="ancestry"', page)
    assert opening is not None, "the page has no Ancestry section"
    depth = 0
    for tag in re.finditer(r"<section\b|</section>", page[opening.start():]):
        depth += 1 if tag.group().startswith("<section") else -1
        if depth == 0:
            return page[opening.start():opening.start() + tag.end()]
    raise AssertionError("the Ancestry section is not closed")


def test_the_report_shows_the_default_model_first_with_the_sentence_in_sight_and_details_in_a_fold(
    tmp_path: Path, european_here: models.AncestryModel
) -> None:
    east, far = _sample(tmp_path, "east"), _sample(tmp_path, "far")
    continental_says(east)
    _store(east, "european_population", _european([("eastern_european", 0.98), ("Russian", 0.015)]))
    continental_says(far, "EAS", 0.99)
    one = ancestry_report.ancestry_models_view([("East", east, None)])
    assert [m["id"] for m in one][0] == "european_population"
    assert [m["id"] for m in one][1:] == [m for m in models.MODELS if m != "european_population"]
    assert one[0]["default_people"] == ["East"] and not any(m["default_people"] for m in one[1:])
    answer = one[0]["people"][0]["answer"]
    assert not answer["fine"] and answer["names_group"] and answer["lead"] == "closest"
    assert answer["lead_name"] == "Eastern European (Ukrainian reference)" and answer["closest"] == "Eastern European"
    assert answer["reading"] == models.european_reading("eastern_european", 0.98) and answer["show_list"]
    assert answer["confidence_words"] == "strong"

    html = ancestry_section(one)
    in_sight = visible_text(html)
    assert html.index("Nearest European reference group") < html.index("Continental group")
    assert "Closest reference group: Eastern European (Ukrainian reference) (98 %, a strong placement)" in in_sight
    assert models.EASTERN_EUROPEAN_READING in in_sight and models.SINGLE_GROUP_READING in in_sight
    assert "Shown first: the default reading of populations for this genome." in in_sight
    for model in models.MODELS.values():  # every model's details are on the page, inside its fold
        for text in model.details.model_dump().values():
            assert text not in in_sight and html.count(str(escape(text))) == 1

    # A person whose continental group is not European: nothing leads, the registry's order stands.
    other = ancestry_report.ancestry_models_view([("Far", far, None)])
    assert [m["id"] for m in other] == list(models.MODELS) and not any(m["default_people"] for m in other)
    # Two people: the model that is one person's default leads, and says whose.
    both = ancestry_report.ancestry_models_view([("Far", far, None), ("East", east, None)])
    assert both[0]["id"] == "european_population" and both[0]["default_people"] == ["East"]
    page = ancestry_section(both)
    assert "Shown first: the default reading of populations for East." in visible_text(page)


def test_a_result_that_does_not_lead_with_the_eastern_group_shows_no_sentence_about_it(
    tmp_path: Path, european_here: models.AncestryModel
) -> None:
    south = _sample(tmp_path, "south")
    continental_says(south)
    _store(south, "european_population", _european([("TSI", 0.71), ("eastern_european", 0.11), ("IBS", 0.1)]))
    view = ancestry_report.ancestry_models_view([("South", south, None)])
    html = ancestry_section(view)
    assert "Closest reference group: Tuscan (Italy) (71 %, a fair placement)" in visible_text(html)
    assert models.EUROPEAN_GROUP_READINGS["TSI"] in visible_text(html)  # the Tuscan lead's own sentence, in sight
    assert "Closest to our Eastern European reference" not in html
    assert "Eastern European" in visible_text(html)  # the group is still in the open list, under its short name


# --------------------------------------------------------------------------- the real model on the two public genomes


def public_genomes() -> Optional[tuple[Path, Path]]:
    """The two public genomes' sample folders under data/output/users (or under the folder
    `JUST_DNA_PUBLIC_GENOMES_DIR` names), each with its normalized parquet and facet record; None without them."""
    load_env()
    named = os.environ.get("JUST_DNA_PUBLIC_GENOMES_DIR")
    roots = [Path(named)] if named else sorted(
        (Path(os.environ.get("JUST_DNA_PIPELINES_OUTPUT_DIR", "data/output")) / "users").glob("*"))
    for root in roots:
        pair = (root / "antonkulaga", root / "SIMHIFQTILQ.hard-filtered")
        if all((f / NORMALIZED_PARQUET_NAME).is_file() and (f / restoration.VCF_FACET_NAME).is_file() for f in pair):
            return pair
    return None


@pytest.mark.slow
def test_the_real_model_on_the_two_public_genomes() -> None:
    """Anton Kulaga's public genome (Ukrainian) is Eastern European at about 0.98; Livia Zaharia's (Romanian) is
    not Eastern European and leads with Tuscan (the research run: 0.98; 0.71 Tuscan, 0.11)."""
    load_env()
    genomes = public_genomes()
    model = models.EUROPEAN_POPULATION
    if genomes is None or not artefacts.is_installed(model):
        pytest.skip("needs the two public genomes' normalized parquets and the installed european_population.npz")
    loaded = european.load_model(artefacts.verified_path(model, model.artefacts[0]))
    assert loaded.n_sites == 185_292 and len(loaded.classes) == 11 and loaded.prior_alleles == 60
    assert {models.EUROPEAN_CLASS_LABELS.get(c, c) for c in loaded.classes} == {g.id for g in model.groups}
    answers = []
    for folder in genomes:
        sample = european.read_sample(loaded, folder / NORMALIZED_PARQUET_NAME)
        assert sample.restoration_enabled and sample.sites_read >= compute.european_site_floor(loaded)
        answers.append({models.EUROPEAN_CLASS_LABELS.get(c, c): p for c, p in european.classify(loaded, sample.copies).ranked})
    ukrainian, romanian = answers
    assert max(ukrainian, key=ukrainian.get) == "eastern_european" and ukrainian["eastern_european"] == pytest.approx(0.98, abs=0.03)
    assert max(romanian, key=romanian.get) == "TSI" and romanian["eastern_european"] < 0.3
    listed = european.classify(loaded, european.listed_only_copies(loaded, genomes[0] / NORMALIZED_PARQUET_NAME))
    assert dict(listed.ranked)["Ukrainian"] < ukrainian["eastern_european"] - 0.1  # the wrong reading, on a real file
