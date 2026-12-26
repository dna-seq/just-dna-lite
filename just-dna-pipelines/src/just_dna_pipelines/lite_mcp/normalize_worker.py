"""The process that reads samples' files: ``python -m just_dna_pipelines.lite_mcp.normalize_worker <job_dir>``.

Every analysis works on a sample's normalized parquet, never on its VCF. The app makes it as soon as a file arrives (an
upload, a download, a Zenodo import), so a new sample does not sit there waiting to be told (Anton, 2026-12-26: "I
uploaded several other samples and I do not see anything happening"); the old web UI did the same. Each sample is a run of
``normalize_vcf_job`` with its id on the sample's entry. The sequencing quality is read right after, while the file is at
hand, so the page has it at once.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from eliot import start_action, write_traceback

from just_dna_pipelines.annotation.normalization import PROGRESS_STEPS
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.lite_mcp.dagster_run import RunOutcome, end_job, open_instance, read_file, work_through
from just_dna_pipelines.lite_mcp.jobs import JobRecord, Progress, SampleRun, read_job_at, save_job
from just_dna_pipelines.lite_mcp.sample_qc import sample_qc
from just_dna_pipelines.runtime import load_env


def run_normalize(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    """Read the file of each of the job's samples, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "normalize":
        raise ValueError(f"job {record.job_id} is not a file reading")
    instance = instance or open_instance()

    def work(sample: SampleRun) -> RunOutcome:
        outcome = read_file(record, sample, instance)
        if outcome.status == "succeeded":
            sample_id = sample.sample_id or sample.requested
            sample.progress = Progress(done=PROGRESS_STEPS - 1, total=PROGRESS_STEPS, unit="steps", doing="Counting what is there")
            save_job(record)
            try:
                sample_qc(sample_id, get_user_output_dir() / sample_id)
            except Exception:  # noqa: BLE001 - the file is read; the page computes its quality when asked, and says why not
                write_traceback()
        return outcome

    with start_action(action_type="normalize_worker:run", job_id=record.job_id, samples=len(record.samples)):
        work_through(record, work)
        return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_normalize(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
