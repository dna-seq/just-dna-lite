"""The process that runs one VCF export job: ``python -m just_dna_pipelines.lite_mcp.vcf_export_worker <job_dir>``.

It executes ``export_vcf_job`` (the ``user_vcf_exports`` asset, ``annotation.vcf_export_assets``) for the job's sample,
which writes its files into ``<sample>/vcf_exports/``; the run's id is on the sample's entry. The combined export reads
every call of the genome, so it never runs in the API process (report-ui-builder, 2026-12-22: 48 GB and three minutes
there on Anton's genome). Like the other workers it owns ``job.json`` for its lifetime; ``output_path`` is the export
folder once written.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from eliot import start_action

from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.vcf_export_assets import VCF_EXPORT_ASSET, VCF_EXPORT_JOB, vcf_export_run_config
from just_dna_pipelines.annotation.vcf_export_logic import VCF_EXPORTS_DIRNAME
from just_dna_pipelines.lite_mcp.dagster_run import end_job, open_instance, run_each_sample
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at
from just_dna_pipelines.runtime import load_env


def run_export(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    """Write the exports the job at *job_dir* asks for, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "vcf_export" or record.vcf_export is None:
        raise ValueError(f"job {record.job_id} is not a VCF export job")
    export = record.vcf_export
    with start_action(action_type="vcf_export_worker:run", job_id=record.job_id, sample=export.sample_id,
                      combined=export.combined):
        run_each_sample(record, instance or open_instance(), job=VCF_EXPORT_JOB, asset=VCF_EXPORT_ASSET,
                        run_configs=[vcf_export_run_config(export.modules, export.compression, export.combined)])
    record.error = record.samples[0].error
    if record.status == "succeeded":
        record.output_path = str(get_user_output_dir() / export.sample_id / VCF_EXPORTS_DIRNAME)
    return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_export(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
