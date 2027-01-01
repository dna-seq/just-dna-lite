"""The process that fetches the human conversion data: ``python -m just_dna_pipelines.lite_mcp.conversion_data_worker <job_dir>``.

It mostly waits for the network, so like a download it takes no turn in the queue of heavy jobs and makes no Dagster run.
A stop ends it at once and leaves no half file; run again, it fetches only what is still missing. When the data is in place
it starts a reading of every file that waited for it.
"""

from __future__ import annotations

import signal
import sys
from pathlib import Path

from eliot import start_action, write_traceback

from just_dna_pipelines.annotation.liftover import ConversionStep, default_liftover_inputs, fetch_for_app
from just_dna_pipelines.lite_mcp.conversion_data import waiting_files
from just_dna_pipelines.lite_mcp.jobs import JobRecord, Progress, cancel_marker, read_job_at, save_job, utc_now
from just_dna_pipelines.lite_mcp.reading import read_new_files
from just_dna_pipelines.runtime import load_env


def run_conversion_data(job_dir: Path) -> JobRecord:
    record = read_job_at(job_dir)
    if record.kind != "conversion_data":
        raise ValueError(f"job {record.job_id} does not fetch the conversion data")
    [entry] = record.samples
    record.status = entry.status = "running"
    record.started_at = entry.started_at = utc_now()
    save_job(record)

    def on_step(step: ConversionStep) -> None:
        record.step = step.doing
        entry.progress = Progress(done=step.done_bytes // 1_000_000, total=step.total_bytes // 1_000_000, unit="MB")
        save_job(record)

    with start_action(action_type="conversion_data_worker:run", job_id=record.job_id):
        try:
            fetch_for_app(default_liftover_inputs(), on_step)
        except Exception as exc:  # noqa: BLE001 - whatever stopped it, the person is told and can try again
            write_traceback()
            record.status = entry.status = "canceled" if cancel_marker(job_dir).exists() else "failed"
            record.error = entry.error = None if record.status == "canceled" else (
                f"The conversion data could not be put in place ({type(exc).__name__}: {exc}). What had arrived whole is kept; "
                "try again.")
        else:
            record.status = entry.status = "succeeded"
    record.step = None
    record.finished_at = entry.finished_at = utc_now()
    save_job(record)
    if record.status == "succeeded":
        for user, sample_ids in waiting_files().items():
            read_new_files(user, sample_ids)
    return record


def main(job_dir: Path) -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # a stop unwinds, so the half file goes too
    load_env()
    run_conversion_data(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
