"""The process that runs one VCF export job: ``python -m just_dna_pipelines.lite_mcp.vcf_export_worker <job_dir>``.

It writes a sample's VCF exports (``vcf_export_logic.export_sample_vcfs``, the ``user_vcf_exports`` asset's files)
into ``<sample>/vcf_exports/``. The combined export reads every call of the genome, so it never runs in the API process
(report-ui-builder, 2026-12-22: 48 GB and three minutes there on Anton's genome). Like the other workers it owns
``job.json`` for its lifetime; ``output_path`` is the export folder once written.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.annotation.module_prs import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.vcf_export_logic import VCF_EXPORTS_DIRNAME, export_sample_vcfs
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at, save_job, utc_now, take_turn
from just_dna_pipelines.runtime import load_env


def run_export(job_dir: Path) -> JobRecord:
    """Write the exports the job at *job_dir* asks for, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "vcf_export" or record.vcf_export is None:
        raise ValueError(f"job {record.job_id} is not a VCF export job")
    export = record.vcf_export
    folder = get_user_output_dir() / export.sample_id
    record.pid = os.getpid()
    record.status = "running"
    record.started_at = utc_now()
    entry = record.samples[0]
    entry.status = "running"
    entry.started_at = record.started_at
    save_job(record)
    with start_action(action_type="vcf_export_worker:run", job_id=record.job_id, sample=export.sample_id,
                      combined=export.combined):
        try:
            written = export_sample_vcfs(
                folder / "modules", folder, folder / VCF_EXPORTS_DIRNAME, normalized_parquet=folder / NORMALIZED_PARQUET_NAME,
                modules=export.modules, compression=export.compression, combined=export.combined)
        except Exception as exc:  # the job says why it failed, as every worker's does
            traceback.print_exc()
            entry.status = record.status = "failed"
            entry.error = record.error = f"{type(exc).__name__}: {exc}"
        else:
            entry.status = record.status = "succeeded"
            record.output_path = str(folder / VCF_EXPORTS_DIRNAME)
            print("; ".join(f"{w.name}: {w.rows} variants" for w in written), flush=True)
    entry.finished_at = record.finished_at = utc_now()
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    if take_turn(job_dir):
        run_export(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
