"""The process that runs one PRS job: ``python -m just_dna_pipelines.lite_mcp.prs_worker <job_dir>``.

A PRS job scores PGS Catalog ids for each of a cohort's people (RM20 part d; Anton, 2026-12-21: a cohort has the
same parts as a sample, its polygenic scores among them). Each person is read against their own inferred
superpopulation (`sample_ancestry`, cached beside the sample; EUR when inconclusive, as the report does) and each
score is cached in its own file (`module_prs.score_ids_cached`), so a person already scored for an id is not scored
again and two cohorts never overwrite each other. Scoring is about 40 s a score uncached, hence a worker. Like the
other workers it owns ``job.json``; each person is an entry, so one that fails names its reason and the rest go on.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.annotation.module_prs import score_ids_cached
from just_dna_pipelines.lite_mcp.jobs import JobRecord, cancel_marker, read_job_at, save_job, utc_now
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.sample_ancestry import sample_ancestry, usable_superpopulation

DEFAULT_ANCESTRY = "EUR"


def run_prs(job_dir: Path) -> JobRecord:
    """Score the job's ids for each of its samples, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "prs" or record.prs is None:
        raise ValueError(f"job {record.job_id} is not a PRS job")
    request = record.prs
    record.pid = os.getpid()
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)

    with start_action(action_type="prs_worker:run", job_id=record.job_id, pgs_ids=request.pgs_ids):
        # A member skipped when the job was made (a species without polygenic scores) keeps its entry and reason.
        scored_samples = [s for s in record.samples if s.status != "skipped"]
        for sample, folder in zip(scored_samples, request.sample_dirs, strict=True):
            if cancel_marker(job_dir).exists():
                sample.status = "canceled"
                continue
            sample.status = "running"
            sample.started_at = utc_now()
            save_job(record)
            try:
                sample_dir = Path(folder)
                ancestry = usable_superpopulation(sample_ancestry(sample_dir)) or DEFAULT_ANCESTRY
                scored = score_ids_cached(sample_dir, request.pgs_ids, ancestry)
            except Exception as exc:  # one person's failure must not stop the others; each says why
                traceback.print_exc()
                sample.status = "failed"
                sample.error = f"{type(exc).__name__}: {exc}"
            else:
                sample.status = "succeeded"
                sample.error = ("not scored: " + "; ".join(f"{i} ({why})" for i, why in scored.unscored.items())
                                if scored.unscored else None)
            sample.finished_at = utc_now()
            save_job(record)

    outcomes = {s.status for s in scored_samples}
    if outcomes == {"succeeded"}:
        # A requested score that could not be computed makes the job partial, not a success (the review, 2026-12-22).
        # So does a member skipped from the start: the job did not score everyone it was asked about.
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
    run_prs(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
