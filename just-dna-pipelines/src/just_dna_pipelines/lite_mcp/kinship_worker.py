"""The process that runs one kinship job: ``python -m just_dna_pipelines.lite_mcp.kinship_worker <job_dir>``.

A kinship job estimates how every two of a cohort's people are related (`kinship.cohort_kinship`): each sample's
normalized file is read once (seconds for a genome) and each pair is stored beside the samples, where the route
and the comparison report read it. Like the other workers it owns ``job.json``. A member is ``succeeded`` when
every pair it is in was estimated; one with a pair that could not be assessed says which and why, and the job is
then ``partial``.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.kinship import cohort_kinship
from just_dna_pipelines.lite_mcp.jobs import JobRecord, cancel_marker, read_job_at, save_job, utc_now
from just_dna_pipelines.runtime import load_env


def run_kinship(job_dir: Path) -> JobRecord:
    """Estimate the job's pairs, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "kinship" or record.kinship is None:
        raise ValueError(f"job {record.job_id} is not a kinship job")
    request = record.kinship
    record.pid = os.getpid()
    record.status = "running"
    record.started_at = utc_now()
    run_samples = [s for s in record.samples if s.status != "skipped"]
    for sample in run_samples:
        sample.status = "running"
        sample.started_at = record.started_at
    save_job(record)

    with start_action(action_type="kinship_worker:run", job_id=record.job_id, samples=len(request.sample_ids)):
        if cancel_marker(job_dir).exists():
            for sample in run_samples:
                sample.status = "canceled"
            record.status = "canceled"
        else:
            try:
                pairs = cohort_kinship([Path(d) for d in request.sample_dirs], names=request.sample_ids,
                                       species=request.species, force=request.force)
            except Exception as exc:  # the job must end with its reason, never stay "running"
                traceback.print_exc()
                for sample in run_samples:
                    sample.status = "failed"
                record.status = "failed"
                record.error = f"{type(exc).__name__}: {exc}"
            else:
                unassessed: dict[str, list[str]] = {}
                for pair in pairs:
                    if pair.status != "computed":
                        unassessed.setdefault(pair.a, []).append(f"with {pair.b}: {pair.reason}")
                        unassessed.setdefault(pair.b, []).append(f"with {pair.a}: {pair.reason}")
                for sample in run_samples:
                    sample.status = "succeeded"
                    why = unassessed.get(sample.requested)
                    sample.error = "not assessed " + "; ".join(why) if why else None
                record.status = "partial" if any(s.error for s in record.samples) else "succeeded"
    finished = utc_now()
    for sample in run_samples:
        sample.finished_at = finished
    record.finished_at = finished
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    run_kinship(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
