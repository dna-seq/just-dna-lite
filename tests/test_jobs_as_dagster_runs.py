"""Every analysis a person starts is a run in Dagster: scores, ancestry, relatedness, VCF exports and module builds.

Anton, 2026-12-25, of comparisons, then of the rest: an analysis is a Dagster asset with a run a person can open. The
workers here are real processes, started as the app starts them (`jobs._spawn_worker`, so they wait their turn and
own ``job.json``) and running each kind's own worker; `tests/dagster_job_worker.py` says what is replaced in them.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import polars as pl
import psutil
import pytest
from dagster import AssetKey, AssetRecordsFilter, DagsterEventType, DagsterInstance, DagsterRunStatus, job, op
from fastapi.testclient import TestClient

from just_dna_lite.api.app import create_app

from just_dna_pipelines.annotation import kinship_assets, module_build_assets, module_prs, prs_assets
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.lite_mcp import jobs, kinship_worker, module_build_worker, prs_worker, samples, server, turn
from just_dna_pipelines.module_compiler import CompilationResult

import dagster_job_worker
from test_api_kinship import PEOPLE
from tiny_vcf import write_vcf

WORKER_MODULE = "dagster_job_worker"
TESTS_DIR = Path(__file__).resolve().parent
SPEC = TESTS_DIR.parent / "just-dna-pipelines" / "tests" / "fixtures" / "phenotypes" / "hfe_compound_het"
WAIT_SECONDS = 180.0


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation of its own, and what a spawned test worker needs."""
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
    monkeypatch.setenv(jobs.POLL_SECONDS_ENV, "0.1")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.delenv("JUST_DNA_MODULES_YAML", raising=False)
    monkeypatch.delenv(dagster_job_worker.GATE_ENV, raising=False)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(TESTS_DIR), os.environ.get("PYTHONPATH")])))
    ensure_dagster_home()
    return tmp_path


def _sample(home: Path, name: str, who: str) -> str:
    """A prepared sample of alice's, a simulated person's file, with one module's results. Returns its folder."""
    folder = home / "output" / "alice" / name
    PEOPLE.write(folder, who)
    normalized = folder / "user_vcf_normalized.parquet"
    pl.read_parquet(normalized).with_columns(pl.lit(None, dtype=pl.String).alias("id")).write_parquet(normalized)
    calls = pl.read_parquet(normalized).head(3)
    (folder / "modules").mkdir()
    calls.select("chrom", "start", "ref", "alt").with_columns(rsid=pl.lit("rs1"), weight=pl.lit(1.0)).write_parquet(
        folder / "modules" / "m_weights.parquet")
    return str(folder)


def _prs_job(home: Path) -> jobs.JobRecord:
    folders = [_sample(home, "dad", "father"), _sample(home, "kid", "child")]
    return jobs.new_prs_job(["alice/dad", "alice/kid"], jobs.PrsRequest(
        user="alice", pgs_ids=["PGS000018", "PGS999999"], sample_dirs=folders))


def _ancestry_job(home: Path) -> jobs.JobRecord:
    folders = [_sample(home, "dad", "father"), _sample(home, "kid", "child")]
    return jobs.new_ancestry_job(["alice/dad", "alice/kid"], jobs.AncestryRequest(
        user="alice", model_ids=["superpopulation"], sample_dirs=folders, species=[None, None], declared_builds=[None, None]))


def _kinship_job(home: Path) -> jobs.JobRecord:
    people = {"alice/kid": "child", "alice/dad": "father", "alice/mum": "mother"}
    folders = [_sample(home, sample.split("/")[1], who) for sample, who in people.items()]
    return jobs.new_kinship_job([*people, "alice/late"], jobs.KinshipRequest(
        user="alice", sample_ids=list(people), sample_dirs=folders, species=[None] * 3), skipped={"alice/late": "not prepared"})


def _export_job(home: Path) -> jobs.JobRecord:
    _sample(home, "dad", "father")
    return jobs.new_vcf_export_job(jobs.VcfExportRequest(user="alice", sample_id="alice/dad"))


def _build_job(home: Path) -> jobs.JobRecord:
    staged = home / "staged"
    shutil.copytree(SPEC, staged)
    return jobs.new_module_build_job("hfe_compound_het", staged)


def _normalize_job(home: Path) -> jobs.JobRecord:
    for name in ("dad", "kid"):
        write_vcf(home, "alice", name)
    return jobs.new_normalize_job("alice", ["alice/dad", "alice/kid"])


#: Per kind: the job, its Dagster job and asset, the partition of each run (in order), whether the runs are the
#: samples' own or the job's, how the job ends, and a file the work leaves.
KINDS: dict[str, tuple[Callable[[Path], jobs.JobRecord], str, str, list[str], str, str, str]] = {
    "prs": (_prs_job, "score_prs_job", "user_prs_scores", ["alice/dad", "alice/kid"], "samples", "partial",
            "output/alice/kid/prs_scores/PGS000018.json"),
    "ancestry": (_ancestry_job, "compute_ancestry_job", "user_ancestry", ["alice/dad", "alice/kid"], "samples", "succeeded",
                 "output/alice/kid/ancestry.json"),
    "kinship": (_kinship_job, "estimate_kinship_job", "user_kinship_estimates", ["alice/dad+kid+mum"], "job", "partial",
                "output/alice/dad/kinship"),
    "vcf_export": (_export_job, "export_vcf_job", "user_vcf_exports", ["alice/dad"], "samples", "succeeded",
                   "output/alice/dad/vcf_exports/all_annotations.vcf.gz"),
    "module_build": (_build_job, "build_module_job", "registered_custom_module", ["hfe_compound_het"], "job", "succeeded",
                     "output/registered_modules/hfe_compound_het/manifest.json"),
    "normalize": (_normalize_job, "normalize_vcf_job", "user_vcf_normalized", ["alice/dad", "alice/kid"], "samples",
                  "succeeded", "output/alice/kid/user_vcf_normalized.parquet"),
}


def _wait(condition: Callable[[], bool], what: str, job_id: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        if time.monotonic() > deadline or jobs.reconcile(jobs.read_job(job_id)).status == "failed":
            record = jobs.read_job(job_id)
            raise AssertionError(f"waited until {what}\n{record.model_dump_json(indent=1)}\n"
                                 f"{Path(record.log_path).read_text(encoding='utf-8')[-6000:]}")
        time.sleep(0.05)


def _linked_runs(record: jobs.JobRecord, where: str) -> list[str]:
    """The run ids the runs tab links for this job: each sample's, or the job's own, never both."""
    of_samples = [s.run_id for s in record.samples if s.run_id]
    assert (record.run_id is None) if where == "samples" else (of_samples == [])
    return of_samples if where == "samples" else [record.run_id]


@pytest.mark.parametrize("kind", KINDS)
def test_a_spawned_worker_makes_a_dagster_run_that_the_job_links(home: Path, kind: str) -> None:
    make, job_name, asset, partitions, where, ends_as, leaves = KINDS[kind]
    record = jobs._spawn_worker(make(home), WORKER_MODULE)
    _wait(lambda: jobs.read_job(record.job_id).status not in jobs.ACTIVE, "the job ends", record.job_id)
    done = jobs.read_job(record.job_id)
    assert done.status == ends_as, done.model_dump_json(indent=1)
    assert (home / leaves).exists()

    run_ids = _linked_runs(done, where)
    assert len(set(run_ids)) == len(run_ids) == len(partitions)
    with DagsterInstance.get() as instance:
        for run_id, partition in zip(run_ids, partitions, strict=True):
            run = instance.get_run_by_id(run_id)
            assert (run.job_name, run.status, run.tags["dagster/partition"]) == (job_name, DagsterRunStatus.SUCCESS, partition)
            written = instance.fetch_materializations(
                AssetRecordsFilter(asset_key=AssetKey(asset), asset_partitions=[partition]), limit=5).records
            assert [r.run_id for r in written] == [run_id]
            assert "peak_memory_mb" in " ".join(written[0].asset_materialization.metadata)   # the resource chart's number
        assert {r.run_id for r in instance.get_runs()} == set(run_ids)                # no run is left unlinked
    # What the page says of each run instead of sending the person to Dagster: the asset's time and memory.
    recorded = [s.steps for s in done.samples if s.run_id] or [done.steps]
    assert [[(step.name, step.seconds > 0, (step.peak_memory_mb or 0) > 0) for step in steps if step.name == asset]
            for steps in recorded] == [[(asset, True, True)]] * len(run_ids)

    if kind == "prs":       # what a run could not do is on the person's entry, as before
        assert [s.error for s in done.samples] == ["not scored: PGS999999 (no scoring file)"] * 2
        assert [s.progress for s in done.samples] == [jobs.Progress(done=2, total=2)] * 2
    if kind == "kinship":
        assert [(s.requested, s.status, s.error) for s in done.samples] == [
            ("alice/kid", "succeeded", None), ("alice/dad", "succeeded", None), ("alice/mum", "succeeded", None),
            ("alice/late", "skipped", "not prepared")]
    if kind in ("vcf_export", "module_build"):
        assert Path(done.output_path) == (home / leaves).parent
    if kind == "module_build":
        assert "hfe_compound_het" in (home / "interim" / "lite_mcp" / "installs.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", KINDS)
def test_stopping_a_job_cancels_the_dagster_run_it_is_in(home: Path, monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    make, job_name, _, partitions, where, _, leaves = KINDS[kind]
    (home / "gate").mkdir()
    monkeypatch.setenv(dagster_job_worker.GATE_ENV, str(home / "gate"))
    record = jobs._spawn_worker(make(home), WORKER_MODULE)
    try:
        _wait(lambda: (home / "gate" / f"{record.job_id}.started").exists(), "the run is working", record.job_id)
        running = jobs.read_job(record.job_id)
        (run_id,) = _linked_runs(running, where)                     # linked while it goes on, and only the one there is
        with DagsterInstance.get() as instance:
            assert instance.get_run_by_id(run_id).status == DagsterRunStatus.STARTED
        view = server.cancel_job(record.job_id)
    finally:
        jobs.cancel_job(record.job_id)                               # a no-op once stopped
    stopped = jobs.read_job(record.job_id)
    assert view.status == stopped.status == "canceled" and not jobs.worker_alive(stopped)
    assert {s.status for s in stopped.samples} <= {"canceled", "skipped"}
    assert _linked_runs(stopped, where) == [run_id]                  # and no further run was made after the stop
    assert stopped.error is None and not (home / leaves).exists()
    with DagsterInstance.get() as instance:
        run = instance.get_run_by_id(run_id)
        assert (run.job_name, run.status, run.tags["dagster/partition"]) == (job_name, DagsterRunStatus.CANCELED, partitions[0])
        assert len(instance.get_runs()) == 1


# --- A worker that dies by itself ------------------------------------------------------------------------------


def _gated_worker(home: Path, monkeypatch: pytest.MonkeyPatch, make: Callable[[Path], jobs.JobRecord]) -> jobs.JobRecord:
    """A real worker whose work waits at the gate, started once its Dagster run is going on."""
    (home / "gate").mkdir(exist_ok=True)
    monkeypatch.setenv(dagster_job_worker.GATE_ENV, str(home / "gate"))
    record = jobs._spawn_worker(make(home), WORKER_MODULE)
    _wait(lambda: (home / "gate" / f"{record.job_id}.started").exists(), "the run is working", record.job_id)
    return record


def _kill(record: jobs.JobRecord) -> None:
    """End the worker as the system does when memory runs out: it gets no chance to say anything."""
    worker = turn.may_signal(jobs.job_dir(record.job_id), record.model_dump(mode="json"))
    worker.kill()
    psutil.wait_procs([worker], timeout=10)


def _no_dagster() -> None:
    raise AssertionError("Dagster was opened with no run to end")


def _failure_messages(instance: DagsterInstance, run_id: str) -> list[str]:
    return [entry.dagster_event.message for entry in instance.all_logs(run_id, of_type=DagsterEventType.RUN_FAILURE)]


@pytest.mark.parametrize("kind", ["prs", "kinship"])                 # a run on a sample's entry, and one on the job's
def test_the_run_of_a_worker_that_was_killed_is_failed_when_its_job_is_read(
        home: Path, monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    make, *_, where, _, _ = KINDS[kind]
    record = _gated_worker(home, monkeypatch, make)
    try:
        (run_id,) = _linked_runs(jobs.read_job(record.job_id), where)
        _kill(record)
        with DagsterInstance.get() as instance:
            assert instance.get_run_by_id(run_id).status == DagsterRunStatus.STARTED      # nobody told Dagster
        (view,) = server.list_jobs()
    finally:
        jobs.cancel_job(record.job_id)
    assert view.status == "failed" and str(record.pid) in view.error
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(run_id).status == DagsterRunStatus.FAILURE
        (message,) = _failure_messages(instance, run_id)
    assert f"worker process {record.pid} " in message and record.job_id in message and record.log_path in message

    monkeypatch.setattr(server.DagsterInstance, "get", staticmethod(_no_dagster))
    assert [server.list_jobs()[0].status, server.get_job(record.job_id).status] == ["failed"] * 2


def test_a_death_only_the_next_job_in_the_queue_noticed_is_told_to_dagster_when_a_server_starts(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no server running, the waiting process finds the dead worker. It holds no Dagster, so it leaves word."""
    dead = _gated_worker(home, monkeypatch, _export_job)
    following = jobs._spawn_worker(jobs.new_vcf_export_job(jobs.VcfExportRequest(user="alice", sample_id="alice/dad")),
                                   WORKER_MODULE)
    try:
        _wait(lambda: jobs.read_job(following.job_id).queue_position == 1, "the next job waits", following.job_id)
        _kill(dead)
        _wait(lambda: (home / "gate" / f"{following.job_id}.started").exists(), "the next job runs", following.job_id)
        dead_run, live_run = (jobs.read_job(j.job_id).samples[0].run_id for j in (dead, following))
        assert jobs.read_job(dead.job_id).status == "failed"
        with DagsterInstance.get() as instance:
            assert instance.get_run_by_id(dead_run).status == DagsterRunStatus.STARTED
        with TestClient(create_app(ui_dist=home / "no-ui-build")):                        # its start alone, no request
            with DagsterInstance.get() as instance:
                assert instance.get_run_by_id(dead_run).status == DagsterRunStatus.FAILURE
                assert f"worker process {dead.pid} " in _failure_messages(instance, dead_run)[0]
                assert instance.get_run_by_id(live_run).status == DagsterRunStatus.STARTED   # a live worker's is its own
    finally:
        jobs.cancel_job(dead.job_id), jobs.cancel_job(following.job_id)


@op
def _nothing() -> None:
    pass


@job
def _trivial_job() -> None:
    _nothing()


def _job_with_a_dead_worker() -> tuple[jobs.JobRecord, str, str]:
    """A scoring job of three people whose worker is gone: the first one's run ended, the second one's did not, the
    third one's was named and never made. Returns the job and the two runs there are."""
    names = ["alice/one", "alice/two", "alice/three"]
    record = jobs.new_prs_job(names, jobs.PrsRequest(user="alice", pgs_ids=["PGS000018"], sample_dirs=names))
    with DagsterInstance.get() as instance:
        ended = _trivial_job.execute_in_process(instance=instance).run_id
        cut_short = instance.create_run_for_job(_trivial_job).run_id
    for sample, status, run_id in zip(record.samples, ("succeeded", "running", "queued"), (ended, cut_short, "never-made")):
        sample.status, sample.run_id = status, run_id
    gone = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    record.status, record.pid, record.pid_started = "running", gone.pid, turn.process_started(gone.pid)
    gone.wait()
    jobs.save_job(record)
    return record, ended, cut_short


@pytest.mark.parametrize("stopped, job_status, run_status", [
    (False, "failed", DagsterRunStatus.FAILURE), (True, "canceled", DagsterRunStatus.CANCELED)])
def test_only_what_the_death_cut_short_is_ended_and_a_stopped_job_s_run_is_canceled(
        home: Path, stopped: bool, job_status: str, run_status: DagsterRunStatus) -> None:
    """A stop kills the worker before it writes that the job is canceled: whoever looks in between finds a dead
    worker, and must not call it a failure."""
    record, ended, cut_short = _job_with_a_dead_worker()
    if stopped:
        jobs.cancel_marker(jobs.job_dir(record.job_id)).touch()
    view = server.get_job(record.job_id)
    assert view.status == job_status and [s["status"] for s in view.samples] == ["succeeded", job_status, job_status]
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(ended).status == DagsterRunStatus.SUCCESS
        assert instance.get_run_by_id(cut_short).status == run_status


def test_a_dagster_that_cannot_be_opened_hides_no_job_and_the_run_is_ended_by_a_later_read(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    record, _, cut_short = _job_with_a_dead_worker()

    def locked() -> None:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as broken:
        broken.setattr(server.DagsterInstance, "get", staticmethod(locked))
        server.settle_dead_jobs()                                                         # a server still starts
        assert [j.status for j in server.list_jobs()] == ["failed"]
    server.list_jobs()
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(cut_short).status == DagsterRunStatus.FAILURE
    assert list(turn.runs_to_close(jobs.jobs_dir()).iterdir()) == []


# --- How a run that fails reads, in this process ---------------------------------------------------------------


def test_a_failed_run_is_linked_and_the_job_says_what_the_work_raised(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        try:
            raise OSError("disk went away")
        except OSError as exc:
            raise RuntimeError("the genome could not be read: truncated") from exc

    monkeypatch.setattr(kinship_assets, "cohort_kinship", broken)
    done = kinship_worker.run_kinship(jobs.job_dir(_kinship_job(home).job_id))
    assert (done.status, done.error) == ("failed", "RuntimeError: the genome could not be read: truncated")
    assert [s.status for s in done.samples] == ["failed"] * 3 + ["skipped"]
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(done.run_id).status == DagsterRunStatus.FAILURE


def test_a_module_that_does_not_compile_fails_its_run_with_the_compiler_s_errors(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module_build_assets, "register_custom_module", lambda spec: CompilationResult(
        success=False, errors=["variants.csv: no such column: x", "nothing to compile"]))
    done = module_build_worker.run_build(jobs.job_dir(_build_job(home).job_id))
    assert (done.status, done.error, done.output_path) == (
        "failed", "variants.csv: no such column: x; nothing to compile", None)
    assert not (home / "interim" / "lite_mcp" / "installs.json").exists()    # not entered as a module of one's own
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(done.run_id).status == DagsterRunStatus.FAILURE


def test_one_person_s_failure_leaves_the_others_and_a_run_never_made_is_not_linked(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    monkeypatch.setattr(module_prs, "just_prs_scorer", lambda path, ids, ancestry: [{"pgs_id": i, "percentile": 1.0} for i in ids])
    configured = prs_assets.prs_run_config

    def config(pgs_ids: list[str], folder: str, *basis: object) -> dict:   # Dagster refuses the first one's before any run
        return configured(pgs_ids, folder, *basis) if folder.endswith("kid") else {"ops": {"no_such_asset": {}}}

    monkeypatch.setattr(prs_worker, "prs_run_config", config)
    done = prs_worker.run_prs(jobs.job_dir(_prs_job(home).job_id))
    first, second = done.samples
    assert (done.status, first.status, second.status) == ("partial", "failed", "succeeded")
    assert first.run_id is None and first.error.startswith("DagsterInvalidConfigError: ")
    with DagsterInstance.get() as instance:
        assert [r.run_id for r in instance.get_runs()] == [second.run_id]


def test_a_run_started_from_dagster_reads_the_sample_s_folder_and_species_itself(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Dagster UI gives a partition and the ids; what the API checks before a job is checked in the run."""
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: None)
    monkeypatch.setattr(module_prs, "just_prs_scorer", lambda path, ids, ancestry: [{"pgs_id": i, "percentile": 1.0} for i in ids])
    _sample(home, "dad", "father"), _sample(home, "rex", "stranger")
    config = {"ops": {"user_prs_scores": {"config": {"pgs_ids": ["PGS000018"]}}}}
    with DagsterInstance.get() as instance:
        instance.add_dynamic_partitions(user_vcf_partitions.name, ["alice/dad", "alice/rex"])
        samples.write_details("alice/rex", samples.SampleDetailsChange(species="Canis lupus familiaris"))
        results = {name: defs.resolve_job_def("score_prs_job").execute_in_process(
            run_config=config, instance=instance, partition_key=f"alice/{name}", raise_on_error=False) for name in ("dad", "rex")}
    assert results["dad"].success and (home / "output/alice/dad/prs_scores/PGS000018.json").exists()
    assert not results["rex"].success and not (home / "output/alice/rex/prs_scores").exists()
