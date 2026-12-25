"""A PRS worker whose scorer waits at a gate: the workload of `tests/test_job_queue.py`.

Started as a real worker process through `jobs._spawn_worker`, so `lite_mcp.turn` waits for the job's turn and then
runs this module as it runs `lite_mcp.prs_worker`; the job runs exactly as there, only the scorer is replaced. The scorer writes
``<job id>.started`` into the gate folder, waits there for ``<job id>.go``, then writes ``<job id>.ended``, so the
test decides when each job ends and reads which jobs were scoring at the same time.
"""

import os
import sys
import time
from pathlib import Path

from just_dna_pipelines.annotation import module_prs, prs_assets
from just_dna_pipelines.lite_mcp import prs_worker
from just_dna_pipelines.runtime import load_env

GATE_ENV = "JOB_QUEUE_TEST_GATE"
GATE_TIMEOUT_SECONDS = 240.0


def main(job_dir: Path) -> int:
    load_env()
    gate = Path(os.environ[GATE_ENV])
    job_id = job_dir.name

    def scorer(normalized: Path, pgs_ids: list[str], ancestry: str) -> list[dict]:
        (gate / f"{job_id}.started").write_text(str(time.time()), encoding="utf-8")
        deadline = time.monotonic() + GATE_TIMEOUT_SECONDS
        while not (gate / f"{job_id}.go").exists():
            if time.monotonic() > deadline:
                raise TimeoutError(f"{job_id} was never released")
            time.sleep(0.05)
        (gate / f"{job_id}.ended").write_text(str(time.time()), encoding="utf-8")
        return [{"pgs_id": i, "percentile": 50.0} for i in pgs_ids]

    prs_assets.sample_ancestry = lambda folder: {"superpopulation": "EUR", "confidence": 0.95}
    module_prs.just_prs_scorer = scorer
    prs_worker.run_prs(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
