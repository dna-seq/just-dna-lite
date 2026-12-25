"""The process that runs one PRS job: ``python -m just_dna_pipelines.lite_mcp.prs_worker <job_dir>``.

A PRS job scores PGS Catalog ids for each of a cohort's people (RM20 part d; Anton, 2026-12-21: a cohort has the
same parts as a sample, its polygenic scores among them). Each person is a Dagster run of ``score_prs_job``
(``annotation.prs_assets``), whose id is on that person's entry; the scores go to one cache file per score beside the
sample, so a person already scored for an id is not scored again, a job stopped halfway keeps its finished chunks, and
two cohorts never overwrite each other. The job waits its turn among the heavy jobs first (`lite_mcp.turn`, before
this module is imported). Scoring takes about 1.5 s for a small score and 8 s for a genome-wide one once its file is
cached (2026-12-25), hence a worker. Like the other workers it owns ``job.json``; each person is an entry, so one that
fails names its reason and the rest go on.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from eliot import start_action

from just_dna_pipelines.annotation.prs_assets import PRS_ASSET, PRS_JOB, prs_run_config
from just_dna_pipelines.annotation.run_progress import ProgressListener
from just_dna_pipelines.lite_mcp.dagster_run import end_job, open_instance, run_each_sample
from just_dna_pipelines.lite_mcp.jobs import JobRecord, Progress, SampleRun, read_job_at, save_job
from just_dna_pipelines.runtime import load_env


def run_prs(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    """Score the job's ids for each of its samples, recording each state change in its ``job.json``: a sample's
    `progress` moves after every chunk of ids (`score_ids_cached`), each chunk cached before the next starts."""
    record = read_job_at(job_dir)
    if record.kind != "prs" or record.prs is None:
        raise ValueError(f"job {record.job_id} is not a PRS job")
    request = record.prs

    def progress_of(sample: SampleRun) -> ProgressListener:
        def write(done: int, total: int, _doing: Optional[str] = None) -> None:
            sample.progress = Progress(done=done, total=total)
            save_job(record)
        return write

    with start_action(action_type="prs_worker:run", job_id=record.job_id, pgs_ids=request.pgs_ids):
        run_each_sample(record, instance or open_instance(), job=PRS_JOB, asset=PRS_ASSET, listener=progress_of,
                        run_configs=[prs_run_config(request.pgs_ids, folder) for folder in request.sample_dirs], read_first=True)
        return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_prs(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
