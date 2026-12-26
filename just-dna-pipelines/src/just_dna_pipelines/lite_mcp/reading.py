"""Starting the reading of samples' files (a job of kind ``normalize``, ``lite_mcp.normalize_worker``)."""

from __future__ import annotations

import sys
import threading

from eliot import write_traceback

from just_dna_pipelines.lite_mcp import cohorts, jobs
from just_dna_pipelines.lite_mcp.catalog import list_samples
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, listed_sample, parse_sample_id, plain_component
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.prediction_ops import Busy


def being_read() -> set[str]:
    """The samples whose file a job is reading, or will read once its turn comes."""
    return {s.sample_id or s.requested for job in jobs.active_jobs() if job.kind == "normalize"
            for s in job.samples if s.status in ("queued", "preparing", "running")}


def start_reading(user: str, sample_ids: list[str]) -> JobRecord:
    """A job reading these samples' files, leaving out those already being read (`Busy` when that is all of them)."""
    plain_component(user, "user")
    ids = list(dict.fromkeys(sample_ids))
    if not ids:
        raise Invalid("Name at least one sample")
    for sample_id in ids:
        listed_sample(*parse_sample_id(sample_id))
    under_way = being_read()
    wanted = [s for s in ids if s not in under_way]
    if not wanted:
        raise Busy(f"{', '.join(ids)}: already being read")
    return jobs.create_normalize_job(user, wanted)


_starting = threading.Lock()


def start_waiting_files(user: str) -> list[JobRecord]:
    """Read every file of *user*'s folder and cohorts that nothing has read yet, each in a job of its own, so that
    normalizing never waits for a click (Anton, 2026-12-26). A file whose last reading was stopped or failed is left as
    it is: stopping it is how a person pauses it, and the same file would fail the same way."""
    plain_component(user, "user")
    with _starting:         # two windows ask at the same moment
        members = {m for cohort in cohorts.read_cohorts(user).cohorts for m in cohort.members}
        waiting = [s.sample_id for s in list_samples().samples
                   if not s.normalized and s.vcf_path and (s.user == user or s.sample_id in members)]
        if not waiting:
            return []       # the usual case: no job record is read
        busy = {s.sample_id or s.requested for job in jobs.active_jobs() for s in job.samples}
        read: dict[str, bool] = {}      # how the latest reading of each file ended
        for job in reversed(jobs.list_jobs(limit=sys.maxsize)):
            if job.kind == "normalize":
                read.update({s.sample_id or s.requested: s.status == "succeeded" for s in job.samples})
        return [jobs.create_normalize_job(user, [sample_id]) for sample_id in waiting
                if sample_id not in busy and read.get(sample_id, True)]


def read_new_files(user: str, sample_ids: list[str]) -> None:
    """Start reading files that have just arrived. They are on this machine whatever happens here: a worker that cannot
    be started is logged, its job says so, and the page offers to read the file."""
    try:
        jobs.create_normalize_job(user, sample_ids)
    except OSError:
        write_traceback()
