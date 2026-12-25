"""Starting the reading of samples' files (a job of kind ``normalize``, ``lite_mcp.normalize_worker``)."""

from __future__ import annotations

from eliot import write_traceback

from just_dna_pipelines.lite_mcp import jobs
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


def read_new_files(user: str, sample_ids: list[str]) -> None:
    """Start reading files that have just arrived. They are on this machine whatever happens here: a worker that cannot
    be started is logged, its job says so, and the page offers to read the file."""
    try:
        jobs.create_normalize_job(user, sample_ids)
    except OSError:
        write_traceback()
