"""One queue for heavy jobs, a PRS job's progress, and the limit on score ids in one request.

Anton, 2026-12-25: "we have to be careful how PRS-es are computed. They ideally should be managed somehow ... to
avoid running hundreds of PRS-es together to overflow memory." The queue is `lite_mcp.turn`, the small process every
worker starts as. The tests that start workers start real processes (`jobs._spawn_worker`) running the PRS worker's own
code with one thing replaced, the scorer, which waits at a gate the test opens (`tests/job_queue_worker.py`).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterator

import psutil
import pytest
from fastapi.testclient import TestClient
from fastmcp.exceptions import ToolError

from just_dna_lite.api.app import create_app
from just_dna_pipelines.annotation import module_prs, prs_assets
from just_dna_pipelines.lite_mcp import jobs, prs_worker, server, turn
from just_dna_pipelines.prs_files import DEFAULT_MAX_PGS_IDS, MAX_PGS_IDS_ENV, PRS_CHUNK_SIZE_ENV, check_pgs_id_count

import job_queue_worker

WORKER_MODULE = "job_queue_worker"
TESTS_DIR = Path(__file__).resolve().parent
WAIT_SECONDS = 180.0


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation of its own, and the environment a spawned test worker needs: a fast poll, the gate."""
    for name, folder in (
        ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
        ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
        ("JUST_DNA_PIPELINES_INPUT_DIR", "input"),
        ("DAGSTER_HOME", "dagster"),
        (job_queue_worker.GATE_ENV, "gate"),
    ):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setenv(jobs.POLL_SECONDS_ENV, "0.1")
    monkeypatch.delenv(jobs.MAX_HEAVY_JOBS_ENV, raising=False)
    monkeypatch.delenv(MAX_PGS_IDS_ENV, raising=False)
    monkeypatch.delenv(PRS_CHUNK_SIZE_ENV, raising=False)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(TESTS_DIR), os.environ.get("PYTHONPATH")])))
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


def _prepared(home: Path, user: str, sample: str) -> Path:
    """A listed sample with a normalized parquet (its bytes do not matter: the score cache keys on size and time)."""
    vcf = home / "input" / user / f"{sample}.vcf"
    vcf.parent.mkdir(parents=True, exist_ok=True)
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    folder = home / "output" / user / sample
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "user_vcf_normalized.parquet").write_bytes(b"PAR1" + sample.encode() + b"PAR1")
    return folder


def _prs_record(home: Path, name: str, pgs_ids: list[str] | None = None) -> jobs.JobRecord:
    """A PRS job for one prepared sample of its own, recorded and not started."""
    folder = _prepared(home, "alice", name)
    record = jobs.new_prs_job([f"alice/{name}"], jobs.PrsRequest(
        user="alice", pgs_ids=pgs_ids or ["PGS000018"], sample_dirs=[str(folder)]))
    time.sleep(0.002)   # the next job is recorded later, as two requests are
    return record


def _spawn(home: Path, name: str) -> str:
    return jobs._spawn_worker(_prs_record(home, name), WORKER_MODULE).job_id


def _gate(home: Path, job_id: str, mark: str) -> Path:
    return home / "gate" / f"{job_id}.{mark}"


def _wait(condition: Callable[[], bool], what: str, job_ids: list[str]) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        if time.monotonic() > deadline:
            logs = "\n".join(f"--- {i}: {jobs.read_job(i).model_dump_json()}\n"
                             f"{Path(jobs.read_job(i).log_path).read_text(encoding='utf-8')}" for i in job_ids)
            raise AssertionError(f"timed out waiting until {what}\n{logs}")
        time.sleep(0.05)


def _status(job_id: str) -> str:
    return jobs.read_job(job_id).status


def _stop(job_ids: list[str]) -> None:
    for job_id in job_ids:
        jobs.cancel_job(job_id)   # a no-op once the job has ended


# --- Real workers --------------------------------------------------------------------------------------------


def test_heavy_jobs_started_together_run_one_after_the_other_in_the_order_they_were_started(home: Path) -> None:
    a, b, c = (_spawn(home, name) for name in ("a", "b", "c"))
    try:
        _wait(lambda: _gate(home, a, "started").exists() and jobs.read_job(b).queue_position == 1
              and jobs.read_job(c).queue_position == 2, "the first scores and the others wait in order", [a, b, c])
        first, second, third = (jobs.read_job(i) for i in (a, b, c))
        assert (first.status, first.queue_position, first.queued_behind) == ("running", None, [])
        assert (second.status, second.queued_behind) == ("queued", [a])
        assert (third.status, third.queued_behind) == ("queued", [a, b])
        assert not _gate(home, b, "started").exists() and not _gate(home, c, "started").exists()
        view = server._view(third)
        assert (view.status, view.queue_position, view.queued_behind) == ("queued", 2, [a, b])

        _gate(home, a, "go").touch()
        _wait(lambda: _gate(home, b, "started").exists() and jobs.read_job(c).queue_position == 1,
              "the second scores and the third is next", [a, b, c])
        assert _status(a) == "succeeded" and jobs.read_job(c).queued_behind == [b]
        assert not _gate(home, c, "started").exists()

        _gate(home, b, "go").touch()
        _gate(home, c, "go").touch()
        _wait(lambda: all(_status(i) not in jobs.ACTIVE for i in (a, b, c)), "all three end", [a, b, c])
    finally:
        _stop([a, b, c])
    assert [_status(i) for i in (a, b, c)] == ["succeeded"] * 3
    assert all(jobs.read_job(i).queue_position is None and jobs.read_job(i).queued_behind == [] for i in (a, b, c))
    times = {i: (float(_gate(home, i, "started").read_text()), float(_gate(home, i, "ended").read_text()))
             for i in (a, b, c)}
    assert times[a][1] <= times[b][0] and times[b][1] <= times[c][0]     # no two scored at the same time


def test_the_setting_lets_that_many_heavy_jobs_run_at_once(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(jobs.MAX_HEAVY_JOBS_ENV, "2")
    a, b, c = (_spawn(home, name) for name in ("a", "b", "c"))
    try:
        _wait(lambda: _gate(home, a, "started").exists() and _gate(home, b, "started").exists()
              and jobs.read_job(c).queue_position == 1, "two score at once and the third waits", [a, b, c])
        assert jobs.read_job(c).queued_behind == [a, b] and not _gate(home, c, "started").exists()
        _gate(home, b, "go").touch()                                     # either slot freed lets the third in
        _wait(lambda: _gate(home, c, "started").exists(), "the third takes the freed slot", [a, b, c])
        assert _status(a) == "running"
        _gate(home, a, "go").touch()
        _gate(home, c, "go").touch()
        _wait(lambda: all(_status(i) not in jobs.ACTIVE for i in (a, b, c)), "all three end", [a, b, c])
    finally:
        _stop([a, b, c])
    assert [_status(i) for i in (a, b, c)] == ["succeeded"] * 3


def test_a_job_cancelled_while_it_waits_never_runs_and_frees_its_place(home: Path) -> None:
    a, b, c = (_spawn(home, name) for name in ("a", "b", "c"))
    try:
        _wait(lambda: _gate(home, a, "started").exists() and jobs.read_job(b).queue_position == 1
              and jobs.read_job(c).queue_position == 2, "the first scores and the others wait", [a, b, c])
        cancelled = jobs.cancel_job(b)
        assert (cancelled.status, cancelled.queue_position, cancelled.queued_behind) == ("canceled", None, [])
        assert [s.status for s in cancelled.samples] == ["canceled"]
        _wait(lambda: jobs.read_job(c).queue_position == 1, "the third moves up", [a, b, c])
        assert jobs.read_job(c).queued_behind == [a] and _status(a) == "running"
        _gate(home, a, "go").touch()
        _gate(home, c, "go").touch()
        _wait(lambda: all(_status(i) not in jobs.ACTIVE for i in (a, c)), "the other two end", [a, b, c])
    finally:
        _stop([a, b, c])
    assert [_status(i) for i in (a, b, c)] == ["succeeded", "canceled", "succeeded"]
    assert not _gate(home, b, "started").exists()                        # it never scored anything
    assert not jobs.worker_alive(jobs.read_job(b))


# --- The rule itself, in this process ------------------------------------------------------------------------


def _as_worker(record: jobs.JobRecord, status: str, pid: int, started: float | None = None) -> jobs.JobRecord:
    """Record *pid* as the job's worker, as the server does after spawning and the worker does on starting."""
    record.status = status
    record.pid = pid
    record.pid_started = turn.process_started(pid) if started is None else started
    jobs.save_job(record)
    jobs.pid_file(jobs.job_dir(record.job_id)).write_text(f"{pid} {record.pid_started}")
    return record


def _dead_worker() -> tuple[int, float]:
    """A pid and start time of a process that has ended."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    started = psutil.Process(proc.pid).create_time()
    proc.wait()
    return proc.pid, started


def _takes_turn_within(record: jobs.JobRecord, seconds: float) -> bool:
    """Whether `take_turn` lets the job start within *seconds*; a job still waiting then is cancelled."""
    directory = jobs.job_dir(record.job_id)
    timer = threading.Timer(seconds, jobs.cancel_marker(directory).touch)
    timer.start()
    try:
        return jobs.take_turn(directory)
    finally:
        timer.cancel()


def test_a_job_whose_worker_died_does_not_hold_the_queue(home: Path) -> None:
    dead_running = _as_worker(_prs_record(home, "dead-running"), "running", *_dead_worker())
    dead_queued = _as_worker(_prs_record(home, "dead-queued"), "queued", *_dead_worker())
    waiting = _prs_record(home, "waiting")
    assert _takes_turn_within(waiting, 5.0)
    after = jobs.read_job(waiting.job_id)
    assert (after.pid, after.queue_position, after.queued_behind) == (os.getpid(), None, [])
    for dead in (dead_running, dead_queued):
        ended = jobs.read_job(dead.job_id)
        assert ended.status == "failed" and "exited without finishing" in ended.error


def test_a_live_job_ahead_holds_the_queue_and_a_job_recorded_later_does_not(home: Path) -> None:
    """The control for the test above: the same arrangement with the worker alive keeps the job waiting."""
    alive = _as_worker(_prs_record(home, "alive"), "running", os.getpid())
    waiting = _prs_record(home, "waiting")
    later = _as_worker(_prs_record(home, "later"), "queued", os.getpid())
    assert [j.job_id for j in jobs.heavy_jobs_ahead(waiting)] == [alive.job_id]
    assert [j.job_id for j in jobs.heavy_jobs_ahead(later)] == [alive.job_id, waiting.job_id]
    assert not _takes_turn_within(waiting, 1.0)
    stopped = jobs.read_job(waiting.job_id)
    assert stopped.status == "canceled" and [s.status for s in stopped.samples] == ["canceled"]
    assert (stopped.queue_position, stopped.queued_behind) == (None, [])


def test_a_job_recorded_and_never_started_holds_no_place_once_its_worker_is_overdue(home: Path) -> None:
    orphan = _prs_record(home, "orphan")                                  # no worker, no pid file
    waiting = _prs_record(home, "waiting")
    assert [j.job_id for j in jobs.heavy_jobs_ahead(waiting)] == [orphan.job_id]   # its worker may still start
    long_ago = datetime.now(timezone.utc) - timedelta(seconds=jobs.SPAWN_GRACE_SECONDS + 1)
    orphan.created_at = long_ago.isoformat()
    jobs.save_job(orphan)
    assert jobs.heavy_jobs_ahead(waiting) == []
    assert _takes_turn_within(waiting, 5.0)


def test_a_download_neither_waits_for_a_heavy_job_nor_makes_one_wait(home: Path) -> None:
    heavy = _as_worker(_prs_record(home, "heavy"), "running", os.getpid())
    download = jobs.new_download_job(["alice/anton"], jobs.DownloadRequest(user="alice", aliases=["anton"]))
    assert "download" not in jobs.HEAVY_KINDS and heavy.kind in jobs.HEAVY_KINDS
    assert _takes_turn_within(download, 1.0)
    _as_worker(jobs.read_job(download.job_id), "running", os.getpid())
    heavy.status = "succeeded"
    jobs.save_job(heavy)
    assert _takes_turn_within(_prs_record(home, "next"), 5.0)            # only the download is running


def test_every_kind_of_job_is_either_heavy_with_a_stated_reason_or_the_download(home: Path) -> None:
    kinds = set(jobs.JobKind.__args__)
    assert jobs.HEAVY_KINDS == kinds - {"download", "conversion_data"}     # both wait on the network


@pytest.mark.parametrize("raw, expected", [("", 1), ("3", 3), ("0", 1), ("-2", 1), ("many", 1), (" 2 ", 2)])
def test_the_heavy_job_limit_is_read_from_the_setting(monkeypatch: pytest.MonkeyPatch, raw: str, expected: int) -> None:
    monkeypatch.setenv(jobs.MAX_HEAVY_JOBS_ENV, raw)
    assert jobs.max_heavy_jobs() == expected


# --- Progress ------------------------------------------------------------------------------------------------


def test_a_prs_job_reports_how_many_ids_are_settled_after_every_chunk(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PRS_CHUNK_SIZE_ENV, "2")
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    ids = [f"PGS00000{n}" for n in range(1, 6)]
    first, second = _prepared(home, "alice", "s1"), _prepared(home, "alice", "s2")
    module_prs.score_ids_cached(first, ids[:1], "EUR", lambda path, asked, ancestry: [
        {"pgs_id": i, "percentile": 1.0} for i in asked])                # one id already cached for the first
    record = jobs.new_prs_job(["alice/s1", "alice/s2"], jobs.PrsRequest(
        user="alice", pgs_ids=ids, sample_dirs=[str(first), str(second)]))
    assert server._view(record).progress == jobs.Progress(done=0, total=10)
    seen: list[tuple[list[str], list[jobs.Progress | None], jobs.Progress | None]] = []

    def scorer(normalized: Path, asked: list[str], ancestry: str) -> list[dict]:
        now = jobs.read_job(record.job_id)                               # what a client reads while this chunk scores
        seen.append((asked, [s.progress for s in now.samples], server._view(now).progress))
        return [{"pgs_id": i, "percentile": 50.0} if i != "PGS000004"
                else {"pgs_id": i, module_prs.UNSCORED_KEY: "no scoring file"} for i in asked]

    monkeypatch.setattr(module_prs, "just_prs_scorer", scorer)
    done = prs_worker.run_prs(jobs.job_dir(record.job_id))

    def at(done_ids: int) -> jobs.Progress:
        return jobs.Progress(done=done_ids, total=5)

    assert seen == [
        (ids[1:3], [at(1), None], jobs.Progress(done=1, total=10)),      # the cached id counts from the start
        (ids[3:5], [at(3), None], jobs.Progress(done=3, total=10)),
        (ids[0:2], [at(5), at(0)], jobs.Progress(done=5, total=10)),
        (ids[2:4], [at(5), at(2)], jobs.Progress(done=7, total=10)),
        (ids[4:5], [at(5), at(4)], jobs.Progress(done=9, total=10)),
    ]
    assert [s.progress for s in done.samples] == [at(5), at(5)]          # an unscorable id is settled too
    view = server._view(done)
    assert view.progress == jobs.Progress(done=10, total=10) and view.status == "partial"
    assert [jobs.Progress(**s["progress"]) for s in view.samples] == [at(5), at(5)]


def test_a_job_that_is_not_a_prs_job_has_no_progress(home: Path) -> None:
    download = jobs.new_download_job(["alice/anton"], jobs.DownloadRequest(user="alice", aliases=["anton"]))
    view = server._view(download)
    assert view.progress is None and [s["progress"] for s in view.samples] == [None]
    assert (view.queue_position, view.queued_behind) == (None, [])


# --- The limit on ids in one request -------------------------------------------------------------------------


def _ids(count: int) -> list[str]:
    return [f"PGS{n:06d}" for n in range(1, count + 1)]


def test_a_request_for_more_ids_than_the_limit_is_refused_with_the_way_to_split_it(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    _prepared(home, "alice", "s1")
    url = "/api/samples/alice/s1/prs"
    refused = client.post(url, json={"pgs_ids": _ids(DEFAULT_MAX_PGS_IDS + 1)})
    assert refused.status_code == 400, refused.text
    assert (f"{DEFAULT_MAX_PGS_IDS + 1} polygenic scores in one request; at most {DEFAULT_MAX_PGS_IDS}"
            in refused.json()["detail"])
    assert "several requests" in refused.json()["detail"] and MAX_PGS_IDS_ENV in refused.json()["detail"]
    assert jobs.list_jobs() == []                                         # nothing was recorded for it

    at_limit = client.post(url, json={"pgs_ids": _ids(DEFAULT_MAX_PGS_IDS) + ["pgs000001"]})   # a repeat is one id
    assert at_limit.status_code == 202, at_limit.text
    assert len(jobs.read_job(at_limit.json()["job_id"]).prs.pgs_ids) == DEFAULT_MAX_PGS_IDS

    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1"]}).json()
    by_cohort = client.post(f"/api/users/alice/cohorts/{cohort['cohort_id']}/prs",
                            json={"pgs_ids": _ids(DEFAULT_MAX_PGS_IDS + 1)})
    assert by_cohort.status_code == 400 and "several requests" in by_cohort.json()["detail"]

    monkeypatch.setenv(MAX_PGS_IDS_ENV, "3")
    assert client.post(url, json={"pgs_ids": _ids(4)}).status_code == 400
    assert client.post(url, json={"pgs_ids": _ids(3)}).status_code == 202
    with pytest.raises(ToolError, match="4 polygenic scores in one request; at most 3"):
        server.score_sample("alice", "s1", _ids(4))


def test_an_annotation_asking_for_more_scores_than_the_limit_is_refused_before_any_job(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MAX_PGS_IDS_ENV, "2")
    monkeypatch.setattr(server.catalog, "resolve_module_names", lambda names: (list(names), []))
    made: list[jobs.JobRequest] = []
    monkeypatch.setattr(jobs, "_spawn_worker", lambda record, worker_module: made.append(record.request) or record)
    monkeypatch.setattr(server.catalog, "requested_species_many", lambda samples, user: {s: None for s in samples})
    monkeypatch.setattr(server, "species_refusal", lambda species, modules: None)
    body = {"samples": ["alice/s1"], "modules": ["coronary"]}
    refused = client.post("/api/annotations", json={**body, "pgs_ids": _ids(3)})
    assert refused.status_code == 400 and "at most 2" in refused.json()["detail"], refused.text
    assert made == [] and jobs.list_jobs() == []
    accepted = client.post("/api/annotations", json={**body, "pgs_ids": _ids(2)})
    assert accepted.status_code == 202, accepted.text
    assert [r.pgs_ids for r in made] == [_ids(2)]


@pytest.mark.parametrize("limit, count, refused", [("", 200, False), ("", 201, True), ("5", 5, False), ("5", 6, True),
                                                   ("0", 1, False), ("0", 2, True), ("no", 201, True)])
def test_the_id_limit_is_read_from_the_setting(monkeypatch: pytest.MonkeyPatch, limit: str, count: int,
                                               refused: bool) -> None:
    monkeypatch.setenv(MAX_PGS_IDS_ENV, limit)
    if refused:
        with pytest.raises(ValueError, match=f"{count} polygenic scores in one request"):
            check_pgs_id_count(_ids(count))
    else:
        check_pgs_id_count(_ids(count))


# --- At scale: many jobs, small waiters, pids that are not ours (the review of 2026-12-25) ---------------------


def _finished_records(home: Path, count: int) -> None:
    """*count* finished PRS jobs, written as the workers write them."""
    for number in range(count):
        record = jobs.new_prs_job(["alice/s"], jobs.PrsRequest(user="alice", pgs_ids=["PGS000018"],
                                                               sample_dirs=[str(home / "output" / "alice" / "s")]))
        record.status = "succeeded"
        jobs.save_job(record)


def test_the_queue_sees_a_running_job_behind_any_number_of_newer_records(home: Path) -> None:
    """The queue once read the newest 200 records: a running job older than that was not seen, and the next
    heavy job started beside it."""
    running = _as_worker(_prs_record(home, "running"), "running", os.getpid())
    _finished_records(home, 300)
    waiting = _prs_record(home, "waiting")
    assert [j.job_id for j in jobs.heavy_jobs_ahead(waiting)] == [running.job_id]
    assert not _takes_turn_within(waiting, 1.0)


def test_the_first_of_many_queued_jobs_still_waits_for_the_running_one(home: Path) -> None:
    running = _as_worker(_prs_record(home, "running"), "running", os.getpid())
    queued = [_as_worker(_prs_record(home, f"q{n}"), "queued", os.getpid()) for n in range(205)]
    assert [j.job_id for j in jobs.heavy_jobs_ahead(queued[0])] == [running.job_id]
    assert len(jobs.heavy_jobs_ahead(queued[-1])) == 205
    assert {j.job_id for j in jobs.active_jobs()} == {running.job_id, *(q.job_id for q in queued)}


def test_finding_the_active_jobs_reads_no_finished_record(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """History must not slow the queue: with 2,000 finished jobs it reads the active ones only."""
    running = _as_worker(_prs_record(home, "running"), "running", os.getpid())
    _finished_records(home, 2000)
    waiting = _prs_record(home, "waiting")
    read: list[str] = []
    real = turn.read_record
    monkeypatch.setattr(turn, "read_record", lambda directory: read.append(directory.name) or real(directory))
    assert [j.job_id for j in jobs.heavy_jobs_ahead(waiting)] == [running.job_id]
    assert set(read) == {running.job_id, waiting.job_id}
    index = turn.active_index(jobs.jobs_dir())
    assert {entry.name for entry in index.iterdir()} == {running.job_id, waiting.job_id}


def test_an_installation_with_jobs_from_before_the_index_still_sees_its_active_ones(home: Path) -> None:
    running = _as_worker(_prs_record(home, "running"), "running", os.getpid())
    _finished_records(home, 3)
    index = turn.active_index(jobs.jobs_dir())
    for entry in index.iterdir():
        entry.unlink()
    index.rmdir()                                                        # as before the index existed
    assert [j.job_id for j in jobs.active_jobs()] == [running.job_id]
    assert {entry.name for entry in index.iterdir()} == {running.job_id}


def test_the_index_follows_a_job_from_recorded_to_ended(home: Path) -> None:
    record = _prs_record(home, "one")
    index = turn.active_index(jobs.jobs_dir())
    assert (index / record.job_id).exists()
    record.status = "running"
    jobs.save_job(record)
    assert (index / record.job_id).exists()
    assert jobs.cancel_job(record.job_id).status == "canceled"
    assert not (index / record.job_id).exists() and jobs.active_jobs() == []


def test_a_person_whose_step_a_stop_interrupted_is_stopped_not_failed(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A stop reaches the step as an exception, and the worker, still alive, records that person as failed: a run
    stopped on a whole genome stood on the page as "failed" in red (2026-12-26). A failure from before the stop stays."""
    record = _prs_record(home, "one")
    record.status = "running"
    record.samples = [record.samples[0].model_copy(update=changed) for changed in
                      ({"status": "failed", "error": "its own reason"}, {"status": "running"}, {"status": "queued"})]
    jobs.save_job(record)

    class Interrupted:
        """The worker's process, which writes what it caught before it ends."""

        def children(self, recursive: bool) -> list["Interrupted"]:
            return []

        def terminate(self) -> None:
            record.samples[1].status, record.samples[1].error = "failed", "step: DagsterExecutionInterruptedError"
            record.status, record.error = "failed", "step: DagsterExecutionInterruptedError"
            jobs.save_job(record)

    monkeypatch.setattr(turn, "may_signal", lambda directory, raw: Interrupted())
    monkeypatch.setattr(jobs.psutil, "wait_procs", lambda procs, timeout: (procs, []))
    stopped = jobs.cancel_job(record.job_id)
    assert (stopped.status, stopped.error) == ("canceled", None)
    assert [(s.status, s.error) for s in stopped.samples] == [("failed", "its own reason"), ("canceled", None), ("canceled", None)]


def test_a_stop_returns_only_once_a_worker_that_had_to_be_killed_is_gone(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A worker that ignores the request to stop is killed, which takes a moment on a busy machine. The stop returned
    before that: the job was written as stopped while its worker lived (the report seat, 2026-12-29)."""
    record = _prs_record(home, "one")
    record.status = "running"
    jobs.save_job(record)
    deaf = subprocess.Popen(
        [sys.executable, "-c", "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(1, flush=True); time.sleep(120)"],
        stdout=subprocess.PIPE)
    assert deaf.stdout.readline().strip() == b"1"                       # it ignores the request from here on
    alive_when_written: list[bool] = []
    write, kill = turn.write_record, psutil.Process.kill
    monkeypatch.setattr(turn, "may_signal", lambda directory, raw: psutil.Process(deaf.pid))
    monkeypatch.setattr(psutil.Process, "kill", lambda proc: threading.Timer(1.0, kill, [proc]).start())
    monkeypatch.setattr(turn, "write_record", lambda *args: (alive_when_written.append(psutil.pid_exists(deaf.pid)), write(*args)))
    try:
        assert jobs.cancel_job(record.job_id).status == "canceled"
    finally:
        deaf.kill()
        deaf.wait(timeout=10)
    assert alive_when_written == [False]


def test_the_waiting_process_loads_none_of_the_heavy_libraries() -> None:
    """A job that waits must cost almost nothing: what waits is `lite_mcp.turn`, which imports the standard
    library and psutil only."""
    listed = subprocess.run(
        [sys.executable, "-c", "import sys, just_dna_pipelines.lite_mcp.turn\n"
                               "print(sorted(m for m in sys.modules if m.split('.')[0] in "
                               "('polars', 'dagster', 'pydantic', 'just_prs', 'duckdb', 'eliot', 'pyarrow', 'numpy')))"],
        capture_output=True, text=True, check=True)
    assert listed.stdout.strip() == "[]"


def test_a_queued_job_s_process_is_small_until_its_turn_comes(home: Path) -> None:
    """Measured before: a worker that waited after its imports held about 310 MiB and 21 threads."""
    a, b = _spawn(home, "a"), _spawn(home, "b")
    try:
        _wait(lambda: _gate(home, a, "started").exists() and jobs.read_job(b).queue_position == 1,
              "the first scores and the second waits", [a, b])
        time.sleep(1.0)                                                  # whatever it would import, it has by now
        waiting = psutil.Process(jobs.worker_pid(jobs.read_job(b)))
        if sys.platform != "win32":      # the job that runs lets the page and other programs go first
            assert psutil.Process(jobs.worker_pid(jobs.read_job(a))).nice() == max(turn.HEAVY_NICENESS, os.nice(0))
        rss_mib, threads = waiting.memory_info().rss / 2**20, waiting.num_threads()
        print(f"a waiting job: {rss_mib:.0f} MiB, {threads} thread(s)")
        assert rss_mib < 64 and threads == 1
        _gate(home, a, "go").touch()
        _gate(home, b, "go").touch()
        _wait(lambda: all(_status(i) not in jobs.ACTIVE for i in (a, b)), "both end", [a, b])
        assert waiting.pid == jobs.read_job(b).pid                       # the waiter became the worker
    finally:
        _stop([a, b])
    assert [_status(i) for i in (a, b)] == ["succeeded"] * 2


def _bystander() -> subprocess.Popen:
    """A process of ours that is no job's worker, standing for the program a recycled pid now belongs to."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])


def test_a_stale_record_whose_pid_passed_to_another_program_neither_holds_the_queue_nor_gets_it_killed(
        home: Path) -> None:
    bystander = _bystander()
    try:
        started_then = psutil.Process(bystander.pid).create_time() - 3600      # the worker died an hour before it
        stale = _as_worker(_prs_record(home, "stale"), "running", bystander.pid, started_then)
        assert not jobs.worker_alive(stale)
        waiting = _prs_record(home, "waiting")
        assert _takes_turn_within(waiting, 5.0)                           # it once waited for ever
        ended = jobs.read_job(stale.job_id)
        assert ended.status == "failed" and "exited without finishing" in ended.error

        again = _as_worker(_prs_record(home, "stale-again"), "running", bystander.pid, started_then)
        assert jobs.cancel_job(again.job_id).status == "canceled"
        assert bystander.poll() is None                                   # the other program was not touched
    finally:
        bystander.kill()
        bystander.wait()


def test_a_live_process_that_started_when_the_record_says_but_was_not_started_for_the_job_is_never_signalled(
        home: Path) -> None:
    """The second proof before a signal: the command line names the job. The pid and start time alone are this
    test process's own, which a cancel must not kill either."""
    bystander = _bystander()
    try:
        record = _as_worker(_prs_record(home, "claimed"), "running", bystander.pid)
        assert jobs.worker_alive(record)                                  # same pid, same start: it counts as alive
        assert turn.may_signal(jobs.job_dir(record.job_id), record.model_dump(mode="json")) is None
        assert jobs.cancel_job(record.job_id).status == "canceled"
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()


def test_a_record_without_a_start_time_is_believed_only_when_the_process_names_the_job(home: Path) -> None:
    """Records written before the start time was kept: the pid alone is not proof."""
    bystander = _bystander()
    try:
        record = _prs_record(home, "old-style")
        record.status, record.pid = "running", bystander.pid
        jobs.save_job(record)
        assert not jobs.worker_alive(record)
        assert jobs.reconcile(jobs.read_job(record.job_id)).status == "failed"
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()
