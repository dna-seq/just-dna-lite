"""The process that runs one PRS job: ``python -m just_dna_pipelines.lite_mcp.prs_worker <job_dir>``.

A PRS job scores PGS Catalog ids for each of a cohort's people (RM20 part d; Anton, 2026-12-21: a cohort has the
same parts as a sample, its polygenic scores among them). Each person is read against their own inferred
superpopulation (`sample_ancestry`, cached beside the sample; EUR when inconclusive, as the report does) and each
score is cached in its own file (`module_prs.score_ids_cached`, in chunks of `prs_files.prs_chunk_size()` ids), so a
person already scored for an id is not scored again, a job stopped halfway keeps its finished chunks, and two cohorts
never overwrite each other. The job waits its turn among the heavy jobs first (`lite_mcp.turn`, before this module is imported). Scoring takes about
1.5 s for a small score and 8 s for a genome-wide one once its file is cached (2026-12-25), hence a worker. Like the
other workers it owns ``job.json``; each person is an entry, so one that fails names its reason and the rest go on.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Optional

from eliot import start_action

from just_dna_pipelines.annotation.module_prs import ProgressCallback, Scorer, score_ids_cached
from just_dna_pipelines.lite_mcp.jobs import (
    JobRecord,
    Progress,
    SampleRun,
    cancel_marker,
    read_job_at,
    save_job,
    utc_now,
)
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.sample_ancestry import sample_ancestry, usable_superpopulation

DEFAULT_ANCESTRY = "EUR"


def run_prs(job_dir: Path, scorer: Optional[Scorer] = None) -> JobRecord:
    """Score the job's ids for each of its samples, recording each state change in its ``job.json``: a sample's
    `progress` moves after every chunk of ids (`score_ids_cached`), each chunk cached before the next starts."""
    record = read_job_at(job_dir)
    if record.kind != "prs" or record.prs is None:
        raise ValueError(f"job {record.job_id} is not a PRS job")
    request = record.prs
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
                scored = score_ids_cached(sample_dir, request.pgs_ids, ancestry, scorer,
                                          on_progress=_progress_writer(record, sample))
            except Exception as exc:  # one person's failure must not stop the others; each says why
                traceback.print_exc()
                sample.status = "failed"
                sample.error = f"{type(exc).__name__}: {exc}"
            else:
                # Nothing scored and scoring itself failed: the sample failed. Otherwise it is done, and what it
                # lacks is named, the scorer's own answers apart from the failures.
                sample.status = "failed" if scored.failed and not scored.rows else "succeeded"
                sample.error = "; ".join(filter(None, [
                    "not scored: " + "; ".join(f"{i} ({why})" for i, why in scored.unscored.items())
                    if scored.unscored else "",
                    "scoring failed: " + "; ".join(f"{i} ({why})" for i, why in scored.failed.items())
                    if scored.failed else ""])) or None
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


def _progress_writer(record: JobRecord, sample: SampleRun) -> ProgressCallback:
    """Write a sample's progress to the job as scoring reports it."""
    def write(done: int, total: int) -> None:
        sample.progress = Progress(done=done, total=total)
        save_job(record)
    return write


def main(job_dir: Path) -> int:
    load_env()
    run_prs(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
