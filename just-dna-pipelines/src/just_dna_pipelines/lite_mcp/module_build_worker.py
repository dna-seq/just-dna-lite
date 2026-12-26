"""The process that compiles and registers an uploaded module spec:
``python -m just_dna_pipelines.lite_mcp.module_build_worker <job_dir>``.

It executes ``build_module_job`` (the ``registered_custom_module`` asset, ``annotation.module_build_assets``), one
Dagster run for the module, whose id is the job's own. The asset does what the old Module Creator's *Add* did (validate,
provision the Ensembl resolver, compile, write ``modules.yaml``, refresh discovery). Provisioning the resolver can
download the Ensembl snapshot the first time and compiling runs Polars and DuckDB, so it runs here and not in the API
process. The spec was extracted into the job's own ``spec/`` folder by the route; the compile writes into the
registered-modules folder under the spec's own module name, which the job keeps as ``output_path``. The API process
sees the module after its next discovery (``GET /api/modules?refresh=true``).
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance

from just_dna_pipelines.annotation.module_build_assets import (
    MODULE_BUILD_ASSET,
    MODULE_BUILD_JOB,
    custom_module_partitions,
    module_build_run_config,
)
from just_dna_pipelines.lite_mcp.catalog import record_own_build
from just_dna_pipelines.lite_mcp.dagster_run import end_job, execute_run, open_instance
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at, save_job, utc_now
from just_dna_pipelines.runtime import load_env


def run_build(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    record = read_job_at(job_dir)
    if record.kind != "module_build" or record.module_build is None:
        raise ValueError(f"job {record.job_id} is not a module build job")
    request = record.module_build
    record.status = "running"
    record.started_at = utc_now()
    record.run_id = str(uuid.uuid4())
    save_job(record)
    outcome = execute_run(record, instance or open_instance(), job=MODULE_BUILD_JOB, asset=MODULE_BUILD_ASSET,
                          partitions=custom_module_partitions, partition_key=request.module_name,
                          run_config=module_build_run_config(request.spec_dir), run_id=record.run_id)
    record.run_id, record.status, record.error, record.steps = outcome.run_id, outcome.status, outcome.error, outcome.steps
    if outcome.status == "succeeded":
        record_own_build(request.module_name, Path(request.spec_dir))
        record.output_path = str(outcome.metadata["module_dir"])
    return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_build(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
