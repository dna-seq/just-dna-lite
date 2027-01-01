"""The ancestry routes of the HTTP API (RM23): the models, a sample's and a cohort's stored state, and a run as a job.

Against real files in a temporary installation, as `test_api.py`. The worker's spawn is replaced by recording the
job, and the worker's own function is then run in this process with stand-in runners, so every state a route serves
was written by the code that writes it. What the models themselves compute is `just-dna-pipelines/tests/test_ancestry.py`.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import polars as pl
import pytest
from fastapi.testclient import TestClient
from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.ancestry import artefacts, compute, models, results
from just_dna_pipelines.ancestry.compute import Outcome
from just_dna_pipelines.ancestry.models import Artefact, Published
from just_dna_pipelines.annotation import ancestry_words
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.lite_mcp import ancestry_worker, jobs
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

from just_dna_lite.api.app import create_app

ANCESTRY_ROUTES = {
    ("GET", "/api/ancestry/models"),
    ("GET", "/api/samples/{user}/{sample}/ancestry"),
    ("POST", "/api/samples/{user}/{sample}/ancestry"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/ancestry"),
    ("POST", "/api/users/{user}/cohorts/{cohort_id}/ancestry"),
}
MODEL_IDS = ["superpopulation", "european_population", "fine_population", "gnomad_mixture", "ancient_mixture",
             "neanderthal_share"]
POPULATION_RESULT = {"ranked": [{"label": "EUR", "name": "European", "probability": 0.98}], "broad_group": "EUR",
                     "distance": None, "close_to_panel": None}
MIXTURE_RESULT = {"shares": [{"group": "nfe", "name": "like gnomAD's non-Finnish European group", "share": 1.0,
                              "low": None, "high": None}],
                  "markers": {"called": 10, "restored": 5, "absent": 1}, "reading": models.MIXTURE_READING}
ANCIENT_RESULT = {"shares": [{"group": "farmer", "name": "Early farmers", "share": 0.6, "low": 0.57, "high": 0.63},
                             {"group": "steppe", "name": "Steppe herders", "share": 0.4, "low": 0.37, "high": 0.43},
                             {"group": "whg", "name": "Western hunter-gatherers", "share": 0.0, "low": 0.0, "high": 0.02}],
                  "markers": {"called": 10, "restored": 5, "absent": 1, "hard_region_mask": True},
                  "intervals": True, "fit": "edge", "distance": 0.012, "distance_limit": 0.06,
                  "note": models.ANCIENT_EDGE_NOTE, "reading": models.ANCIENT_READING}
ANCIENT_OUTSIDE = {"fit": "outside", "distance": 0.31, "distance_limit": 0.06, "markers": {"called": 10}}


class Hub:
    """Stands in for `HfFileSystem`: serves the files it was given, records what it was asked for, and can be
    offline. With no files it is a dataset that holds nothing, so no test reaches the network."""

    files: dict[str, bytes] = {}
    asked: list[str] = []
    offline = False

    def __init__(self, token: object = None) -> None:
        pass

    def get(self, rpath: str, lpath: str) -> None:
        Hub.asked.append(rpath)
        if Hub.offline:
            raise httpx.ConnectError("no route to huggingface.co")
        if rpath not in Hub.files:
            raise FileNotFoundError(rpath)
        Path(lpath).write_bytes(Hub.files[rpath])


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation (as in test_api.py) with a cache of its own, so no ancestry file is installed.
    No model's file is published either, unless a test publishes one (`published_fine_model`)."""
    for model in list(models.MODELS.values()):
        monkeypatch.setitem(models.MODELS, model.id, model.model_copy(update={
            "artefacts": tuple(a.model_copy(update={"published": None}) for a in model.artefacts)}))
    monkeypatch.setattr(Hub, "files", {})
    monkeypatch.setattr(Hub, "asked", [])
    monkeypatch.setattr(Hub, "offline", False)
    monkeypatch.setattr(artefacts, "HfFileSystem", Hub)
    monkeypatch.setattr(artefacts, "get_token", lambda: None)
    for name, folder in (
        ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
        ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
        ("JUST_DNA_PIPELINES_INPUT_DIR", "input"),
        ("JUST_DNA_PIPELINES_CACHE_DIR", "cache"),
        ("DAGSTER_HOME", "dagster"),
    ):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setattr(jobs, "create_ancestry_job", jobs.new_ancestry_job)  # record the job; no process is spawned
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


@pytest.fixture
def mixture_installed(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The mixture's file is on this machine (a stand-in registered with its own hash); the fine model's is not."""
    table = home / "table.parquet"
    table.write_bytes(b"stand-in marker table")
    artefact = Artefact(filename="gnomad_aims.parquet", size_bytes=table.stat().st_size,
                        sha256=artefacts.sha256_of(table), description="test")
    model = models.GNOMAD_MIXTURE.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    artefacts.install_artefact(model, table)


class Runners:
    """Stand-ins for the three models: they record whom they were asked about and can be told to fail."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[tuple[str, str, bool]] = []
        self.failing: set[str] = set()
        self.unassessable: set[str] = set()
        self.outside: set[str] = set()
        monkeypatch.setattr(compute, "RUNNERS", {model_id: self._runner(model_id) for model_id in MODEL_IDS})

    def _runner(self, model_id: str) -> compute.Runner:
        def run(sample_dir: Path, intervals: bool) -> Outcome:
            self.asked.append((sample_dir.name, model_id, intervals))
            if sample_dir.name in self.failing:
                raise RuntimeError(f"the file of {sample_dir.name} could not be read")
            if sample_dir.name in self.unassessable:
                return Outcome("not_assessed", "too few sites")
            if model_id == "gnomad_mixture":
                return Outcome("computed", result={**MIXTURE_RESULT, "intervals": intervals})
            if model_id == "ancient_mixture":
                if sample_dir.name in self.outside:
                    return Outcome("not_assessed", models.ANCIENT_OUTSIDE_REASON, ANCIENT_OUTSIDE)
                return Outcome("computed", result=ANCIENT_RESULT)
            return Outcome("computed", result=POPULATION_RESULT)
        return run


@pytest.fixture
def runners(monkeypatch: pytest.MonkeyPatch) -> Runners:
    return Runners(monkeypatch)


def add_sample(home: Path, user: str, sample: str, prepared: bool = True) -> Path:
    """A listed sample; `prepared` gives it a normalized parquet on GRCh38."""
    vcf = home / "input" / user / f"{sample}.vcf"
    vcf.parent.mkdir(parents=True, exist_ok=True)
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    folder = home / "output" / user / sample
    folder.mkdir(parents=True, exist_ok=True)
    if prepared:
        pl.DataFrame({"chrom": ["1"], "start": [len(sample)]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
            folder / NORMALIZED_PARQUET_NAME)
        (folder / VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38"}), encoding="utf-8")
    return folder


def set_species(client: TestClient, sample_id: str, text: str) -> None:
    assert client.patch(f"/api/samples/{sample_id}/details", json={"species": text}).status_code == 200


def job_ids(home: Path) -> list[str]:
    folder = home / "interim" / "lite_mcp" / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def states(body: dict) -> dict[str, str]:
    return {m["id"]: m["status"] for m in body["models"]}


# --- the surface -------------------------------------------------------------------------------


def test_the_ancestry_routes_are_in_the_schema(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    routes = {(method.upper(), path) for path, item in schema["paths"].items() for method in item}
    assert ANCESTRY_ROUTES <= routes
    assert {path for _, path in routes if "ancestry" in path} == {path for _, path in ANCESTRY_ROUTES}


def test_the_models_are_listed_with_their_groups_caveats_and_whether_they_are_installed(
        client: TestClient, mixture_installed: None) -> None:
    listed = client.get("/api/ancestry/models")
    assert listed.status_code == 200, listed.text
    listed = listed.json()
    assert [m["id"] for m in listed] == MODEL_IDS
    for entry in listed:
        registered = models.MODELS[entry["id"]]
        assert {"id", "title", "description", "kind", "groups", "caveats", "installed", "reference"} <= set(entry)
        assert set(entry["reference"]) == {"name", "licence", "source"}
        assert entry["groups"] == [{"id": g.id, "name": g.name, "short_name": g.short_name, "region": g.region,
                                    "lat": g.lat, "lon": g.lon} for g in registered.groups] and entry["groups"]
        assert all(g["short_name"] and len(g["short_name"]) <= models.MAX_SHORT_NAME_CHARS for g in entry["groups"])
        assert entry["caveats"] == list(registered.caveats) and all(entry["caveats"])
        assert entry["headline"] == registered.headline and entry["requires"] == list(registered.requires)
        # The tab says what the HTML report says of a model, from the one place both read.
        assert entry["plain"] == list(ancestry_words.PLAIN[entry["id"]]) and entry["plain"]
        assert [tuple(t.values()) for t in entry["tested"]] == list(ancestry_words.TESTED[entry["id"]])
        assert entry["downloadable"] is False  # nothing is published in this installation
        assert (entry["title"], entry["description"], entry["kind"]) == (registered.title, registered.description, registered.kind)
    by_id = {m["id"]: m for m in listed}
    assert {i: m["installed"] for i, m in by_id.items()} == {
        "superpopulation": True, "european_population": False, "fine_population": False, "gnomad_mixture": True,
        "ancient_mixture": False, "neanderthal_share": False}
    assert {i: m["kind"] for i, m in by_id.items()} == {
        "superpopulation": "population", "european_population": "population", "fine_population": "population",
        "gnomad_mixture": "mixture", "ancient_mixture": "mixture", "neanderthal_share": "share"}
    # The sentence a mixture may not be shown without is served with the model.
    assert models.MIXTURE_READING in by_id["gnomad_mixture"]["caveats"]
    assert all(g["name"].startswith("like gnomAD's") for g in by_id["gnomad_mixture"]["groups"])


# --- one sample --------------------------------------------------------------------------------


def test_a_sample_s_state_goes_from_not_computed_to_computed_to_stale(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    folder = add_sample(home, "alice", "s1")
    url = "/api/samples/alice/s1/ancestry"
    before = client.get(url)
    assert before.status_code == 200, before.text
    before = before.json()
    assert before["species_refusal"] == ""
    assert states(before) == {"superpopulation": "not_computed", "european_population": "not_installed",
                              "fine_population": "not_installed", "gnomad_mixture": "not_computed",
                              "ancient_mixture": "not_installed", "neanderthal_share": "not_installed"}
    assert all(set(m) == {"id", "status", "reason", "computed_at", "stale", "stale_reason", "downloadable",
                          "default_for_sample", "result"} for m in before["models"])
    # No continental call is stored yet, so the default population model is the one for every continent.
    assert before["default_population_model"] == "fine_population"
    assert [m["id"] for m in before["models"] if m["default_for_sample"]] == ["fine_population"]
    assert not any(m["downloadable"] for m in before["models"])
    assert all(m["result"] is None and m["computed_at"] is None and m["stale"] is False for m in before["models"])
    not_installed = {m["id"]: m["reason"] for m in before["models"]}["fine_population"]
    assert "not installed on this machine" in not_installed and "fine_population.npz" in not_installed
    assert runners.asked == []  # reading computes nothing

    started = client.post(url, json={"models": ["gnomad_mixture", "superpopulation"], "intervals": True})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "ancestry" and started.headers["Location"] == f"/api/jobs/{job['job_id']}"
    assert [(s["sample_id"], s["status"]) for s in job["samples"]] == [("alice/s1", "queued")]
    record = jobs.read_job(job["job_id"])
    assert record.ancestry.model_ids == ["superpopulation", "gnomad_mixture"]  # the registry's order
    assert record.ancestry.intervals is True and [Path(d) for d in record.ancestry.sample_dirs] == [folder]
    assert client.get(f"/api/jobs/{job['job_id']}").json()["status"] == "queued"
    assert states(client.get(url).json())["gnomad_mixture"] == "not_computed"  # nothing ran in the API's process

    done = ancestry_worker.run_ancestry(jobs.job_dir(record.job_id))
    assert done.status == "succeeded" and [(s.status, s.error) for s in done.samples] == [("succeeded", None)]
    assert runners.asked == [("s1", "superpopulation", True), ("s1", "gnomad_mixture", True)]
    assert client.get(f"/api/jobs/{job['job_id']}").json()["status"] == "succeeded"

    after = {m["id"]: m for m in client.get(url).json()["models"]}
    assert {i: m["status"] for i, m in after.items()} == {
        "superpopulation": "computed", "european_population": "not_installed", "fine_population": "not_installed",
        "gnomad_mixture": "computed", "ancient_mixture": "not_installed", "neanderthal_share": "not_installed"}
    assert after["superpopulation"]["result"] == POPULATION_RESULT
    assert after["gnomad_mixture"]["result"] == {**MIXTURE_RESULT, "intervals": True}
    assert after["gnomad_mixture"]["result"]["reading"] == models.MIXTURE_READING
    assert after["gnomad_mixture"]["computed_at"] and not after["gnomad_mixture"]["stale"]

    # The normalized file is written again: what is stored is still shown, marked stale.
    pl.DataFrame({"chrom": ["1", "2"], "start": [1, 2]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        folder / NORMALIZED_PARQUET_NAME)
    stale = {m["id"]: m for m in client.get(url).json()["models"]}
    assert (stale["gnomad_mixture"]["status"], stale["gnomad_mixture"]["stale"]) == ("computed", True)
    assert stale["gnomad_mixture"]["stale_reason"] == "file" and stale["fine_population"]["stale_reason"] == ""
    assert stale["gnomad_mixture"]["result"] == after["gnomad_mixture"]["result"]
    assert stale["fine_population"]["stale"] is False


def test_a_run_without_named_models_runs_the_installed_ones(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    add_sample(home, "alice", "s1")
    started = client.post("/api/samples/alice/s1/ancestry", json={})
    assert started.status_code == 202, started.text
    record = jobs.read_job(started.json()["job_id"])
    assert record.ancestry.model_ids == ["superpopulation", "gnomad_mixture"] and record.ancestry.intervals is False


def test_a_run_that_cannot_start_says_why_and_records_no_job(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    add_sample(home, "alice", "s1")
    add_sample(home, "alice", "raw", prepared=False)
    url = "/api/samples/alice/s1/ancestry"
    unknown = client.post(url, json={"models": ["superpopulation", "nonsense"], "intervals": False})
    assert unknown.status_code == 400 and "nonsense" in unknown.json()["detail"]
    assert "superpopulation, european_population, fine_population, gnomad_mixture" in unknown.json()["detail"]
    missing = client.post(url, json={"models": ["fine_population"]})
    assert missing.status_code == 400 and "install-artefact fine_population" in missing.json()["detail"]
    assert client.post("/api/samples/alice/absent/ancestry", json={}).status_code == 404
    assert client.get("/api/samples/alice/absent/ancestry").status_code == 404
    assert client.post(url, json={"models": "superpopulation"}).status_code == 422
    assert job_ids(home) == []
    assert runners.asked == []
    # A sample whose file nothing has read yet reads as not computed, saying so.
    raw = {m["id"]: m for m in client.get("/api/samples/alice/raw/ancestry").json()["models"]}
    assert (raw["superpopulation"]["status"], raw["superpopulation"]["reason"]) == ("not_computed", results.NOT_PREPARED)


def test_a_sample_of_another_species_answers_200_with_the_refusal_and_runs_nothing(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    folder = add_sample(home, "alice", "rex")
    url = "/api/samples/alice/rex/ancestry"
    done = ancestry_worker.run_ancestry(jobs.job_dir(client.post(url, json={"models": ["superpopulation"]}).json()["job_id"]))
    assert done.status == "succeeded" and states(client.get(url).json())["superpopulation"] == "computed"

    set_species(client, "alice/rex", "Canis lupus familiaris")
    why = species_vocab.capability_refusal("Canis lupus familiaris", "ancestry")
    assert "dog (Canis lupus familiaris)" in why
    shown = client.get(url)
    assert shown.status_code == 200, shown.text
    assert shown.json() == {"species_refusal": why, "default_population_model": "", "default_population_reason": "", "models": [
        {"id": model_id, "status": "not_assessed", "reason": why, "computed_at": None, "stale": False,
         "default_for_sample": False,
         "stale_reason": "", "downloadable": False, "result": None}
        for model_id in MODEL_IDS]}  # nothing of what was stored while it was taken for human
    refused = client.post(url, json={"models": ["superpopulation"]})
    assert refused.status_code == 409 and why in refused.json()["detail"]
    assert (folder / results.ANCESTRY_FILENAME).exists()
    set_species(client, "alice/rex", "Homo sapiens")
    assert client.get(url).json()["species_refusal"] == "" and states(client.get(url).json())["superpopulation"] == "computed"


@pytest.mark.parametrize("url", [
    "/api/samples/..%2Fsecret/s1/ancestry", "/api/samples/alice/.hidden/ancestry",
    "/api/users/.alice/cohorts/c-0123abcd/ancestry",
])
def test_a_path_component_that_is_not_plain_is_refused(client: TestClient, home: Path, url: str) -> None:
    assert client.get(url).status_code in (400, 404)
    assert client.post(url, json={}).status_code in (400, 404)
    assert job_ids(home) == []


# --- a cohort ----------------------------------------------------------------------------------


def test_a_cohort_shows_every_member_in_order_and_one_job_runs_them_each_on_its_own(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    members = ["alice/anna", "alice/rex", "alice/raw", "alice/bad", "alice/ben"]
    for member in members:
        add_sample(home, *member.split("/"), prepared=member != "alice/raw")
    set_species(client, "alice/rex", "Canis lupus familiaris")
    why = species_vocab.capability_refusal("Canis lupus familiaris", "ancestry")
    runners.failing.add("bad")
    cohort = client.post("/api/users/alice/cohorts", json={"members": members}).json()["cohort_id"]
    url = f"/api/users/alice/cohorts/{cohort}/ancestry"

    before = client.get(url)
    assert before.status_code == 200, before.text
    before = before.json()
    assert before["cohort_id"] == cohort and [m["sample_id"] for m in before["members"]] == members
    for member in before["members"]:  # each member is the sample route's own answer
        alone = client.get(f"/api/samples/{member['sample_id']}/ancestry").json()
        assert {k: v for k, v in member.items() if k != "sample_id"} == alone
    by_member = {m["sample_id"]: m for m in before["members"]}
    assert by_member["alice/rex"]["species_refusal"] == why and set(states(by_member["alice/rex"]).values()) == {"not_assessed"}
    assert by_member["alice/raw"]["models"][0]["reason"] == results.NOT_PREPARED

    started = client.post(url, json={"models": ["superpopulation", "gnomad_mixture"], "intervals": False})
    assert started.status_code == 202, started.text
    assert started.json()["kind"] == "ancestry"
    assert [(s["sample_id"], s["status"], s["error"]) for s in started.json()["samples"]] == [
        ("alice/anna", "queued", None), ("alice/rex", "skipped", why), ("alice/raw", "queued", None),
        ("alice/bad", "queued", None), ("alice/ben", "queued", None)]
    record = jobs.read_job(started.json()["job_id"])
    assert [Path(d).name for d in record.ancestry.sample_dirs] == ["anna", "raw", "bad", "ben"]
    assert record.ancestry.species == [None] * 4 and len(record.ancestry.declared_builds) == 4

    done = ancestry_worker.run_ancestry(jobs.job_dir(record.job_id))
    assert done.status == "partial"
    assert [(s.sample_id, s.status) for s in done.samples] == [
        ("alice/anna", "succeeded"), ("alice/rex", "skipped"), ("alice/raw", "failed"), ("alice/bad", "failed"),
        ("alice/ben", "succeeded")]
    errors = {s.sample_id: s.error for s in done.samples}
    assert errors["alice/bad"] == "RuntimeError: the file of bad could not be read"
    assert errors["alice/raw"].startswith("Its file could not be read: ")      # a VCF with no sample in it, tried first
    assert [name for name, _, _ in runners.asked] == ["anna", "anna", "bad", "ben", "ben"]  # one failure stops nobody else

    # Run again (`lite_mcp.rerun`) asks the same models of the same people, though the cohort has changed since; who
    # can be run is judged anew.
    add_sample(home, "alice", "raw")
    assert client.patch(f"/api/users/alice/cohorts/{cohort}", json={"members": members[:2]}).status_code == 200
    again = client.post(f"/api/jobs/{record.job_id}/again", json={})
    assert again.status_code == 202, again.text
    second = jobs.read_job(again.json()["job_id"])
    assert (second.kind, second.ancestry.model_ids, second.ancestry.intervals) == (
        "ancestry", record.ancestry.model_ids, record.ancestry.intervals)
    assert [(s.sample_id, s.status) for s in second.samples] == [
        (m, "skipped" if m == "alice/rex" else "queued") for m in members]
    assert client.patch(f"/api/users/alice/cohorts/{cohort}", json={"members": members}).status_code == 200
    (home / "output" / "alice" / "raw" / NORMALIZED_PARQUET_NAME).unlink()

    after = {m["sample_id"]: states(m) for m in client.get(url).json()["members"]}
    computed = {"superpopulation": "computed", "european_population": "not_installed", "fine_population": "not_installed",
                "gnomad_mixture": "computed", "ancient_mixture": "not_installed", "neanderthal_share": "not_installed"}
    assert after["alice/anna"] == computed == after["alice/ben"]
    assert after["alice/bad"]["superpopulation"] == "not_computed" and set(after["alice/rex"].values()) == {"not_assessed"}
    assert not (home / "output" / "alice" / "rex" / results.ANCESTRY_FILENAME).exists()

    # A second job computes nothing again for the members already done.
    runners.asked.clear()
    again = ancestry_worker.run_ancestry(jobs.job_dir(client.post(url, json={"models": ["superpopulation"]}).json()["job_id"]))
    assert [name for name, _, _ in runners.asked] == ["bad"] and again.status == "partial"


def test_a_model_that_gives_no_answer_makes_the_job_partial_and_names_its_reason(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    add_sample(home, "alice", "thin")
    runners.unassessable.add("thin")
    url = "/api/samples/alice/thin/ancestry"
    done = ancestry_worker.run_ancestry(jobs.job_dir(client.post(url, json={"models": ["gnomad_mixture"]}).json()["job_id"]))
    assert done.status == "partial"
    assert [(s.status, s.error) for s in done.samples] == [("succeeded", "not assessed: gnomad_mixture (too few sites)")]
    shown = {m["id"]: m for m in client.get(url).json()["models"]}["gnomad_mixture"]
    assert (shown["status"], shown["reason"], shown["result"]) == ("not_assessed", "too few sites", None)


def test_the_ancient_mixture_is_listed_and_a_sample_shows_each_of_its_states(
        client: TestClient, home: Path, runners: Runners, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing in the routes or the worker names a model: the fourth one is served from the registry. Its
    states for a sample: not installed, not computed, computed with its fit, and outside the model, where the
    reason and the fit are served and no shares are."""
    listed = {m["id"]: m for m in client.get("/api/ancestry/models").json()}["ancient_mixture"]
    assert (listed["kind"], listed["installed"]) == ("mixture", False)
    assert [g["id"] for g in listed["groups"]] == ["whg", "farmer", "steppe"]
    assert listed["caveats"][0] == models.ANCIENT_READING and "CC0" in listed["reference"]["licence"]
    assert [a["filename"] for a in listed["artefacts"]] == ["ancient_panel.parquet"]

    add_sample(home, "alice", "near")
    add_sample(home, "alice", "far")
    near, far = "/api/samples/alice/near/ancestry", "/api/samples/alice/far/ancestry"
    shown = {m["id"]: m for m in client.get(near).json()["models"]}["ancient_mixture"]
    assert shown["status"] == "not_installed" and "ancient_panel.parquet" in shown["reason"]
    refused = client.post(near, json={"models": ["ancient_mixture"]})
    assert refused.status_code == 400 and "install-artefact ancient_mixture" in refused.json()["detail"]

    panel = home / "panel.parquet"
    panel.write_bytes(b"stand-in panel")
    artefact = Artefact(filename="ancient_panel.parquet", size_bytes=panel.stat().st_size,
                        sha256=artefacts.sha256_of(panel), description="test")
    model = models.ANCIENT_MIXTURE.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    artefacts.install_artefact(model, panel)
    assert {m["id"]: m for m in client.get("/api/ancestry/models").json()}["ancient_mixture"]["installed"] is True
    assert states(client.get(near).json())["ancient_mixture"] == "not_computed"

    done = ancestry_worker.run_ancestry(jobs.job_dir(client.post(near, json={"models": ["ancient_mixture"]}).json()["job_id"]))
    assert done.status == "succeeded" and runners.asked == [("near", "ancient_mixture", False)]
    shown = {m["id"]: m for m in client.get(near).json()["models"]}["ancient_mixture"]
    assert (shown["status"], shown["reason"], shown["stale"]) == ("computed", "", False)
    assert shown["result"] == ANCIENT_RESULT and shown["result"]["fit"] == "edge"

    runners.outside.add("far")
    done = ancestry_worker.run_ancestry(jobs.job_dir(client.post(far, json={}).json()["job_id"]))
    assert done.status == "partial"  # a model that gave no answer
    assert done.samples[0].error == f"not assessed: ancient_mixture ({models.ANCIENT_OUTSIDE_REASON})"
    shown = {m["id"]: m for m in client.get(far).json()["models"]}
    assert shown["superpopulation"]["status"] == "computed"
    assert (shown["ancient_mixture"]["status"], shown["ancient_mixture"]["reason"]) == (
        "not_assessed", models.ANCIENT_OUTSIDE_REASON)
    assert shown["ancient_mixture"]["result"] == ANCIENT_OUTSIDE and "shares" not in shown["ancient_mixture"]["result"]


# --- a published model that is not on this machine yet ------------------------------------------

FINE_BYTES = b"stand-in for the published model file"
FINE_REMOTE = "datasets/test-org/ancestry-test@0123abcd/fine_population/fine_population.npz"


@pytest.fixture
def published_fine_model(home: Path, monkeypatch: pytest.MonkeyPatch) -> models.AncestryModel:
    """The fine model's file is published (the hub serves it) and is not on this machine."""
    artefact = Artefact(
        filename="fine_population.npz", size_bytes=len(FINE_BYTES), sha256=hashlib.sha256(FINE_BYTES).hexdigest(),
        description="test",
        published=Published(repo_id="test-org/ancestry-test", revision="0123abcd", path="fine_population/fine_population.npz"))
    model = models.FINE_POPULATION.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    monkeypatch.setattr(Hub, "files", {FINE_REMOTE: FINE_BYTES})
    return model


def test_a_published_model_can_be_run_before_its_file_is_here_and_the_worker_downloads_it(
        client: TestClient, home: Path, published_fine_model: models.AncestryModel, runners: Runners) -> None:
    """The listing and the sample's state say the file is downloaded on the first run, so a UI can offer it;
    the API's process downloads nothing; the worker does, checks the file and then runs the model."""
    add_sample(home, "alice", "s1")
    url = "/api/samples/alice/s1/ancestry"
    listed = {m["id"]: m for m in client.get("/api/ancestry/models").json()}
    assert {i: (m["installed"], m["downloadable"]) for i, m in listed.items()} == {
        "superpopulation": (True, False), "european_population": (False, False), "fine_population": (False, True),
        "gnomad_mixture": (False, False), "ancient_mixture": (False, False), "neanderthal_share": (False, False)}
    shown = {m["id"]: m for m in client.get(url).json()["models"]}
    assert (shown["fine_population"]["status"], shown["fine_population"]["downloadable"]) == ("not_installed", True)
    assert "is downloaded on its first run" in shown["fine_population"]["reason"]
    assert "pipelines ancestry fetch fine_population" in shown["fine_population"]["reason"]
    assert (shown["ancient_mixture"]["status"], shown["ancient_mixture"]["downloadable"]) == ("not_installed", False)
    assert "install-artefact ancient_mixture" in shown["ancient_mixture"]["reason"]

    # No model named: every model that is installed or downloaded by the run; one that is neither is still refused.
    everything = jobs.read_job(client.post(url, json={}).json()["job_id"])
    assert everything.ancestry.model_ids == ["superpopulation", "fine_population"]
    assert client.post(url, json={"models": ["ancient_mixture"]}).status_code == 400
    started = client.post(url, json={"models": ["fine_population"]})
    assert started.status_code == 202, started.text
    target = home / "cache" / "ancestry" / "fine_population" / "fine_population.npz"
    assert Hub.asked == [] and not target.exists()  # nothing was downloaded in the API's process

    done = ancestry_worker.run_ancestry(jobs.job_dir(started.json()["job_id"]))
    assert done.status == "succeeded", done.samples[0].error
    assert Hub.asked == [FINE_REMOTE] and target.read_bytes() == FINE_BYTES
    assert runners.asked == [("s1", "fine_population", False)]
    after = {m["id"]: m for m in client.get(url).json()["models"]}["fine_population"]
    assert (after["status"], after["downloadable"]) == ("computed", False)
    listed = {m["id"]: m for m in client.get("/api/ancestry/models").json()}["fine_population"]
    assert (listed["installed"], listed["downloadable"]) == (True, False)
    ancestry_worker.run_ancestry(jobs.job_dir(everything.job_id))
    assert Hub.asked == [FINE_REMOTE]  # the file is here: it is not asked for again


@pytest.mark.parametrize(("offline", "served", "said"), [
    (True, FINE_BYTES, "could not be downloaded"),
    (False, FINE_BYTES[::-1], "is not the file fine_population was registered with"),  # same size, other bytes
])
def test_a_download_that_fails_leaves_the_model_unanswered_with_the_reason_and_the_others_go_on(
        client: TestClient, home: Path, published_fine_model: models.AncestryModel, runners: Runners,
        monkeypatch: pytest.MonkeyPatch, offline: bool, served: bytes, said: str) -> None:
    monkeypatch.setattr(Hub, "offline", offline)
    monkeypatch.setattr(Hub, "files", {FINE_REMOTE: served})
    add_sample(home, "alice", "s1")
    url = "/api/samples/alice/s1/ancestry"
    done = ancestry_worker.run_ancestry(jobs.job_dir(client.post(url, json={}).json()["job_id"]))
    assert done.status == "partial"
    assert done.samples[0].error.startswith("not assessed: fine_population (") and said in done.samples[0].error
    assert runners.asked == [("s1", "superpopulation", False)]  # the model without its file was not run
    folder = home / "cache" / "ancestry" / "fine_population"
    assert not folder.exists() or list(folder.iterdir()) == []  # no file, and no partial one
    shown = {m["id"]: m for m in client.get(url).json()["models"]}
    assert shown["superpopulation"]["status"] == "computed"
    # Nothing is stored for it: it is still offered, and the next run tries the download again.
    assert (shown["fine_population"]["status"], shown["fine_population"]["downloadable"]) == ("not_installed", True)


def test_a_cohort_with_nobody_to_run_starts_no_job(client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    add_sample(home, "alice", "rex")
    add_sample(home, "alice", "raw", prepared=False)
    set_species(client, "alice/rex", "Canis lupus familiaris")
    dogs = client.post("/api/users/alice/cohorts", json={"members": ["alice/rex"]}).json()["cohort_id"]
    assert client.post(f"/api/users/alice/cohorts/{dogs}/ancestry", json={}).status_code == 409
    unready = client.post("/api/users/alice/cohorts", json={"members": ["alice/raw"]}).json()["cohort_id"]
    (home / "input" / "alice" / "raw.vcf").unlink()                      # listed in the cohort, its file gone
    refused = client.post(f"/api/users/alice/cohorts/{unready}/ancestry", json={})
    assert refused.status_code == 400 and "alice/raw" in refused.json()["detail"]
    assert client.get("/api/users/alice/cohorts/c-00000000/ancestry").status_code == 404
    assert client.post("/api/users/alice/cohorts/c-00000000/ancestry", json={}).status_code == 404
    assert client.post("/api/users/alice/cohorts/not-an-id/ancestry", json={}).status_code == 404
    assert runners.asked == []


# --- the public demo ---------------------------------------------------------------------------


def test_the_public_demo_reads_the_public_user_s_ancestry_and_runs_nothing(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners, monkeypatch: pytest.MonkeyPatch) -> None:
    add_sample(home, "public", "open")
    add_sample(home, "alice", "s1")
    job = client.post("/api/samples/public/open/ancestry", json={"models": ["superpopulation"]}).json()["job_id"]
    ancestry_worker.run_ancestry(jobs.job_dir(job))
    cohort = client.post("/api/users/public/cohorts", json={"members": ["public/open"]}).json()["cohort_id"]
    jobs_before = job_ids(home)

    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    assert client.get("/api/ancestry/models").status_code == 200
    shown = client.get("/api/samples/public/open/ancestry")
    assert shown.status_code == 200 and states(shown.json())["superpopulation"] == "computed"
    assert client.get(f"/api/users/public/cohorts/{cohort}/ancestry").json()["members"][0]["sample_id"] == "public/open"
    for method, url in (("POST", "/api/samples/public/open/ancestry"), ("POST", f"/api/users/public/cohorts/{cohort}/ancestry"),
                        ("GET", "/api/samples/alice/s1/ancestry"), ("GET", "/api/users/alice/cohorts/c-0123abcd/ancestry")):
        refused = client.request(method, url, json={} if method == "POST" else None)
        assert refused.status_code == 403, (method, url, refused.text)
        assert "turned off on this public demo" in refused.json()["detail"]
    assert job_ids(home) == jobs_before
    assert [name for name, _, _ in runners.asked] == ["open"]


# --- the worker --------------------------------------------------------------------------------


def test_the_worker_refuses_a_job_of_another_kind_and_honours_a_cancel(
        client: TestClient, home: Path, mixture_installed: None, runners: Runners) -> None:
    add_sample(home, "alice", "s1")
    add_sample(home, "alice", "s2")
    other = jobs.new_prs_job(["alice/s1"], jobs.PrsRequest(user="alice", pgs_ids=["PGS000018"], sample_dirs=["x"]))
    with pytest.raises(ValueError, match="is not an ancestry job"):
        ancestry_worker.run_ancestry(jobs.job_dir(other.job_id))
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()["cohort_id"]
    job = client.post(f"/api/users/alice/cohorts/{cohort}/ancestry", json={"models": ["superpopulation"]}).json()["job_id"]
    jobs.cancel_marker(jobs.job_dir(job)).write_text("", encoding="utf-8")
    done = ancestry_worker.run_ancestry(jobs.job_dir(job))
    assert done.status == "canceled" and {s.status for s in done.samples} == {"canceled"} and runners.asked == []


def test_the_worker_runs_as_its_own_process(client: TestClient, home: Path, mixture_installed: None,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """The spawn path itself: a real `python -m ...ancestry_worker`. The child reads the real registry, in which
    the ancient mixture's file is published nowhere and the model it requires, the gnomAD mixture, is published:
    the child is kept off the network (`HF_HUB_OFFLINE`), so that download fails at once, both models end
    without an answer and the child has owned its job.json."""
    monkeypatch.undo()  # the real create_ancestry_job; the environment is set again below
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("JUST_DNA_PIPELINES_CACHE_DIR", "cache"),
                         ("DAGSTER_HOME", "dagster")):
        monkeypatch.setenv(name, str(home / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    record = jobs.create_ancestry_job(["alice/s1"], jobs.AncestryRequest(
        user="alice", model_ids=["ancient_mixture"], sample_dirs=[str(add_sample(home, "alice", "s1"))],
        species=[None], declared_builds=[None]))
    assert record.pid
    current = record
    for _ in range(900):  # three minutes at most: the child imports the whole pipeline library
        current = jobs.reconcile(jobs.read_job(record.job_id))
        if current.status not in jobs.ACTIVE:
            break
        time.sleep(0.2)
    assert current.status == "partial", Path(current.log_path).read_text()
    # The model it requires could not be downloaded, and its own panel is not in this cache: both are said.
    error = current.samples[0].error
    assert error.startswith("not assessed: gnomad_mixture (") and "could not be downloaded" in error
    assert "ancient_mixture (" in error and "install-artefact ancient_mixture" in error
    # Nothing came from the network: the stand-in this test installed is still what lies in the cache.
    assert (home / "cache" / "ancestry" / "gnomad_mixture" / "gnomad_aims.parquet").read_bytes() == b"stand-in marker table"
