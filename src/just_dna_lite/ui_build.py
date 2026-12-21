"""The new UI's build, done by the launcher so a user needs only uv (Anton, 2026-12-21: "uv should do it for me and
tell me if something is missing").

`uv run start-next` calls :func:`ensure_ui_build` before it starts anything: it finds bun, runs ``bun install`` when
the dependencies are missing or the lockfile changed, and ``bun run build`` when a source file is newer than the
build. Each missing piece is said in one message naming the command that fixes it; nothing is installed behind the
user's back.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

# What the build depends on: a change to any of these makes ui/dist stale.
BUILD_INPUTS = ("src", "public", "package.json", "bun.lock", "astro.config.mjs", "tsconfig.json")
BUILD_OUTPUT = Path("dist") / "index.html"

BUN_INSTALL_HINT = {
    "win32": 'powershell -c "irm bun.sh/install.ps1 | iex"',
    "default": "curl -fsSL https://bun.sh/install | bash",
}


class UiBuildError(RuntimeError):
    """The UI could not be built; the message says what is missing and how to get it."""


def find_bun() -> Optional[Path]:
    """bun on PATH, else where its installer puts it (``~/.bun/bin``), which a new shell has not added to PATH yet."""
    found = shutil.which("bun")
    if found:
        return Path(found)
    home_bun = Path.home() / ".bun" / "bin" / ("bun.exe" if sys.platform == "win32" else "bun")
    return home_bun if home_bun.is_file() else None


def bun_missing_message() -> str:
    hint = BUN_INSTALL_HINT.get(sys.platform, BUN_INSTALL_HINT["default"])
    return (
        "The new UI is built with bun (https://bun.sh), which is not installed here.\n"
        f"Install it with:  {hint}\n"
        "then run `uv run start-next` again. Everything else is handled by uv."
    )


def _newest_mtime(path: Path) -> float:
    """The newest modification time under *path* (a file, or every file in a folder, node_modules skipped)."""
    if path.is_file():
        return path.stat().st_mtime
    if not path.is_dir():
        return 0.0
    newest = 0.0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for name in files:
            newest = max(newest, (Path(root) / name).stat().st_mtime)
    return newest


def build_is_stale(ui_dir: Path) -> bool:
    """True when ui/dist is missing or older than any build input."""
    output = ui_dir / BUILD_OUTPUT
    if not output.is_file():
        return True
    built = output.stat().st_mtime
    return any(_newest_mtime(ui_dir / name) > built for name in BUILD_INPUTS)


def install_is_stale(ui_dir: Path) -> bool:
    """True when node_modules is missing or older than package.json or the lockfile."""
    modules = ui_dir / "node_modules"
    if not modules.is_dir():
        return True
    installed = modules.stat().st_mtime
    return any(_newest_mtime(ui_dir / name) > installed for name in ("package.json", "bun.lock"))


def ensure_ui_build(ui_dir: Path, echo: Callable[[str], None] = print) -> Path:
    """Build the UI in *ui_dir* when it is stale and return its ``dist`` folder; raise :class:`UiBuildError` saying
    what is missing. A build that is current needs no bun at all."""
    if not (ui_dir / "package.json").is_file():
        raise UiBuildError(f"No UI sources at {ui_dir} (package.json missing): is this a just-dna-lite checkout?")
    dist = ui_dir / "dist"
    if not build_is_stale(ui_dir):
        echo(f"UI build is up to date ({dist}).")
        return dist
    bun = find_bun()
    if bun is None:
        raise UiBuildError(bun_missing_message())
    steps: list[list[str]] = []
    if install_is_stale(ui_dir):
        steps.append([str(bun), "install"])
    steps.append([str(bun), "run", "build"])
    for argv in steps:
        echo(f"Running `{' '.join(['bun', *argv[1:]])}` in {ui_dir} ...")
        result = subprocess.run(argv, cwd=ui_dir, check=False)
        if result.returncode != 0:
            raise UiBuildError(
                f"`{' '.join(['bun', *argv[1:]])}` failed (exit {result.returncode}) in {ui_dir}; its output is above. "
                "If the network is behind a proxy, set HTTPS_PROXY for bun."
            )
    if not (ui_dir / BUILD_OUTPUT).is_file():
        raise UiBuildError(f"The build finished but wrote no {BUILD_OUTPUT} in {ui_dir}.")
    return dist
