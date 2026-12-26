"""A file that arrives is read by itself, and an analysis asked for before that reads it first (Anton, 2026-12-26:
"I uploaded several other samples and I do not see anything happening, I even do not see a way to run it")."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import polars as pl
import pytest
from dagster import DagsterInstance, DagsterRunStatus
from dagster._utils.error import SerializableErrorInfo
from fastapi.testclient import TestClient

from just_dna_lite.api.app import create_app
from just_dna_pipelines.annotation import module_prs, prs_assets
from just_dna_pipelines.annotation.annotation_runner import failure_reason
from just_dna_pipelines.annotation.resources import list_default_sample_alias_map
from just_dna_pipelines.annotation.species_assemblies import ASSEMBLY_LENGTHS
from just_dna_pipelines.kinship import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.lite_mcp import download_worker, examples, jobs, normalize_worker, prs_worker, reading, samples

from tiny_vcf import KEPT, vcf_text, write_vcf

GRCH36_CONTIGS = {"chr1": 247_249_719, "chr2": 242_951_149, "chr3": 199_501_827}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation; jobs are recorded, never spawned."""
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("DAGSTER_HOME", "dagster")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setattr(jobs, "create_normalize_job", jobs.new_normalize_job)
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


def readings() -> list[jobs.JobRecord]:
    """The recorded readings, oldest first."""
    return [r for r in reversed(jobs.list_jobs()) if r.kind == "normalize"]


def normalized(home: Path, sample_id: str) -> Path:
    return home / "output" / sample_id / NORMALIZED_PARQUET_NAME


def test_an_upload_is_read_at_once_as_the_species_it_was_given(client: TestClient, home: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    known: list[str] = []      # what the details said when the reading was started
    monkeypatch.setattr(jobs, "create_normalize_job", lambda user, ids: known.append(
        samples.read_details(ids[0]).species) or jobs.new_normalize_job(user, ids))
    for name, species in (("mom.vcf", ""), ("rex.vcf", "Canis lupus familiaris")):
        sent = client.post("/api/users/alice/samples", files={"file": (name, vcf_text().encode(), "text/plain")},
                           data={"species": species})
        assert sent.status_code == 201, sent.text
    assert [[s.sample_id for s in job.samples] for job in readings()] == [["alice/mom"], ["alice/rex"]]
    assert known[1] == "Canis lupus familiaris" and not known[0]

    done = normalize_worker.run_normalize(jobs.job_dir(readings()[0].job_id))
    assert (done.status, done.samples[0].error) == ("succeeded", None)
    assert pl.read_parquet(normalized(home, "alice/mom")).height == KEPT
    assert (home / "output" / "alice" / "mom" / "sample_qc.json").is_file()       # its quality is there to show
    with DagsterInstance.get() as instance:
        run = instance.get_run_by_id(done.samples[0].run_id)
        assert (run.job_name, run.status, run.tags["dagster/partition"]) == ("normalize_vcf_job", DagsterRunStatus.SUCCESS, "alice/mom")
    listed = {s["sample_id"]: s for s in client.get("/api/samples").json()["samples"]}
    assert listed["alice/mom"]["normalized"] and listed["alice/mom"]["analysed_build"] == "GRCh38"


def test_a_dogs_file_nobody_called_a_dog_is_read_as_one(client: TestClient, home: Path) -> None:
    """Its header's chromosome lengths name the dog; without them read, the file was refused and the person told to set
    the species. What a person has said is never written over."""
    dog = {f"chr{name}": length for name, length in ASSEMBLY_LENGTHS["canis_lupus_familiaris"]["ROS_Cfam_1.0"].items()}
    text = vcf_text(contigs=dog)
    for name in ("rex", "said"):
        assert client.post("/api/users/alice/samples", files={"file": (f"{name}.vcf", text)}).status_code == 201
    samples.write_details("alice/said", samples.SampleDetailsChange(species="Homo sapiens"))
    rex, said = (normalize_worker.run_normalize(jobs.job_dir(r.job_id)) for r in readings())
    assert rex.status == "succeeded", rex.samples[0].error
    assert samples.read_details("alice/rex").species == "Canis lupus familiaris"
    assert client.get("/api/samples/alice/rex/qc").json()["species"] == "Canis lupus familiaris"
    assert said.status == "failed" and samples.read_details("alice/said").species == "Homo sapiens"


def test_a_human_file_shows_its_species_without_saving_it(client: TestClient, home: Path) -> None:
    client.post("/api/users/alice/samples", files={"file": ("mom.vcf", vcf_text())})
    normalize_worker.run_normalize(jobs.job_dir(readings()[0].job_id))
    shown = client.get("/api/samples/alice/mom/qc").json()
    assert shown["species"] == "Homo sapiens" and shown["sex"] is None and shown["sex_basis"]
    assert samples.read_details("alice/mom").species == ""


def test_a_worker_that_cannot_start_does_not_undo_the_upload(client: TestClient, home: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(user: str, ids: list[str]) -> None:
        raise OSError("no more processes")
    monkeypatch.setattr(jobs, "create_normalize_job", broken)
    sent = client.post("/api/users/alice/samples", files={"file": ("mom.vcf", vcf_text().encode(), "text/plain")})
    assert sent.status_code == 201 and (home / "input" / "alice" / "mom.vcf").is_file()


def test_files_that_were_here_before_are_read_when_asked_and_never_twice_at_once(client: TestClient, home: Path) -> None:
    for name in ("mom", "dad"):
        write_vcf(home, "alice", name)
    write_vcf(home, "alice", "old", GRCH36_CONTIGS)
    url = "/api/users/alice/readings"
    started = client.post(url, json={"samples": ["alice/mom", "alice/old"]})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "normalize" and started.headers["Location"] == f"/api/jobs/{job['job_id']}"
    assert client.post(url, json={"samples": ["alice/mom"]}).status_code == 409
    more = client.post(url, json={"samples": ["alice/mom", "alice/dad"]})         # only the one nothing is reading
    assert [s["sample_id"] for s in more.json()["samples"]] == ["alice/dad"]
    assert client.post(url, json={"samples": ["alice/nobody"]}).status_code == 404
    assert client.post(url, json={"samples": []}).status_code == 422

    done = normalize_worker.run_normalize(jobs.job_dir(job["job_id"]))
    assert done.status == "partial" and [s.status for s in done.samples] == ["succeeded", "failed"]
    assert "36" in done.samples[1].error                                          # the build it cannot read, by name
    assert normalized(home, "alice/mom").is_file() and not normalized(home, "alice/old").exists()

    again = client.post(f"/api/jobs/{job['job_id']}/again", json={})
    assert again.status_code == 202, again.text
    assert (again.json()["kind"], [s["sample_id"] for s in again.json()["samples"]]) == ("normalize", ["alice/mom", "alice/old"])


def test_a_file_that_is_gone_by_its_turn_is_named_and_the_rest_are_read(home: Path) -> None:
    write_vcf(home, "alice", "mom").unlink()
    write_vcf(home, "alice", "dad")
    record = jobs.new_normalize_job("alice", ["alice/mom", "alice/dad"])
    done = normalize_worker.run_normalize(jobs.job_dir(record.job_id))
    assert [(s.status, s.error) for s in done.samples] == [("failed", "its genome file is not on this machine"), ("succeeded", None)]
    assert done.samples[0].run_id is None                                         # no run was made, so none is linked


def test_files_nothing_has_tried_start_by_themselves_and_a_stopped_or_failed_one_does_not(client: TestClient, home: Path) -> None:
    """Anton, 2026-12-26: "normalize should start automatically by default without the manual button pushing but you can
    pause if needed"."""
    url = "/api/users/alice/readings/waiting"
    assert client.post(url).json() == []                                          # an empty folder
    for name in ("mom", "dad"):
        write_vcf(home, "alice", name)
    write_vcf(home, "bob", "uncle")                                               # in a cohort of alice's
    write_vcf(home, "bob", "stranger")
    assert client.post("/api/users/alice/cohorts", json={"name": "Us", "members": ["alice/mom", "bob/uncle"]}).status_code == 201
    started = client.post(url)
    assert started.status_code == 200, started.text
    assert sorted([s["sample_id"] for s in job["samples"]] for job in started.json()) == [["alice/dad"], ["alice/mom"], ["bob/uncle"]]
    assert client.post(url).json() == []                                          # they are waiting their turn

    by_sample = {r.samples[0].requested: r for r in readings()}
    normalize_worker.run_normalize(jobs.job_dir(by_sample["alice/mom"].job_id))
    paused = by_sample["alice/dad"]
    jobs.cancel_marker(jobs.job_dir(paused.job_id)).touch()
    assert normalize_worker.run_normalize(jobs.job_dir(paused.job_id)).samples[0].status == "canceled"
    write_vcf(home, "bob", "uncle", GRCH36_CONTIGS)
    assert normalize_worker.run_normalize(jobs.job_dir(by_sample["bob/uncle"].job_id)).samples[0].status == "failed"
    assert client.post(url).json() == []

    resumed = client.post("/api/users/alice/readings", json={"samples": ["alice/dad"]}).json()       # Resume
    assert normalize_worker.run_normalize(jobs.job_dir(resumed["job_id"])).status == "succeeded"
    normalized(home, "alice/dad").unlink()                                        # read once, then lost: read again
    assert [[s["sample_id"] for s in job["samples"]] for job in client.post(url).json()] == [["alice/dad"]]


def test_the_public_demo_reads_nothing(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_vcf(home, "public", "mom")
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    assert client.post("/api/users/public/readings", json={"samples": ["public/mom"]}).status_code == 403
    assert client.post("/api/users/public/readings/waiting").status_code == 403
    assert readings() == []


def test_downloaded_genomes_are_read_too_and_one_that_failed_is_not(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    by_alias = list_default_sample_alias_map()
    genomes = list({d.filename: d for d in by_alias.values()}.values())[:2]
    aliases = [examples.alias_of(d) for d in genomes]

    def place(alias: str, user_name: str, log: object = None) -> dict:
        if alias != aliases[0]:
            raise ValueError("Zenodo unreachable")
        return {"path": write_vcf(home, user_name, "anything")}

    monkeypatch.setattr(download_worker, "resolve_default_sample", place)
    ids = [examples.future_sample_id("alice", d) for d in genomes]
    record = jobs.new_download_job(ids, jobs.DownloadRequest(user="alice", aliases=aliases))
    done = download_worker.run_download(jobs.job_dir(record.job_id))
    assert [s.status for s in done.samples] == ["succeeded", "failed"]
    assert [[s.sample_id for s in job.samples] for job in readings()] == [ids[:1]]


def test_a_zenodo_import_keeps_the_species_it_was_given(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "create_zenodo_import_job", jobs.new_zenodo_import_job)

    def imported(user: str, url: str) -> str:
        write_vcf(home, user, "rex")
        return f"{user}/rex"

    monkeypatch.setattr(download_worker, "import_zenodo_record", imported)
    started = client.post("/api/users/alice/zenodo-imports", json={"record": "77", "species": "Canis lupus familiaris"})
    assert started.status_code == 202, started.text
    download_worker.run_download(jobs.job_dir(started.json()["job_id"]))
    assert samples.read_details("alice/rex").species == "Canis lupus familiaris"
    assert [[s.sample_id for s in job.samples] for job in readings()] == [["alice/rex"]]


def test_scoring_a_person_whose_file_nothing_has_read_reads_it_first(client: TestClient, home: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    write_vcf(home, "alice", "mom")
    write_vcf(home, "alice", "old", GRCH36_CONTIGS)
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    scored: list[int] = []
    monkeypatch.setattr(module_prs, "just_prs_scorer", lambda path, ids, ancestry: scored.append(
        pl.read_parquet(path).height) or [{"pgs_id": i, "percentile": 50.0} for i in ids])
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/mom", "alice/old"]}).json()["cohort_id"]
    started = client.post(f"/api/users/alice/cohorts/{cohort}/prs", json={"pgs_ids": ["PGS000018"]})
    assert started.status_code == 202, started.text
    done = prs_worker.run_prs(jobs.job_dir(started.json()["job_id"]))

    mom, old = done.samples
    assert (done.status, mom.status, old.status) == ("partial", "succeeded", "failed")
    assert scored == [KEPT]                                                       # the file as read, and only the readable one
    assert "read first" in mom.note and old.note is None
    assert old.error.startswith("Its file could not be read: ") and "36" in old.error
    with DagsterInstance.get() as instance:
        linked = {s.sample_id: instance.get_run_by_id(s.run_id) for s in done.samples}
        assert (linked["alice/mom"].job_name, linked["alice/old"].job_name) == ("score_prs_job", "normalize_vcf_job")
        assert sorted(r.job_name for r in instance.get_runs()) == ["normalize_vcf_job", "normalize_vcf_job", "score_prs_job"]

    again = prs_worker.run_prs(jobs.job_dir(client.post(
        "/api/samples/alice/mom/prs", json={"pgs_ids": ["PGS000018"]}).json()["job_id"]))
    assert again.status == "succeeded" and again.samples[0].note is None          # read once


def test_a_stopped_job_reads_nobody_further(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("mom", "dad"):
        write_vcf(home, "alice", name)
    record = jobs.new_normalize_job("alice", ["alice/mom", "alice/dad"])
    quality = normalize_worker.sample_qc
    monkeypatch.setattr(normalize_worker, "sample_qc", lambda *args: jobs.cancel_marker(jobs.job_dir(record.job_id)).touch() or quality(*args))
    done = normalize_worker.run_normalize(jobs.job_dir(record.job_id))
    assert [s.status for s in done.samples] == ["succeeded", "canceled"]
    assert not normalized(home, "alice/dad").exists()


def test_a_reading_waits_behind_the_run_that_is_going_and_says_so(client: TestClient, home: Path) -> None:
    for name in ("mom", "dad"):
        write_vcf(home, "alice", name)
    first = jobs.new_normalize_job("alice", ["alice/mom"])
    assert reading.being_read() == {"alice/mom"}
    jobs.save_job(first.model_copy(update={"status": "succeeded", "samples": [
        first.samples[0].model_copy(update={"status": "succeeded"})]}))
    assert reading.being_read() == set()
    assert json.loads(json.dumps(client.get("/api/jobs").json()))[0]["kind"] == "normalize"


@pytest.mark.parametrize(("raised", "said"), [
    ("just_dna_pipelines.annotation.normalization.UnsupportedBuildError: the file is on GRCh36: only GRCh38 is read\n",
     "the file is on GRCh36: only GRCh38 is read"),
    ("polars.exceptions.ComputeError: could not parse `x`\n", "ComputeError: could not parse `x`"),
    ("KeyboardInterrupt\n", "KeyboardInterrupt"),
])
def test_a_failed_step_is_told_in_the_apps_own_sentence(raised: str, said: str) -> None:
    cause = SerializableErrorInfo(message=raised, stack=[], cls_name=None)
    wrapped = SerializableErrorInfo(message="dagster._core.errors.DagsterExecutionStepExecutionError: Error occurred while "
                                            "executing op \"user_vcf_normalized\":\n", stack=[], cls_name=None, cause=cause)
    assert failure_reason(wrapped) == failure_reason(cause) == said
