"""A job's turn among the heavy jobs, and the small process that waits for it.

Every worker is started as ``python -m just_dna_pipelines.lite_mcp.turn <worker module> <job_dir>``
(`jobs._spawn_worker`). This module waits for the job's turn and only then imports and runs the worker module in
the same process, so the pid recorded for the job stays the worker's.

**It imports nothing heavy, and must stay that way**: the standard library and psutil only, job records read as
plain JSON. A worker that waited after importing Polars, just-prs, Dagster and the pipelines held about 310 MiB and
21 threads while it did nothing, so a hundred queued jobs were 30 GB of idle interpreters, the overflow the queue
exists to prevent (the review of 2026-12-25). `lite_mcp.jobs` holds the typed side of the same records and calls
the functions here, so there is one rule.

The rule: a job of a kind in `HEAVY_KINDS` starts when fewer than `max_heavy_jobs()` heavy jobs are ahead of it,
those running and those recorded earlier that still wait. Until then it stays `queued` and its place is written to
its ``job.json`` (`queue_position`, `queued_behind`).

**Active jobs are found through an index, never by reading every record**: ``<jobs>/../active_jobs/<job id>``,
an empty file kept by `mark` on every save of a record (`jobs.save_job`). The queue reads only the jobs listed
there, so it sees every active job however many there are and does not slow down as finished jobs pile up.

**A worker is known by its pid and the moment that process started**, never by the pid alone: a pid is reused, and
a stale record whose pid had passed to another program held the queue for ever, and a cancel would have killed
that program. Nothing is signalled unless it is shown to be the job's own worker (`may_signal`).

**A worker that died leaves its Dagster run to be ended by someone else.** `reconcile` notices the death, most often
in the next job's waiting process, which cannot open Dagster. It lists the job in ``<jobs>/../runs_to_close/<job id>``
instead, and the API or the MCP server, which have Dagster loaded, end the run (`server.close_dead_runs`).
"""

from __future__ import annotations

import json
import os
import runpy
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import psutil

ACTIVE: frozenset[str] = frozenset({"queued", "running"})
UNFINISHED_SAMPLE: frozenset[str] = frozenset({"queued", "preparing", "running"})

#: The kinds that wait for a slot, each for what it holds while it runs:
#: `annotation` normalizes a whole-genome VCF (the reason jobs queued in the first place: two at once is how a
#: laptop swaps); `prs` peaks near 3 GB per batch whatever its size (measured, 2026-12-25); `prediction` holds
#: 3.3 GB (KronGenome F) to 7.3 GB (KronGenome 64bp 10x6h, 8.8 GB while its session is first built) and every
#: core it is allowed for about a minute a variant; `vcf_export` reads every call of a genome (it once held 48 GB);
#: `ancestry` and `comparison` each read whole samples and hold a core for minutes; `module_build` resolves a spec
#: against the Ensembl snapshot in DuckDB (not measured: counted as heavy to stay safe).
#: `kinship` reads every member's whole normalized file, one after another, and compares each pair (seconds a
#: genome; its memory is not measured: counted as heavy to stay safe).
#: `normalize` reads a sample's whole file and writes it as parquet, the first step of every annotation.
#: `download` only waits on the network, so it neither waits nor makes another job wait.
HEAVY_KINDS: frozenset[str] = frozenset(
    {"annotation", "comparison", "prs", "prediction", "module_build", "vcf_export", "ancestry", "kinship", "normalize"})
MAX_HEAVY_JOBS_ENV = "JUST_DNA_MAX_HEAVY_JOBS"
DEFAULT_MAX_HEAVY_JOBS = 1
#: How often a waiting job looks again (`JUST_DNA_JOB_POLL_SECONDS` overrides, for tests).
POLL_SECONDS = 3.0
POLL_SECONDS_ENV = "JUST_DNA_JOB_POLL_SECONDS"
#: A job recorded this long ago that still names no worker process has none (the spawn failed between the two
#: writes, or it was recorded by `new_*_job` and never started): it holds no place in the queue.
SPAWN_GRACE_SECONDS = 60.0
#: Two readings of one process's start differ by less than this; a pid reused by another program differs by more.
START_TOLERANCE_SECONDS = 1.0
#: How far below other programs a heavy job runs (POSIX nice; Windows: "below normal"). It still takes every core
#: nobody else wants.
HEAVY_NICENESS = 10
ACTIVE_INDEX_DIRNAME = "active_jobs"
RUNS_TO_CLOSE_DIRNAME = "runs_to_close"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def max_heavy_jobs() -> int:
    """How many heavy jobs may run at once: `JUST_DNA_MAX_HEAVY_JOBS`, at least 1; 1 when unset or not a number."""
    raw = os.environ.get(MAX_HEAVY_JOBS_ENV, "").strip()
    return max(1, int(raw)) if raw.isdigit() else DEFAULT_MAX_HEAVY_JOBS


def _poll_seconds() -> float:
    raw = os.environ.get(POLL_SECONDS_ENV, "").strip()
    return float(raw) if raw.replace(".", "", 1).isdigit() else POLL_SECONDS


# --- Records as plain JSON -------------------------------------------------------------------------------------


def read_record(job_directory: Path) -> dict[str, Any]:
    return json.loads((job_directory / "job.json").read_text(encoding="utf-8"))


def write_record(job_directory: Path, record: dict[str, Any]) -> None:
    """Write a job's record atomically (a temporary file named per call, then a rename) and keep the index of
    active jobs in step with its status."""
    path = job_directory / "job.json"
    job_directory.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    mark(job_directory, record.get("status") in ACTIVE)


# --- The index of active jobs ----------------------------------------------------------------------------------


def active_index(jobs_root: Path) -> Path:
    return jobs_root.parent / ACTIVE_INDEX_DIRNAME


def mark(job_directory: Path, active: bool) -> None:
    """List the job as active, or take it off the list. Called on every save of a record."""
    index = active_index(job_directory.parent)
    entry = index / job_directory.name
    if active:
        if not entry.exists():
            _ensure_index(job_directory.parent)
            entry.touch()
    else:
        entry.unlink(missing_ok=True)


def _ensure_index(jobs_root: Path) -> Path:
    """The index folder, built once from the records themselves for an installation that has jobs from before it
    existed (the one full read of every record; a job active across the upgrade is then still seen)."""
    index = active_index(jobs_root)
    if index.is_dir():
        return index
    building = index.with_name(f".{index.name}.{uuid.uuid4().hex}.tmp")
    building.mkdir(parents=True)
    if jobs_root.is_dir():
        for directory in jobs_root.iterdir():
            if (directory / "job.json").exists() and read_record(directory).get("status") in ACTIVE:
                (building / directory.name).touch()
    try:
        building.rename(index)
    except OSError:                       # another process built it at the same moment: its listing stands
        for entry in building.iterdir():
            (index / entry.name).touch()
            entry.unlink()
        building.rmdir()
    return index


def active_records(jobs_root: Path) -> list[tuple[Path, dict[str, Any]]]:
    """Every active job, each reconciled first (a job whose worker is gone is failed and leaves the list).
    Reads only the jobs the index names: the number of finished jobs does not matter."""
    found: list[tuple[Path, dict[str, Any]]] = []
    for entry in sorted(_ensure_index(jobs_root).iterdir()):
        directory = jobs_root / entry.name
        if not (directory / "job.json").exists():
            entry.unlink(missing_ok=True)             # the job was deleted
            continue
        record = reconcile(directory)
        if record.get("status") in ACTIVE:
            found.append((directory, record))
        else:
            entry.unlink(missing_ok=True)             # finished by a writer that did not go through `mark`
    return found


# --- Runs nobody ended -----------------------------------------------------------------------------------------


def runs_to_close(jobs_root: Path) -> Path:
    """The folder naming the jobs whose worker died with a Dagster run on the record, one empty file each, until
    `server.close_dead_runs` has ended those runs. Finding none costs one look at a folder, never Dagster."""
    return jobs_root.parent / RUNS_TO_CLOSE_DIRNAME


def run_ids(record: dict[str, Any]) -> list[str]:
    """The Dagster runs a job names: its own and its samples'. One named in advance may never have been made."""
    named = [record.get("run_id"), *(sample.get("run_id") for sample in record.get("samples", []))]
    return [run_id for run_id in named if run_id]


# --- Whose process is it ---------------------------------------------------------------------------------------


def process_started(pid: int) -> Optional[float]:
    """When the process with this pid started, as psutil reads it on this system; None when there is none."""
    try:
        return psutil.Process(pid).create_time()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def worker_identity(job_directory: Path, record: dict[str, Any]) -> tuple[Optional[int], Optional[float]]:
    """The job's worker as recorded: its pid and when that process started. From the record once the worker has
    written itself there, else from ``worker.pid``, which the server writes right after spawning."""
    if record.get("pid") is not None:
        return int(record["pid"]), record.get("pid_started")
    path = job_directory / "worker.pid"
    if not path.exists():
        return None, None
    parts = path.read_text(encoding="utf-8").split()
    if not parts:
        return None, None
    return int(parts[0]), float(parts[1]) if len(parts) > 1 else None


def _names_job(proc: psutil.Process, job_directory: Path) -> bool:
    """Whether the process was started for this job: its command line carries the job's folder, as every worker's
    does (``python -m ... <job_dir>``)."""
    try:
        return any(job_directory.name in argument for argument in proc.cmdline())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def worker_alive(job_directory: Path, record: dict[str, Any]) -> bool:
    """Whether the job's own worker is running: a live process with the recorded pid **that started when the
    record says**. A record without a start time (written before it was kept) is believed only when the process's
    command line names the job."""
    pid, started = worker_identity(job_directory, record)
    if pid is None or not psutil.pid_exists(pid):
        return False
    try:
        proc = psutil.Process(pid)
        if proc.status() == psutil.STATUS_ZOMBIE:
            return False
        if started is None:
            return _names_job(proc, job_directory)
        return abs(proc.create_time() - started) < START_TOLERANCE_SECONDS
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def may_signal(job_directory: Path, record: dict[str, Any]) -> Optional[psutil.Process]:
    """The job's worker process when it is shown to be ours twice over (it started when the record says, and its
    command line names the job), else None: nothing else is ever terminated."""
    pid, _ = worker_identity(job_directory, record)
    if pid is None or not worker_alive(job_directory, record):
        return None
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return None
    return proc if _names_job(proc, job_directory) else None


def reconcile(job_directory: Path) -> dict[str, Any]:
    """The job's record, after marking a job whose worker is gone as failed rather than active for ever, or as
    canceled when it was being stopped. A job that names no worker at all is left as it is (its worker may be about
    to start; `in_queue` stops counting it after `SPAWN_GRACE_SECONDS`). Its Dagster runs are left for
    `server.close_dead_runs`, listed before the record is written: a death between the two is found again."""
    record = read_record(job_directory)
    pid, _ = worker_identity(job_directory, record)
    if record.get("status") not in ACTIVE or pid is None or worker_alive(job_directory, record):
        return record
    record = read_record(job_directory)       # the worker may have finished between the two reads
    if record.get("status") not in ACTIVE:
        return record
    if run_ids(record):
        listed = runs_to_close(job_directory.parent)
        listed.mkdir(parents=True, exist_ok=True)
        (listed / job_directory.name).touch()
    if (job_directory / "cancel").exists():       # whoever stopped it has not written so yet: not a failure
        mark_canceled(record)
        write_record(job_directory, record)
        return record
    record["status"] = "failed"
    record["error"] = record.get("error") or (
        f"worker process {pid} exited without finishing; see {record.get('log_path')}")
    record["finished_at"] = record.get("finished_at") or utc_now()
    record["queue_position"], record["queued_behind"] = None, []
    for sample in record.get("samples", []):
        if sample.get("status") in UNFINISHED_SAMPLE:
            sample["status"] = "failed"
            sample["error"] = sample.get("error") or "worker exited mid-run"
    write_record(job_directory, record)
    return record


# --- The queue -------------------------------------------------------------------------------------------------


def _order(record: dict[str, Any]) -> tuple[datetime, str]:
    """The queue's order: when the job was recorded, the id settling a tie."""
    return datetime.fromisoformat(record["created_at"]), record["job_id"]


def in_queue(job_directory: Path, record: dict[str, Any]) -> bool:
    """Whether an active job holds or awaits a heavy slot: a heavy kind with a worker, or recorded so recently
    that its worker may not have been started yet."""
    if record.get("kind", "annotation") not in HEAVY_KINDS:
        return False
    if worker_identity(job_directory, record)[0] is not None:
        return True
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(record["created_at"])).total_seconds()
    return age < SPAWN_GRACE_SECONDS


def jobs_ahead(job_directory: Path, record: dict[str, Any]) -> list[str]:
    """The ids of the heavy jobs this one waits for, in order: those running, and those recorded before it that
    still wait."""
    mine = _order(record)
    ahead = [other for directory, other in active_records(job_directory.parent)
             if other["job_id"] != record["job_id"] and in_queue(directory, other)
             and (other.get("status") == "running" or _order(other) < mine)]
    return [other["job_id"] for other in sorted(ahead, key=_order)]


def mark_canceled(record: dict[str, Any]) -> None:
    record["status"] = "canceled"
    record["finished_at"] = utc_now()
    record["queue_position"], record["queued_behind"] = None, []
    for sample in record.get("samples", []):
        if sample.get("status") in UNFINISHED_SAMPLE:
            sample["status"] = "canceled"


def take_turn(job_directory: Path) -> bool:
    """Record this process as the job's worker, then wait until the job may start. A heavy job waits while
    `max_heavy_jobs()` or more heavy jobs are ahead of it, writing its place to ``job.json`` whenever it changes;
    any other kind starts at once. False when the job was cancelled while it waited: it is then recorded as
    `canceled` and there is nothing to run."""
    record = read_record(job_directory)
    record["pid"] = os.getpid()
    record["pid_started"] = process_started(os.getpid())
    write_record(job_directory, record)
    if record.get("kind", "annotation") not in HEAVY_KINDS:
        return True
    while True:
        if (job_directory / "cancel").exists():
            mark_canceled(record)
            write_record(job_directory, record)
            return False
        ahead = jobs_ahead(job_directory, record)
        waiting = len(ahead) - max_heavy_jobs() + 1
        position, behind = (waiting, ahead) if waiting > 0 else (None, [])
        if (record.get("queue_position"), record.get("queued_behind") or []) != (position, behind):
            record["queue_position"], record["queued_behind"] = position, behind
            write_record(job_directory, record)
        if position is None:
            return True
        time.sleep(_poll_seconds())


def give_way() -> None:
    """Lower this process's priority, and so that of all it starts, so the page and the person's other programs go first:
    one genome keeps five of twelve cores busy for a minute (measured, 2026-12-26)."""
    if sys.platform == "win32":
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    else:
        os.nice(max(0, HEAVY_NICENESS - os.nice(0)))


def main(worker_module: str, job_directory: Path) -> int:
    """Wait for the job's turn, then become its worker: the worker module is imported only now, in this process."""
    if not take_turn(job_directory):
        return 0
    if read_record(job_directory).get("kind", "annotation") in HEAVY_KINDS:
        give_way()
    sys.argv = [worker_module, str(job_directory)]
    runpy.run_module(worker_module, run_name="__main__", alter_sys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
