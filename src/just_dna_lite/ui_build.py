"""The interface's build, done by the launcher so a user needs only uv (Anton, 2026-12-21: "uv should do it for me and
tell me if something is missing").

`uv run start` calls :func:`ensure_ui_build` before it starts anything: it finds bun, or fetches the pinned one into
``ui/.bun`` and says so, runs ``bun install`` when the dependencies are missing or the lockfile changed, and
``bun run build`` when a source file is newer than the build. What fails is said in one message with what to do.

Standard library only, so that the installers and the container can run it as a script before anything is installed:
``python src/just_dna_lite/ui_build.py``.
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

# What the build depends on: a change to any of these makes ui/dist stale.
BUILD_INPUTS = ("src", "public", "package.json", "bun.lock", "astro.config.mjs", "tsconfig.json")
BUILD_OUTPUT = Path("dist") / "index.html"
# There from the moment `bun install` starts until it has succeeded: an install stopped halfway (Ctrl+C at the first
# start, a lost connection) leaves a node_modules that looks finished, and the build then ended with "astro: command
# not found" at every start.
INSTALL_UNFINISHED = Path(".bun") / "install-unfinished"

# The bun fetched when the computer has none: a fixed version, each file held to the SHA-256 its release publishes
# (SHASUMS256.txt). The x64 files are the "baseline" ones, which also run on processors without AVX2.
BUN_VERSION = "1.4.2"
BUN_DOWNLOADS = {
    ("linux", "x64"): ("bun-linux-x64-baseline", "c678040f14fe0440eb839d37cbd0ce4c051a32da72806ac97de6a6aab6bf728f"),
    ("linux", "arm64"): ("bun-linux-aarch64", "54328bbc2d9c8e0c9f892c544d66c57a83b84139e34909e5ee81758f1ac8fda7"),
    ("darwin", "x64"): ("bun-darwin-x64-baseline", "bad5bbd6cf14d0980d115f5954c9ff904df619d5e994d2da1ffccd3f316300b0"),
    ("darwin", "arm64"): ("bun-darwin-aarch64", "90987a3a16d7db556d886ac3d551e7b6d3edf0a1cf43acaed622e8676be1d12f"),
    ("win32", "x64"): ("bun-windows-x64-baseline", "78c221c2376f79731ccf4e4af0b3bb46d81fefa3296c5abee09ad8a1b21e68c6"),
    ("win32", "arm64"): ("bun-windows-aarch64", "a7a16b876a305fd1029c66dbd27007b4f6112ae896532f675878731a21e50cfd"),
}
_ARCHITECTURES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}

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


def bun_missing_message(reason: str) -> str:
    hint = BUN_INSTALL_HINT.get(sys.platform, BUN_INSTALL_HINT["default"])
    return (
        "The interface is built with bun (https://bun.sh), which is not installed here and could not be fetched: "
        f"{reason}\n"
        f"Install it with:  {hint}\n"
        "then run `uv run start` again. If the network is behind a proxy, set HTTPS_PROXY."
    )


def _download(url: str) -> bytes:
    """The bytes at *url*; urllib reads the proxy from the environment."""
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def fetch_bun(ui_dir: Path, echo: Callable[[str], None] = print) -> Path:
    """The pinned bun in ``ui/.bun/<version>``, downloaded once from bun's own release and checked against its
    published SHA-256. Raises :class:`UiBuildError` with the way to install it by hand."""
    name = "bun.exe" if sys.platform == "win32" else "bun"
    target = ui_dir / ".bun" / BUN_VERSION / name
    if target.is_file():
        return target
    build = BUN_DOWNLOADS.get((sys.platform, _ARCHITECTURES.get(platform.machine().lower(), "")))
    if build is None:
        raise UiBuildError(bun_missing_message(f"bun has no build for {sys.platform} on {platform.machine()}."))
    archive, sha256 = build
    url = f"https://github.com/oven-sh/bun/releases/download/bun-v{BUN_VERSION}/{archive}.zip"
    echo(f"bun is not installed here; fetching bun {BUN_VERSION} into {target.parent} (once, about 40 MB) ...")
    try:
        data = _download(url)
    except OSError as error:
        raise UiBuildError(bun_missing_message(f"{url} did not answer ({error}).")) from error
    if hashlib.sha256(data).hexdigest() != sha256:
        raise UiBuildError(bun_missing_message(f"{url} is not the file bun published (its checksum differs)."))
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{name}.{os.getpid()}.part")
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        partial.write_bytes(bundle.read(f"{archive}/{name}"))
    partial.chmod(0o755)
    os.replace(partial, target)
    return target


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
    """True when node_modules is missing, left by an install that did not finish, or older than package.json or the
    lockfile."""
    modules = ui_dir / "node_modules"
    if not modules.is_dir() or (ui_dir / INSTALL_UNFINISHED).is_file():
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
        bun = fetch_bun(ui_dir, echo)
    environment = {
        **os.environ,
        "ASTRO_TELEMETRY_DISABLED": "1",  # the build sends no usage statistics
        # The build script calls `bun` by name, and a bun we fetched, or one in ~/.bun, is not on the PATH: the build
        # ended with "bun: command not found" on a Mac with Node and no bun.
        "PATH": os.pathsep.join([str(bun.parent), *filter(None, [os.environ.get("PATH")])]),
    }
    steps: list[list[str]] = []
    if install_is_stale(ui_dir):
        steps.append([str(bun), "install"])
    steps.append([str(bun), "run", "build"])
    unfinished = ui_dir / INSTALL_UNFINISHED
    for argv in steps:
        if argv[1] == "install":
            unfinished.parent.mkdir(parents=True, exist_ok=True)
            unfinished.touch()
        echo(f"Running `{' '.join(['bun', *argv[1:]])}` in {ui_dir} ...")
        try:
            result = subprocess.run(argv, cwd=ui_dir, check=False, env=environment)
        except OSError as error:  # a managed computer may refuse to run a downloaded program
            raise UiBuildError(bun_missing_message(f"{bun} could not be run ({error}).")) from error
        if result.returncode != 0:
            raise UiBuildError(
                f"`{' '.join(['bun', *argv[1:]])}` failed (exit {result.returncode}) in {ui_dir}; its output is above. "
                "If the network is behind a proxy, set HTTPS_PROXY for bun."
            )
        if argv[1] == "install":
            unfinished.unlink(missing_ok=True)
    if not (ui_dir / BUILD_OUTPUT).is_file():
        raise UiBuildError(f"The build finished but wrote no {BUILD_OUTPUT} in {ui_dir}.")
    return dist


def main() -> int:
    """Build the interface of the checkout this file is in; the installers and the container call it."""
    try:
        ensure_ui_build(Path(__file__).resolve().parents[2] / "ui")
    except UiBuildError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
