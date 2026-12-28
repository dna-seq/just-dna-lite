"""The serve watchdog kills the whole server tree, never itself first.

It runs as a child of the server it watches. Before the fix it SIGKILLed itself partway through the
tree, leaving the rest alive: on whale (2026-12-15) the serve worker kept running and Dagster's code
server, its parent gone, shut down for good, so every Dagster run failed until a manual restart.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import psutil

# A parent with two children: a sleeper (stands for Dagster) and the killer (stands for the watchdog),
# which kills the parent's tree and then writes a marker, proving it outlived its own kill.
PARENT = textwrap.dedent(
    """
    import subprocess, sys, time
    marker, pids = sys.argv[1], sys.argv[2]
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    open(pids, "w").write(str(sleeper.pid))
    killer = subprocess.Popen([sys.executable, "-c", (
        "import os, sys; from just_dna_lite.serve_watchdog import _kill_tree; "
        "_kill_tree(os.getppid()); open(sys.argv[1], 'w').write('alive')"
    ), marker])
    time.sleep(120)
    """
)


def _wait_gone(pid: int, seconds: float = 20.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            return True
        time.sleep(0.1)
    return False


def test_the_watchdog_kills_the_rest_of_the_tree_and_outlives_it(tmp_path: Path) -> None:
    marker, pids = tmp_path / "marker", tmp_path / "pids"
    parent = subprocess.Popen([sys.executable, "-c", PARENT, str(marker), str(pids)])
    try:
        deadline = time.time() + 30
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.1)
        assert marker.exists(), "the killer died before finishing: it killed itself partway through the tree"
        assert parent.wait(timeout=20) != 0
        assert _wait_gone(int(pids.read_text()))
    finally:
        if parent.poll() is None:
            parent.kill()

