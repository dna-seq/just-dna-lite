"""The process that runs one comparison job: ``python -m just_dna_pipelines.lite_mcp.compare_worker <job_dir>``.

A comparison (RM20, `compare_report.write_comparison`) builds each member's report view model with Polars, about two
minutes on real genomes, so it runs here and never in the process that started it (the API or the MCP server). Like
the annotation worker it owns ``job.json`` for its lifetime. It does not queue behind annotation jobs: it only reads
annotations already written.

A module whose version or digest differs between the members ends the job as ``failed`` with the mismatch as its
error (which module, and each member's version), unless the request allows it.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.annotation.compare_report import ModuleVersionMismatch, write_comparison
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at, save_job, utc_now, take_turn
from just_dna_pipelines.runtime import load_env

MISMATCH_PREFIX = "Module versions differ between samples: "


def run_comparison(job_dir: Path) -> JobRecord:
    """Render the comparison the job at *job_dir* asks for, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "comparison" or record.comparison is None:
        raise ValueError(f"job {record.job_id} is not a comparison job")
    request = record.comparison
    record.pid = os.getpid()
    record.status = "running"
    record.started_at = utc_now()
    for sample in record.samples:
        sample.status = "running"
        sample.started_at = record.started_at
    save_job(record)

    with start_action(action_type="compare_worker:run", job_id=record.job_id, labels=request.labels):
        try:
            path = write_comparison(
                [Path(d) for d in request.sample_dirs],
                request.labels,
                Path(request.out_dir),
                user_name=request.user,
                allow_mismatch=request.allow_mismatch,
            )
        except ModuleVersionMismatch as exc:
            record.status = "failed"
            record.error = (f"{MISMATCH_PREFIX}{exc}. Annotate every sample with the same module versions, "
                            "or compare with allow_mismatch to show the difference in each module's section.")
        except Exception as exc:  # the job must end with the reason, never stay "running"
            traceback.print_exc()
            record.status = "failed"
            record.error = f"{type(exc).__name__}: {exc}"
        else:
            record.status = "succeeded"
            record.output_path = str(path)

    record.finished_at = utc_now()
    for sample in record.samples:
        sample.status = "succeeded" if record.status == "succeeded" else "failed"
        sample.finished_at = record.finished_at
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    if take_turn(job_dir):
        run_comparison(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
