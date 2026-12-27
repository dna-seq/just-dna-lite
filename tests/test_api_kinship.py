"""The relatedness routes of the HTTP API and the family labels in a sample's details.

Against real files in a temporary installation, as `test_api.py`: a simulated trio and a stranger, each written as
normalization leaves a sample. The worker's spawn is replaced by recording the job, and the worker's own function is
then run in this process, so every pair a route serves was written by the code that writes it. The estimator itself
is `just-dna-pipelines/tests/test_kinship.py`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.exceptions import ToolError
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME, VCF_FACET_NAME
from just_dna_pipelines.family import AGREEMENT_LABELS, FAMILY_ROLE_LABELS, RELATION_WORDS, parse_pedigree
from just_dna_pipelines import kinship
from just_dna_pipelines.annotation import restoration
from just_dna_pipelines.kinship import NORMALIZED_PARQUET_NAME, pair_cache_path
from just_dna_pipelines.lite_mcp import jobs, kinship_ops, kinship_worker, server

from just_dna_lite.api.app import create_app

KINSHIP_ROUTES = {
    ("GET", "/api/kinship/vocabulary"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/kinship"),
    ("POST", "/api/users/{user}/cohorts/{cohort_id}/kinship"),
}
PAIR_FIELDS = {"a", "b", "status", "reason", "estimated_relation", "estimated_relation_words", "kinship", "ibs0",
               "sites", "expected_relation", "expected_relation_words", "expected_from", "agreement",
               "agreement_words", "region", "lower_bound", "notes", "computed_at"}
SITES = 12_000
BASES = np.array(["A", "C", "G", "T"])


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation (as in test_api.py); a kinship job is recorded, never spawned."""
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
    monkeypatch.setattr(jobs, "create_kinship_job", jobs.new_kinship_job)
    # The simulated files are whole genomes at their own scale, read as an installation that has fetched the
    # hard-region mask reads them (the mask here holds no site; nothing is fetched).
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 2_000)
    no_hard_regions = pl.DataFrame({"chrom": [str(c) for c in range(1, 23)], "region_start": [-10] * 22,
                                    "region_end": [-5] * 22},
                                   schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
    monkeypatch.setattr(kinship, "load_hard_regions", lambda: (no_hard_regions, "none"))
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


class People:
    """A father, a mother, their child and a stranger, drawn once from one seed; the child takes one haplotype
    of each parent (no crossover: a parent and child share an allele everywhere either way)."""

    def __init__(self) -> None:
        rng = np.random.default_rng(7)
        self.chrom = np.sort(rng.integers(1, 23, size=SITES))
        self.start = np.arange(1, SITES + 1, dtype=np.uint32) * 1_000
        ref = rng.integers(0, 4, size=SITES)
        self.ref, self.alt = BASES[ref], BASES[(ref + rng.integers(1, 4, size=SITES)) % 4]
        frequency = np.clip(rng.beta(0.6, 1.6, size=SITES), 0.02, 0.98)
        draw = lambda: (rng.random((2, SITES)) < frequency).astype(np.int8)  # noqa: E731
        self.dosage = {"father": draw(), "mother": draw(), "stranger": draw()}
        self.dosage["child"] = np.stack([self.dosage["father"][0], self.dosage["mother"][1]])

    def write(self, folder: Path, who: str) -> None:
        dosage = self.dosage[who].sum(axis=0)
        called = dosage > 0
        folder.mkdir(parents=True, exist_ok=True)
        pl.DataFrame({"chrom": self.chrom[called].astype(str), "start": self.start[called], "ref": self.ref[called],
                      "alt": self.alt[called], "GT": np.array(["0/0", "0/1", "1/1"])[dosage[called]],
                      "DP": np.full(int(called.sum()), 30, dtype=np.int32)},
                     ).write_parquet(folder / NORMALIZED_PARQUET_NAME)
        pl.DataFrame({"chrom": [], "start": []}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
            folder / FILTERED_OUT_SITES_NAME)
        (folder / VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38"}), encoding="utf-8")


PEOPLE = People()


def add_sample(home: Path, user: str, sample: str, who: str | None) -> Path:
    """A listed sample; with `who`, prepared as that simulated person's file."""
    vcf = home / "input" / user / f"{sample}.vcf"
    vcf.parent.mkdir(parents=True, exist_ok=True)
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    folder = home / "output" / user / sample
    folder.mkdir(parents=True, exist_ok=True)
    if who:
        PEOPLE.write(folder, who)
    return folder


def trio_cohort(client: TestClient, home: Path, child_is: str = "child") -> tuple[str, str]:
    """Dad, Mum and Kid in a cohort; Kid's file is the child's, or whoever `child_is` names."""
    for sample, who in (("dad", "father"), ("mum", "mother"), ("kid", child_is)):
        add_sample(home, "alice", sample, who)
    created = client.post("/api/users/alice/cohorts",
                          json={"name": "Trio", "members": ["alice/dad", "alice/mum", "alice/kid"]})
    assert created.status_code == 201, created.text
    cohort_id = created.json()["cohort_id"]
    return cohort_id, f"/api/users/alice/cohorts/{cohort_id}/kinship"


def label_trio(client: TestClient) -> None:
    for sample, body in (("dad", {"family_id": "F1", "family_role": "father"}),
                         ("mum", {"family_id": "F1", "family_role": "mother"}),
                         ("kid", {"family_id": "F1", "family_role": "child", "father": "alice/dad",
                                  "mother": "alice/mum"})):
        assert client.patch(f"/api/samples/alice/{sample}/details", json=body).status_code == 200


def run(client: TestClient, url: str, body: dict | None = None) -> jobs.JobRecord:
    started = client.post(url, json=body) if body is not None else client.post(url)
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "kinship" and started.headers["Location"] == f"/api/jobs/{job['job_id']}"
    return kinship_worker.run_kinship(jobs.job_dir(job["job_id"]))


# --- the surface and the labels -------------------------------------------------------------------------------


def test_the_kinship_routes_are_in_the_schema_and_the_vocabulary_is_served(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    routes = {(method.upper(), path) for path, item in schema["paths"].items() for method in item}
    assert KINSHIP_ROUTES <= routes
    assert {path for _, path in routes if "kinship" in path} == {path for _, path in KINSHIP_ROUTES}
    assert set(schema["components"]["schemas"]["LabelledPair"]["properties"]) == PAIR_FIELDS
    words = client.get("/api/kinship/vocabulary").json()
    assert {c["id"]: c["label"] for c in words["family_roles"]} == FAMILY_ROLE_LABELS
    assert {c["id"]: c["label"] for c in words["relations"]} == RELATION_WORDS
    assert {c["id"]: c["label"] for c in words["agreements"]} == AGREEMENT_LABELS
    assert {"father", "mother", "child", "sibling", "grandparent", "other_relative", "unrelated", "unknown"} == set(
        FAMILY_ROLE_LABELS)


def test_family_labels_round_trip_through_a_samples_details(client: TestClient, home: Path) -> None:
    for user, sample in (("alice", "kid"), ("alice", "dad"), ("bob", "mum")):
        add_sample(home, user, sample, None)
    url = "/api/samples/alice/kid/details"
    before = client.get(url).json()
    family = {"family_id", "family_role", "family_note", "father", "mother"}
    assert family <= set(before) and all(before[key] == "" for key in family)   # a record from before the labels

    labels = {"family_id": " Smiths ", "family_role": "child", "family_note": "the younger one",
              "father": "alice/dad", "mother": "bob/mum"}
    saved = client.patch(url, json={**labels, "sex": "Female"}).json()
    assert {key: saved[key] for key in family} == {**labels, "family_id": "Smiths"} and saved["sex"] == "Female"
    assert client.get(url).json() == saved
    # What a change leaves out stays; an empty string takes a label away.
    partly = client.patch(url, json={"family_role": "sibling", "mother": ""}).json()
    assert (partly["family_role"], partly["mother"], partly["father"], partly["family_id"], partly["sex"]) == (
        "sibling", "", "alice/dad", "Smiths", "Female")
    # A role outside the vocabulary and a link that is no sample id are refused, and nothing is saved.
    for bad in ({"family_role": "godfather"}, {"father": "dad"}, {"mother": "alice/mum/extra"},
                {"family_id": "x" * 201}):
        assert client.patch(url, json=bad).status_code == 422, bad
    assert client.get(url).json() == partly


def test_a_parent_link_that_cannot_be_is_refused_with_the_reason(client: TestClient, home: Path) -> None:
    """The review: a self-link, a cycle and a link to a sample that does not exist were saved silently."""
    for sample in ("grandpa", "dad", "kid"):
        add_sample(home, "alice", sample, None)
    def change(sample: str, body: dict):
        return client.patch(f"/api/samples/alice/{sample}/details", json=body)
    assert change("dad", {"father": "alice/grandpa"}).status_code == 200
    assert change("kid", {"father": "alice/dad"}).status_code == 200
    for sample, body, why in (
            ("kid", {"father": "alice/kid"}, "cannot be its own father"),
            ("kid", {"mother": "alice/kid"}, "cannot be its own mother"),
            ("kid", {"mother": "alice/dad"}, "both the father and the mother"),      # dad is the father already
            ("kid", {"mother": "alice/nobody"}, "alice/nobody, is not a sample"),
            ("kid", {"mother": "carol/mum"}, "carol/mum, is not a sample"),
            ("grandpa", {"father": "alice/kid"}, "its own ancestor"),                # kid < dad < grandpa < kid
            ("grandpa", {"mother": "alice/dad"}, "its own ancestor")):
        refused = change(sample, {**body, "family_note": "must not be saved"})
        assert refused.status_code == 422 and why in refused.json()["detail"], (sample, body, refused.text)
    saved = {s: client.get(f"/api/samples/alice/{s}/details").json() for s in ("grandpa", "dad", "kid")}
    assert [(d["father"], d["mother"], d["family_note"]) for d in saved.values()] == [
        ("", "", ""), ("alice/grandpa", "", ""), ("alice/dad", "", "")]
    # Taking a link away, and a change that names no link, are never checked against the rest.
    assert change("kid", {"father": "", "family_role": "child"}).status_code == 200


def test_the_sample_listing_carries_each_samples_family_id_and_role(client: TestClient, home: Path) -> None:
    """The new UI reads both from each entry of the listing, where they were not served."""
    add_sample(home, "alice", "dad", None)
    add_sample(home, "alice", "kid", None)
    assert client.patch("/api/samples/alice/kid/details", json={"family_id": "Smiths", "family_role": "child",
                                                                "father": "alice/dad"}).status_code == 200
    listed = {s["sample"]: s for s in client.get("/api/samples", params={"user": "alice"}).json()["samples"]}
    assert (listed["kid"]["family_id"], listed["kid"]["family_role"]) == ("Smiths", "child")
    assert (listed["dad"]["family_id"], listed["dad"]["family_role"]) == ("", "")      # not labelled: empty, present


# --- a cohort's pairs -----------------------------------------------------------------------------------------


def test_a_cohorts_pairs_go_from_not_computed_to_estimated_beside_their_labels(client: TestClient, home: Path) -> None:
    cohort_id, url = trio_cohort(client, home)
    before = client.get(url)
    assert before.status_code == 200, before.text
    before = before.json()
    assert before["cohort_id"] == cohort_id and before["members"] == ["alice/dad", "alice/mum", "alice/kid"]
    assert [(p["a"], p["b"]) for p in before["pairs"]] == [
        ("alice/dad", "alice/mum"), ("alice/dad", "alice/kid"), ("alice/mum", "alice/kid")]
    assert all(set(p) == PAIR_FIELDS for p in before["pairs"])
    assert all((p["status"], p["kinship"], p["estimated_relation"], p["agreement"]) == (
        "not_computed", None, None, "no_label") for p in before["pairs"])
    assert before["disagreements"] == 0

    label_trio(client)
    labelled = client.get(url).json()["pairs"]                       # the labels show before any estimate does
    assert [(p["expected_relation"], p["expected_from"], p["agreement"]) for p in labelled] == [
        ("unrelated", "pedigree_links", "not_assessed"), ("parent_child", "pedigree_links", "not_assessed"),
        ("parent_child", "pedigree_links", "not_assessed")]
    assert not (home / "output" / "alice" / "dad" / "kinship").exists()   # reading computed nothing

    done = run(client, url)
    assert done.status == "succeeded" and [(s.requested, s.status, s.error) for s in done.samples] == [
        ("alice/dad", "succeeded", None), ("alice/mum", "succeeded", None), ("alice/kid", "succeeded", None)]
    assert done.kinship.sample_ids == ["alice/dad", "alice/mum", "alice/kid"] and done.kinship.force is False
    after = client.get(url).json()
    assert [(p["status"], p["estimated_relation"], p["agreement"]) for p in after["pairs"]] == [
        ("computed", "unrelated", "agrees"), ("computed", "parent_child", "agrees"),
        ("computed", "parent_child", "agrees")]
    assert after["disagreements"] == 0
    child_pair = after["pairs"][1]
    assert child_pair["kinship"] == pytest.approx(0.25, abs=0.03) and child_pair["ibs0"] == 0.0
    assert child_pair["sites"] > 2_000 and child_pair["estimated_relation_words"] == "parent and child"
    assert child_pair["computed_at"] and child_pair["region"]
    assert client.get(f"/api/jobs/{done.job_id}").json()["status"] == "succeeded"


def test_a_file_under_the_wrong_name_is_served_as_a_disagreement(client: TestClient, home: Path) -> None:
    """The labels say Kid is Dad's and Mum's child; the file under that name is a stranger's."""
    _, url = trio_cohort(client, home, child_is="stranger")
    label_trio(client)
    run(client, url, {"force": False})
    served = client.get(url).json()
    assert [(p["lower_bound"], p["notes"]) for p in served["pairs"]] == [(False, [])] * 3     # a clean reading
    assert served["disagreements"] == 2
    assert [(p["a"], p["b"], p["agreement"]) for p in served["pairs"]] == [
        ("alice/dad", "alice/mum", "agrees"), ("alice/dad", "alice/kid", "disagrees"),
        ("alice/mum", "alice/kid", "disagrees")]
    assert served["pairs"][1]["agreement_words"] == "labelled parent and child, DNA says unrelated"

    # The right file put in its place: the stored pairs of the old file are not shown for the new one.
    PEOPLE.write(home / "output" / "alice" / "kid", "child")
    stale = client.get(url).json()
    assert [p["status"] for p in stale["pairs"]] == ["computed", "not_computed", "not_computed"]
    assert stale["disagreements"] == 0
    run(client, url)
    assert [p["agreement"] for p in client.get(url).json()["pairs"]] == ["agrees", "agrees", "agrees"]


def _mcp(name: str, args: dict) -> dict:
    async def go() -> dict:
        async with Client(server.mcp) as mcp_client:
            return (await mcp_client.call_tool(name, args)).structured_content
    return asyncio.run(go())


def test_the_mcp_tools_start_and_read_what_the_routes_do(client: TestClient, home: Path) -> None:
    cohort_id, url = trio_cohort(client, home, child_is="stranger")
    label_trio(client)
    cohort = {"user": "alice", "cohort_id": cohort_id}
    before = _mcp("get_relatedness", cohort)
    assert before == client.get(url).json() and {p["status"] for p in before["pairs"]} == {"not_computed"}

    job = _mcp("start_relatedness", {**cohort, "force": True})
    record = kinship_worker.run_kinship(jobs.job_dir(job["job_id"]))
    assert job["kind"] == "kinship" and record.status == "succeeded" and record.kinship.force is True
    after = _mcp("get_relatedness", cohort)
    assert after == client.get(url).json() and after["disagreements"] == 2
    assert after["pairs"][1]["agreement_words"] == "labelled parent and child, DNA says unrelated"

    # A cohort nobody made, and one with a single person: refused in the words the routes use.
    for name, args, answer in (
        ("get_relatedness", {**cohort, "cohort_id": "c-00000000"}, client.get(url.replace(cohort_id, "c-00000000"))),
        ("start_relatedness", {**cohort, "cohort_id": (alone := client.post(
            "/api/users/alice/cohorts", json={"name": "One", "members": ["alice/dad"]}).json()["cohort_id"])},
         client.post(url.replace(cohort_id, alone))),
    ):
        assert answer.status_code in (400, 404)
        with pytest.raises(ToolError) as refused:
            _mcp(name, args)
        assert answer.json()["detail"] in str(refused.value)


def test_a_stored_pair_that_cannot_be_read_is_served_as_not_computed(client: TestClient, home: Path) -> None:
    """The review: a truncated cache file was a 500 on this route."""
    _, url = trio_cohort(client, home)
    run(client, url)
    folders = [home / "output" / "alice" / name for name in ("dad", "mum", "kid")]
    path = pair_cache_path(folders[0], folders[2])
    path.write_text(path.read_text(encoding="utf-8")[:40], encoding="utf-8")
    served = client.get(url)
    assert served.status_code == 200, served.text
    assert [p["status"] for p in served.json()["pairs"]] == ["computed", "not_computed", "computed"]
    run(client, url)                                                     # and the next run estimates it again
    assert [p["status"] for p in client.get(url).json()["pairs"]] == ["computed", "computed", "computed"]


def test_a_member_whose_file_cannot_be_read_fails_alone_and_its_pairs_stay_not_computed(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "dad", "father")
    add_sample(home, "alice", "kid", "child")
    add_sample(home, "alice", "late", None)
    cohort_id = client.post("/api/users/alice/cohorts",
                            json={"members": ["alice/dad", "alice/late", "alice/kid"]}).json()["cohort_id"]
    url = f"/api/users/alice/cohorts/{cohort_id}/kinship"
    done = run(client, url)
    assert done.status == "partial"
    assert [(s.requested, s.status) for s in done.samples] == [
        ("alice/dad", "succeeded"), ("alice/late", "failed"), ("alice/kid", "succeeded")]
    assert done.samples[1].error.startswith("Its file could not be read: ") and done.samples[1].run_id != done.run_id
    pairs = {(p["a"], p["b"]): p for p in client.get(url).json()["pairs"]}
    assert pairs[("alice/dad", "alice/kid")]["estimated_relation"] == "parent_child"
    assert pairs[("alice/dad", "alice/late")]["status"] == pairs[("alice/late", "alice/kid")]["status"] == "not_computed"
    assert "read" in pairs[("alice/dad", "alice/late")]["reason"]


def test_what_the_routes_refuse(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    add_sample(home, "alice", "dad", "father")
    add_sample(home, "alice", "late", None)
    cohort_id = client.post("/api/users/alice/cohorts", json={"members": ["alice/dad", "alice/late"]}).json()["cohort_id"]
    url = f"/api/users/alice/cohorts/{cohort_id}/kinship"
    (home / "input" / "alice" / "late.vcf").unlink()
    refused = client.post(url)
    assert refused.status_code == 400 and "two members on this machine" in refused.json()["detail"]
    assert "alice/late: its file is not on this machine" in refused.json()["detail"]
    assert client.get("/api/users/alice/cohorts/c-00000000/kinship").status_code == 404
    assert client.post("/api/users/alice/cohorts/c-00000000/kinship").status_code == 404
    assert client.get("/api/users/alice/cohorts/not-an-id/kinship").status_code == 404
    escaping = client.get("/api/users/..%2Fbob/cohorts/c-00000000/kinship")
    assert escaping.status_code == 404, escaping.text                    # the path names no such route
    folder = home / "interim" / "lite_mcp" / "jobs"
    assert not folder.is_dir() or not list(folder.iterdir())             # no refusal left a job behind

    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    demo = client.post(url)
    assert demo.status_code == 403 and "public demo" in demo.json()["detail"]
    assert client.get(url).status_code == 403                             # another user's samples on a demo
    assert client.get("/api/kinship/vocabulary").status_code == 200


# --- a pedigree file ------------------------------------------------------------------------------------------


def test_a_pedigree_file_labels_the_samples_it_names_and_says_whom_it_could_not(client: TestClient, home: Path) -> None:
    for sample in ("HG002.exome", "HG003.exome", "HG004.exome", "HG004.genome", "mum"):
        add_sample(home, "alice", sample, None)
    client.patch("/api/samples/alice/mum/details", json={"subject_id": "HG007", "notes": "kept"})
    fam = "ASH HG002 HG003 HG004 1 0\nASH HG003 0 0 1 0\nASH HG004 0 0 2 0\nHAN HG007 0 0 2 0\nHAN HG999 0 0 1 0\n"
    result = kinship_ops.import_pedigree("alice", parse_pedigree(fam))
    assert result.labelled == {"HG002": "alice/HG002.exome", "HG003": "alice/HG003.exome", "HG007": "alice/mum"}
    assert set(result.unmatched) == {"HG004", "HG999"}
    assert "HG004.exome" in result.unmatched["HG004"] and "HG004.genome" in result.unmatched["HG004"]
    son = client.get("/api/samples/alice/HG002.exome/details").json()
    # The mother has two candidate files, so the link to her is left empty, never guessed.
    assert (son["family_id"], son["family_role"], son["father"], son["mother"]) == (
        "ASH", "child", "alice/HG003.exome", "")
    assert client.get("/api/samples/alice/HG003.exome/details").json()["family_role"] == "father"
    mum = client.get("/api/samples/alice/mum/details").json()
    assert (mum["family_id"], mum["subject_id"], mum["notes"]) == ("HAN", "HG007", "kept")
    untouched = client.get("/api/samples/alice/HG004.exome/details").json()
    assert (untouched["family_id"], untouched["family_role"]) == ("", "")
