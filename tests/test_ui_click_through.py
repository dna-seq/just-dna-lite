"""The new UI and the HTTP API together, clicked through in a browser with real writes (`scripts/ui_click/`).

The launcher makes a scratch installation, starts the real API serving the built UI, and a headless Chromium takes a
person's path: upload, annotate, a cohort, a comparison, the removals, then the Module Catalog and the FAQ. Each step
is checked on the page, through the API and on disk. It takes several minutes and needs a Chromium and, when
`ui/dist` is older than its sources, bun; without either it is skipped. It carries no `slow` mark: the root pytest
configuration, which governs `tests/`, registers none (only `just-dna-pipelines/pyproject.toml` does).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from just_dna_lite.ui_build import find_bun
from just_dna_pipelines.lite_mcp import jobs, turn

REPO_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = REPO_ROOT / "scripts" / "ui_click" / "run.py"
sys.path.insert(0, str(LAUNCHER.parent))

import run as ui_click_launcher  # noqa: E402

CLICK_SCRIPT = LAUNCHER.parent / "click_through.py"
# The names in the click script's STEPS table, e.g. `("03-annotate-sample", step_annotate_sample, ...`.
STEP_NAME = re.compile(r'^    \("(\d\d[a-z]?-[a-z-]+)", step_', re.MULTILINE)
WORK_ENV = "JUST_DNA_UI_CLICK_WORK"
TIMEOUT_SEC = 3600


@pytest.mark.skipif(ui_click_launcher.find_chromium() is None, reason="no Chromium on this machine")
@pytest.mark.skipif(find_bun() is None, reason="bun is not installed, and the UI is built with it")
def test_a_person_s_path_through_the_ui_lands_on_disk(tmp_path: Path) -> None:
    """Exit 0 means every step passed; the launcher's output, one line per step, is shown when it did not."""
    work = Path(os.environ[WORK_ENV]) if os.getenv(WORK_ENV) else tmp_path
    result = subprocess.run(
        [sys.executable, str(LAUNCHER), "--work", str(work)],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=TIMEOUT_SEC, check=False,
    )
    steps = [line for line in result.stdout.splitlines() if line.startswith(("PASS ", "FAIL ", "NOT ASSESSED"))]
    assert result.returncode == 0, "\n".join([f"exit {result.returncode}", *steps, result.stdout[-3000:], result.stderr[-3000:]])
    passed = {line.split()[1] for line in steps if line.startswith("PASS ")}
    assert passed == set(STEP_NAME.findall(CLICK_SCRIPT.read_text(encoding="utf-8")))


def test_the_launcher_ends_a_worker_the_run_left_behind_and_nothing_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A real worker as the app starts one, still waiting its turn; the job ahead of it names this test's own process,
    which no command line shows to be a worker."""
    monkeypatch.setenv("JUST_DNA_PIPELINES_INTERIM_DIR", str(tmp_path / "interim"))
    ahead, left_behind = (jobs.new_vcf_export_job(jobs.VcfExportRequest(user="alice", sample_id=f"alice/{name}"))
                          for name in ("ahead", "left"))
    ahead.status, ahead.pid, ahead.pid_started = "running", os.getpid(), turn.process_started(os.getpid())
    jobs.save_job(ahead)
    left_behind = jobs._spawn_worker(left_behind, jobs.VCF_EXPORT_WORKER_MODULE)
    try:
        assert ui_click_launcher.stop_workers(tmp_path) == [left_behind.pid]
        psutil.wait_procs([psutil.Process(left_behind.pid)], timeout=10)
        assert not jobs.worker_alive(left_behind)
        assert ui_click_launcher.stop_workers(tmp_path) == []
    finally:
        jobs.cancel_job(left_behind.job_id)
