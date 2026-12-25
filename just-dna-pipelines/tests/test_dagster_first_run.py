"""A new Dagster home opened by several processes at once (the writer's report, 2026-12-25)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

OPEN_AND_READ = """
from dagster import DagsterInstance
{prepare}
instance = DagsterInstance.get()
instance.get_runs(limit=1)
instance.all_asset_keys()
instance.get_dynamic_partitions("x")
print("ok")
"""
PREPARED = "from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home\nensure_dagster_home()"


def _open_together(home: Path, prepare: str, processes: int = 6) -> list[str]:
    """Each process's last line of output: ``ok``, or the error it ended on."""
    env = {**os.environ, "DAGSTER_HOME": str(home)}
    code = OPEN_AND_READ.format(prepare=prepare)
    started = [subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True) for _ in range(processes)]
    ends = []
    for process in started:
        out, err = process.communicate(timeout=300)
        ends.append("ok" if out.strip().endswith("ok") else (err.strip().splitlines() or ["no output"])[-1])
    return ends


def test_processes_that_prepare_a_new_home_first_all_read_it(tmp_path: Path) -> None:
    home = tmp_path / "dagster"
    assert _open_together(home, PREPARED) == ["ok"] * 6
    assert (home / ".storage_ready").exists()
    assert _open_together(home, PREPARED, processes=2) == ["ok"] * 2      # and a later start is unharmed


@pytest.mark.xfail(reason="Dagster's own first open is not safe for several processes; kept to show what the "
                          "preparation guards against. It can pass by luck of timing.", strict=False)
def test_processes_that_open_a_new_home_unprepared_can_fail(tmp_path: Path) -> None:
    home = tmp_path / "dagster"
    home.mkdir()
    assert _open_together(home, "") == ["ok"] * 6
