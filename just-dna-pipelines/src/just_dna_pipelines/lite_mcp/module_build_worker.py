"""The process that compiles and registers an uploaded module spec:
``python -m just_dna_pipelines.lite_mcp.module_build_worker <job_dir>``.

``module_registry.register_custom_module`` is the old Module Creator's *Add* (validate, provision the Ensembl
resolver, compile, write ``modules.yaml``, refresh discovery). Provisioning the resolver can download the Ensembl
snapshot the first time and compiling runs Polars and DuckDB, so it runs here and not in the API process. The
spec was extracted into the job's own ``spec/`` folder by the route; the compile writes into the registered-modules
folder under the spec's own module name, which the job keeps as ``output_path``. The API process sees the module
after its next discovery (``GET /api/modules?refresh=true``).
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from just_dna_pipelines.lite_mcp.catalog import record_own_build
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at, save_job, utc_now, take_turn
from just_dna_pipelines.module_registry import (
    CUSTOM_MODULES_DIR,
    register_custom_module,
)
from just_dna_pipelines.runtime import load_env


def run_build(job_dir: Path) -> JobRecord:
    record = read_job_at(job_dir)
    if record.kind != "module_build" or record.module_build is None:
        raise ValueError(f"job {record.job_id} is not a module build job")
    request = record.module_build
    record.pid = os.getpid()
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)
    try:
        result = register_custom_module(Path(request.spec_dir))
    except Exception as exc:  # noqa: BLE001 - the job says why; the API process never sees the traceback
        traceback.print_exc()
        record.status = "failed"
        record.error = f"{type(exc).__name__}: {exc}"
    else:
        if result.success:
            record.status = "succeeded"
            record_own_build(request.module_name, Path(request.spec_dir))
            record.output_path = str(CUSTOM_MODULES_DIR / request.module_name)
        else:
            record.status = "failed"
            record.error = "; ".join(result.errors) or "compile failed without an error message"
        for warning in result.warnings:
            print(f"warning: {warning}", flush=True)
    record.finished_at = utc_now()
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    if take_turn(job_dir):
        run_build(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
