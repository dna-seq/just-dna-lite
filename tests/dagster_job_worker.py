"""The worker of any job kind that is a Dagster run, on a test machine: the workload of
`tests/test_jobs_as_dagster_runs.py`.

Started as a real worker process through `jobs._spawn_worker`, it reads the job's kind and runs that kind's own worker.
Replaced is only what would leave this machine or need a whole genome: the PGS Catalog scorer, the ancestry models,
the hard-region mask with the size a whole genome must have, and the Ensembl snapshot a module build provisions. With
``DAGSTER_JOB_TEST_GATE`` set, the asset's own work writes ``<job id>.started`` there and waits for ``<job id>.go``,
so a test can stop the job while its run is going on.
"""

import importlib
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl

from just_dna_pipelines import kinship, module_registry
from just_dna_pipelines.ancestry import compute
from just_dna_pipelines.ancestry.compute import Outcome
from just_dna_pipelines.annotation import (
    ancestry_assets,
    assets,
    kinship_assets,
    module_build_assets,
    module_prs,
    prs_assets,
    restoration,
    vcf_export_assets,
)
from just_dna_pipelines.lite_mcp.jobs import read_job_at

GATE_ENV = "DAGSTER_JOB_TEST_GATE"
GATE_TIMEOUT_SECONDS = 240.0
WORKERS = {"prs": "prs_worker", "ancestry": "ancestry_worker", "kinship": "kinship_worker",
           "vcf_export": "vcf_export_worker", "module_build": "module_build_worker",
           "normalize": "normalize_worker"}
#: Where each kind's asset does its work: the module and the name it calls.
WORK = {"prs": (module_prs, "just_prs_scorer"), "ancestry": (ancestry_assets, "run_models"),
        "kinship": (kinship_assets, "cohort_kinship"), "vcf_export": (vcf_export_assets, "export_sample_vcfs"),
        "module_build": (module_build_assets, "register_custom_module"), "normalize": (assets, "normalize_vcf")}


def _gated(work: Callable[..., Any], gate: Path, job_id: str) -> Callable[..., Any]:
    def wait_then_work(*args: Any, **kwargs: Any) -> Any:
        (gate / f"{job_id}.started").touch()
        deadline = time.monotonic() + GATE_TIMEOUT_SECONDS
        while not (gate / f"{job_id}.go").exists():
            if time.monotonic() > deadline:
                raise TimeoutError(f"{job_id} was never released")
            time.sleep(0.05)
        return work(*args, **kwargs)
    return wait_then_work


def _no_snapshot() -> Path:
    raise RuntimeError("a test downloads no Ensembl snapshot")


def main(job_dir: Path) -> int:
    module_prs.just_prs_scorer = lambda normalized, pgs_ids, ancestry: [
        {"pgs_id": i, module_prs.UNSCORED_KEY: "no scoring file"} if i == "PGS999999" else {"pgs_id": i, "percentile": 50.0}
        for i in pgs_ids]
    prs_assets.sample_ancestry = lambda folder: {"superpopulation": "EUR", "confidence": 0.95}
    compute.RUNNERS = {model_id: lambda folder, intervals: Outcome("computed", result={"ranked": []}) for model_id in compute.RUNNERS}
    restoration.MIN_WGS_SITES = 2_000
    chromosomes = [str(c) for c in range(1, 23)]
    kinship.load_hard_regions = lambda: (pl.DataFrame(
        {"chrom": chromosomes, "region_start": [-10] * 22, "region_end": [-5] * 22},
        schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64}), "none")
    module_registry.ensure_resolver_db = _no_snapshot

    record = read_job_at(job_dir)
    gate = os.environ.get(GATE_ENV)
    if gate:
        module, name = WORK[record.kind]
        setattr(module, name, _gated(getattr(module, name), Path(gate), record.job_id))
    return importlib.import_module(f"just_dna_pipelines.lite_mcp.{WORKERS[record.kind]}").main(job_dir)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
