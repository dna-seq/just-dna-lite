"""The launchers create Dagster's storage before anything that opens it starts (issue 67).

On an empty home `dg dev` (webserver and daemon), the web UI and the MCP server each created and migrated Dagster's
SQLite databases at first open, and the Windows installer trial on release/0.3.27 died with two heads in
`alembic_version`. `dg dev` opens the home outside `create_dagster_storage_once`'s lock, so the openers here use no
lock either: what keeps them safe is the storage made first.
"""

import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

from just_dna_lite import cli, process
from webui import run as webui_run

BARE_OPENER = """
from dagster import DagsterInstance
instance = DagsterInstance.get()
instance.get_runs(limit=1)
instance.all_asset_keys()
instance.all_instigator_state()
print("ok")
"""


def _open_together(home: Path, processes: int = 6) -> list[str]:
    """Each process's last line: ``ok``, or the error it ended on. None takes a lock, as `dg dev` takes none."""
    env = {**os.environ, "DAGSTER_HOME": str(home)}
    started = [subprocess.Popen([sys.executable, "-c", BARE_OPENER], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True) for _ in range(processes)]
    ends = []
    for proc in started:
        out, err = proc.communicate(timeout=300)
        ends.append("ok" if out.strip().endswith("ok") else (err.strip().splitlines() or ["no output"])[-1])
    return ends


def test_after_the_storage_is_made_first_openers_without_a_lock_all_read_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "dagster"
    monkeypatch.setenv("DAGSTER_HOME", str(home))
    assert process.create_dagster_storage_first() == 0
    assert (home / ".storage_ready").exists()
    assert _open_together(home) == ["ok"] * 6
    assert process.create_dagster_storage_first() == 0          # a second start finds the marker


@pytest.mark.parametrize(("launcher", "first_spawn"), [
    (cli.start_all, "subprocess.Popen("),
    (cli.start_next, "subprocess.Popen("),
    (cli.start_dagster, "_run_managed_foreground("),
    (webui_run.serve, "_start_dagster_for_serve("),
])
def test_every_launcher_makes_the_storage_before_it_starts_anything_that_opens_it(launcher, first_spawn: str) -> None:
    source = inspect.getsource(launcher)
    made = source.find("create_dagster_storage_first()")
    assert made != -1, f"{launcher.__name__} does not make Dagster's storage first"
    assert made < source.find(first_spawn), f"{launcher.__name__} starts a child before Dagster's storage exists"
    assert source.find('os.environ["DAGSTER_HOME"]') < made or launcher is webui_run.serve
