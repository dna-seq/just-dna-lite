"""The process that runs one ancestry job: ``python -m just_dna_pipelines.lite_mcp.ancestry_worker <job_dir>``.

An ancestry job runs the named models (`ancestry.run_models`, RM23) for one sample or for each of a cohort's
people. A genome takes about a minute for the three models and many minutes with a mixture's bootstrap
intervals, hence a worker. It is also the process that downloads a model's published files when they are not on
this machine yet (`run_models(fetch_missing=True)`); the HTTP API's process never does. Like the other workers it owns ``job.json``; each person is an entry, so one that
fails names its reason and the rest go on. A model that gave no answer for a person (``not_assessed``) is named
in that person's entry with why, and makes the job ``partial``: it did not compute everything it was asked for.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.ancestry.compute import run_models
from just_dna_pipelines.lite_mcp.jobs import JobRecord, cancel_marker, read_job_at, save_job, utc_now
from just_dna_pipelines.runtime import load_env


def run_ancestry(job_dir: Path) -> JobRecord:
    """Run the job's models for each of its samples, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "ancestry" or record.ancestry is None:
        raise ValueError(f"job {record.job_id} is not an ancestry job")
    request = record.ancestry
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)

    with start_action(action_type="ancestry_worker:run", job_id=record.job_id, models=request.model_ids):
        # A member skipped when the job was made (another species, not prepared) keeps its entry and reason.
        run_samples = [s for s in record.samples if s.status != "skipped"]
        for sample, folder, species, declared in zip(run_samples, request.sample_dirs, request.species,
                                                     request.declared_builds, strict=True):
            if cancel_marker(job_dir).exists():
                sample.status = "canceled"
                continue
            sample.status = "running"
            sample.started_at = utc_now()
            save_job(record)
            try:
                records = run_models(Path(folder), request.model_ids, species=species, declared_build=declared,
                                     intervals=request.intervals, fetch_missing=True)
            except Exception as exc:  # one person's failure must not stop the others; each says why
                traceback.print_exc()
                sample.status = "failed"
                sample.error = f"{type(exc).__name__}: {exc}"
            else:
                unassessed = {r.model: r.reason for r in records if r.status != "computed"}
                sample.status = "succeeded"
                sample.error = ("not assessed: " + "; ".join(f"{m} ({why})" for m, why in unassessed.items())
                                if unassessed else None)
            sample.finished_at = utc_now()
            save_job(record)

    outcomes = {s.status for s in run_samples}
    if outcomes == {"succeeded"}:
        # A model that gave no answer, or a member skipped from the start, makes the job partial, not a success.
        record.status = "partial" if any(s.error for s in record.samples) else "succeeded"
    elif "succeeded" in outcomes:
        record.status = "partial"
    elif "canceled" in outcomes:
        record.status = "canceled"
    else:
        record.status = "failed"
        record.error = "; ".join(f"{s.requested}: {s.error}" for s in record.samples if s.error)
    record.finished_at = utc_now()
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    run_ancestry(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
