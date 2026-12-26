"""The process that runs one kinship job: ``python -m just_dna_pipelines.lite_mcp.kinship_worker <job_dir>``.

A kinship job estimates how every two of a cohort's people are related (`kinship.cohort_kinship`): each sample's
normalized file is read once (seconds for a genome) and each pair is stored beside the samples, where the route
and the comparison report read it. It is one Dagster run for the whole group (``estimate_kinship_job``,
``annotation.kinship_assets``), so the run id is the job's own. Like the other workers it owns ``job.json``. A member
is ``succeeded`` when every pair it is in was estimated; one with a pair that could not be assessed says which and
why, and the job is then ``partial``. A member whose file nothing has read yet is read first; one whose file cannot be
read is ``failed`` with the reason and left out of the group.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from eliot import start_action

from just_dna_pipelines.annotation.compare_assets import comparison_partition_key
from just_dna_pipelines.annotation.kinship_assets import (
    KINSHIP_ASSET,
    KINSHIP_JOB,
    UNASSESSED_PAIRS_KEY,
    kinship_run_config,
    user_kinship_partitions,
)
from just_dna_pipelines.lite_mcp.dagster_run import end_job, execute_run, open_instance, read_file_first
from just_dna_pipelines.lite_mcp.jobs import JobRecord, cancel_marker, job_dir_of, read_job_at, save_job, utc_now
from just_dna_pipelines.runtime import load_env


def read_members(record: JobRecord, instance: DagsterInstance) -> list[int]:
    """Read the files nothing has read yet; the places, among the job's people, of those that can be compared."""
    ready: list[int] = []
    for i, sample in enumerate(s for s in record.samples if s.status != "skipped"):
        if cancel_marker(job_dir_of(record)).exists():
            break
        unread = read_file_first(record, sample, instance)
        # The reading's run is the entry's only when it is what went wrong: the pairs are the job's own run.
        sample.run_id, sample.status = None, "running"
        if unread is None:
            ready.append(i)
        else:
            sample.run_id, sample.status, sample.error, sample.finished_at = unread.run_id, unread.status, unread.error, utc_now()
        save_job(record)
    return ready


def run_kinship(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    """Estimate the job's pairs, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "kinship" or record.kinship is None:
        raise ValueError(f"job {record.job_id} is not a kinship job")
    request = record.kinship
    instance = instance or open_instance()
    samples = [s for s in record.samples if s.status != "skipped"]
    record.status = "running"
    record.started_at = utc_now()
    for sample in samples:
        sample.started_at = record.started_at
    save_job(record)
    ready = read_members(record, instance)
    if cancel_marker(job_dir).exists():
        record.status = "canceled"
        for sample in samples:
            sample.status = "canceled"
    elif len(ready) < 2:
        record.status = "failed"
        record.error = "Relatedness needs two people whose files can be read. " + "; ".join(
            f"{s.requested}: {s.error}" for s in samples if s.error)
        for i in ready:
            samples[i].status = "failed"
    else:
        everyone = samples
        samples = [everyone[i] for i in ready]
        request = request.model_copy(update={name: [getattr(request, name)[i] for i in ready]
                                             for name in ("sample_ids", "sample_dirs", "species")})
        record.run_id = str(uuid.uuid4())
        save_job(record)
        with start_action(action_type="kinship_worker:run", job_id=record.job_id, samples=len(request.sample_ids)):
            outcome = execute_run(
                record, instance, job=KINSHIP_JOB, asset=KINSHIP_ASSET,
                partitions=user_kinship_partitions,
                partition_key=comparison_partition_key(request.user, request.sample_ids),
                run_config=kinship_run_config(request.sample_ids, request.sample_dirs, request.species, request.force),
                run_id=record.run_id)
        record.run_id, record.error, record.steps = outcome.run_id, outcome.error, outcome.steps
        unassessed: dict[str, list[str]] = {}
        for a, b, reason in outcome.metadata.get(UNASSESSED_PAIRS_KEY, []):
            unassessed.setdefault(a, []).append(f"with {b}: {reason}")
            unassessed.setdefault(b, []).append(f"with {a}: {reason}")
        for sample in samples:
            sample.status = outcome.status
            why = unassessed.get(sample.requested)
            sample.error = "not assessed " + "; ".join(why) if why else None
        record.status = "partial" if outcome.status == "succeeded" and any(s.error for s in record.samples) else outcome.status
    finished = utc_now()
    for sample in samples:
        sample.finished_at = finished
    return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_kinship(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
