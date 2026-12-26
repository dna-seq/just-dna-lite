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

from typer.testing import CliRunner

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


class _FirstChild(Exception):
    """Raised where a launcher starts its first child; the test reads the home at that moment."""


_REAL_POPEN = subprocess.Popen
DEFINITIONS = Path(__file__).resolve().parents[1] / "just-dna-pipelines/src/just_dna_pipelines/annotation/definitions.py"


# The children that open Dagster's home: dg dev, the web UI, the API, the MCP server.
OPENERS = (process.DG_MODULE, process.WEBUI_RUN_MODULE, process.API_MODULE, process.LITE_MCP_MODULE)


def _halt_at_first_child(seen: list[bool], home: Path):
    """Stands in for the launcher's first child that opens Dagster's home. Every other process (the storage step's
    own child, a port lookup) runs as it would: only the openers are what the order is about."""
    def first_child(*args, **kwargs):
        argv = args[0] if args else kwargs.get("args", [])
        if not (isinstance(argv, (list, tuple)) and any(module in argv for module in OPENERS)):
            return _REAL_POPEN(*args, **kwargs)
        seen.append((home / ".storage_ready").exists())
        raise _FirstChild
    return first_child


@pytest.fixture
def empty_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fresh Dagster home, nothing installed and no preflight to pass: only the launcher's own order is run."""
    home = tmp_path / "dagster"
    monkeypatch.setenv("DAGSTER_HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for module in (cli, webui_run):
        monkeypatch.setattr(module, "install_default_modules_first", lambda: 0)
    monkeypatch.setattr(cli, "node_too_old_for_dev_server", lambda: None)
    monkeypatch.setattr(cli, "inotify_preflight", lambda budget: (None, None))
    monkeypatch.setattr(cli, "reap_dagster_instance", lambda home: [])
    monkeypatch.setattr(cli, "reap_webui_leftovers", lambda root: [])
    monkeypatch.setattr(cli, "ensure_ui_build", lambda *args, **kwargs: tmp_path / "dist")
    monkeypatch.setattr(webui_run, "apply_process_model_guards",
                        lambda: {"asgi_server": "-", "mp_start_method": "-", "native_pools_live": "-"})
    return home


@pytest.mark.parametrize("command", [["start"], ["start-next"], ["dagster", "--file", str(DEFINITIONS)]])
def test_each_launcher_s_own_start_finds_the_storage_made_when_it_starts_its_first_child(
    empty_home: Path, monkeypatch: pytest.MonkeyPatch, command: list[str]
) -> None:
    """The launcher's own code, on an empty home, up to its first child: the storage must already be there. Without
    the fix the first child (dg dev, the web UI, the API) starts on an empty home, as on the failed Windows trial."""
    seen: list[bool] = []
    monkeypatch.setattr(cli.subprocess, "Popen", _halt_at_first_child(seen, empty_home))
    result = CliRunner().invoke(cli.app, command)
    assert isinstance(result.exception, _FirstChild), result.output
    assert seen == [True]


def test_serve_s_own_start_finds_the_storage_made_when_it_starts_dagster(
    empty_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[bool] = []
    def start_dagster() -> None:
        seen.append((empty_home / ".storage_ready").exists())
        raise _FirstChild

    monkeypatch.setattr(webui_run, "_start_dagster_for_serve", start_dagster)
    monkeypatch.setattr(sys, "argv", ["serve"])
    with pytest.raises(_FirstChild):
        webui_run.serve()
    assert seen == [True]
