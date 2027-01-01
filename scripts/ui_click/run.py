"""Start the HTTP API with the new UI on a scratch installation and click through it (`click_through.py`).

    uv run python scripts/ui_click/run.py --work DIR

Each call makes a new installation under DIR (its own input, output, interim and Dagster folders, as the `home`
fixture of `tests/test_api.py` does), compiles two vendored module specs into it and names their folder as a local
source in the installation's own `modules.yaml`, builds the UI when it is stale, starts `python -m just_dna_lite.api`
in its own session on a free port, waits for `/api/status`, runs the click script with `uv run --script` (so
Playwright is the script's dependency, never the project's), then stops the server's whole process group and any
job worker still alive. It exits with the click script's code: 0 every step passed, 1 a step failed, 4 not assessed
(no Chromium, or the server never answered).
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Annotated, Optional

import typer
import yaml
from just_dna_compiler.compiler import compile_module

from just_dna_lite.ui_build import UiBuildError, ensure_ui_build
from just_dna_pipelines.lite_mcp import turn
from just_dna_pipelines.runtime import load_env

REPO_ROOT = Path(__file__).resolve().parents[2]
CLICK_SCRIPT = Path(__file__).resolve().parent / "click_through.py"
FIXTURES = REPO_ROOT / "just-dna-pipelines" / "tests" / "fixtures"
# The module the run picks (led by weights, so a comparison merges it into one table), and a second one, a gene-pair
# caller, that the run leaves unticked: its absence from the report shows the picker's choice reached the run.
MODULE_SPEC = FIXTURES / "meta" / "pleiotropy_tradeoff"
OTHER_MODULE_SPEC = FIXTURES / "phenotypes" / "hfe_compound_het"
DEFAULT_VCF = REPO_ROOT / "data" / "input" / "tests" / "antku_small.vcf"

EXIT_FAILED = 1
EXIT_NOT_ASSESSED = 4
CHROMIUM_ENV = "JUST_DNA_CHROMIUM"
CHROMIUM_NAMES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
SERVER_WAIT_SEC = 300.0
STOP_WAIT_SEC = 15.0

cli = typer.Typer(add_completion=False, help=__doc__)


def find_chromium() -> Optional[Path]:
    """A Chromium to drive: `$JUST_DNA_CHROMIUM`, one on PATH, else the newest one Playwright downloaded (the full
    browser before its headless shell)."""
    named = os.getenv(CHROMIUM_ENV)
    if named:
        return Path(named) if Path(named).is_file() else None
    for name in CHROMIUM_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found)
    browsers = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / ".cache" / "ms-playwright")
    for pattern in ("chromium-*/chrome-linux*/chrome", "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell"):
        downloaded = sorted(browsers.glob(pattern))
        if downloaded:
            return downloaded[-1]
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def installation_env(root: Path, port: int) -> dict[str, str]:
    """The environment of a temporary installation at *root* (the `home` fixture's variables), its folders made."""
    env = dict(os.environ)
    for name, folder in (
        ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
        ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
        ("JUST_DNA_PIPELINES_INPUT_DIR", "input"),
        ("DAGSTER_HOME", "dagster"),
        ("JUST_VCF_CACHE_DIR", "just-vcf-cache"),
        ("JUST_VCF_REFERENCE_DIR", "reference-store"),     # empty: the conversion data is not here, whatever this machine has
    ):
        (root / folder).mkdir(parents=True, exist_ok=True)
        env[name] = str(root / folder)
    env["JUST_DNA_IMMUTABLE_MODE"] = "false"
    env["JUST_DNA_UI_DIST"] = str(REPO_ROOT / "ui" / "dist")
    env["JUST_DNA_API_PORT"] = str(port)
    # A working copy named outright would win over the installation's own; the server must read the one written here.
    env.pop("JUST_DNA_MODULES_YAML", None)
    return env


def module_name(spec: Path) -> str:
    return str(yaml.safe_load((spec / "module_spec.yaml").read_text(encoding="utf-8"))["module"]["name"])


def compile_modules(root: Path, specs: list[Path]) -> Path:
    """Compile each spec into the installation's registered-modules folder and list that folder as a local collection
    in its working `modules.yaml`, which is how `register_custom_module` makes a module known to a new process."""
    modules_dir = root / "output" / "registered_modules"
    for spec in specs:
        out = modules_dir / module_name(spec)
        out.mkdir(parents=True)
        compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)
    working_copy = root / "interim" / "modules.yaml"
    working_copy.write_text(yaml.safe_dump({"sources": [{"url": str(modules_dir), "kind": "collection"}]}), encoding="utf-8")
    return modules_dir


def wait_for_status(base: str, server: subprocess.Popen[bytes], timeout: float) -> Optional[dict[str, object]]:
    """`/api/status` once it answers, or None when the server ended or the time ran out. Never through a proxy."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and server.poll() is None:
        try:
            with opener.open(f"{base}/api/status", timeout=5) as response:
                return dict(json.load(response))
        except (urllib.error.URLError, OSError):
            time.sleep(1.0)
    return None


def stop_group(server: subprocess.Popen[bytes]) -> None:
    """End the server's session: SIGINT, then SIGTERM, then SIGKILL, each after a wait."""
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
        if server.poll() is not None:
            break
        os.killpg(server.pid, sig)
        try:
            server.wait(timeout=STOP_WAIT_SEC)
        except subprocess.TimeoutExpired:
            continue


def stop_workers(root: Path) -> list[int]:
    """Job workers run in sessions of their own. End any this installation started that still runs, shown to be the
    job's own worker (`turn.may_signal`: its pid, when it started and its command line), and say which."""
    stopped: list[int] = []
    for job_file in sorted((root / "interim" / "lite_mcp" / "jobs").glob("*/job.json")):
        worker = turn.may_signal(job_file.parent, turn.read_record(job_file.parent))
        if worker is not None:
            worker.terminate()
            stopped.append(worker.pid)
    return stopped


@cli.command()
def run(
    work: Annotated[Path, typer.Option(help="Where the scratch installation is made (a new folder per call)")],
    vcf: Annotated[Path, typer.Option(help="The VCF the run uploads")] = DEFAULT_VCF,
    chromium: Annotated[Optional[Path], typer.Option(help=f"Chromium to drive (default ${CHROMIUM_ENV}, PATH, Playwright's)")] = None,
    proxy: Annotated[Optional[str], typer.Option(help="Proxy for the browser's CDN requests (default $https_proxy)")] = None,
    run_timeout: Annotated[float, typer.Option(help="Seconds one analysis run may take in the click script")] = 900.0,
) -> None:
    """Make the installation, start the API with the UI, click through it, stop everything."""
    browser = chromium or find_chromium()
    if browser is None or not browser.is_file():
        typer.echo("NOT ASSESSED: no Chromium on this machine (name one with --chromium or $JUST_DNA_CHROMIUM).")
        raise typer.Exit(EXIT_NOT_ASSESSED)
    uv = shutil.which("uv")
    if uv is None:
        typer.echo("NOT ASSESSED: uv is not on PATH, and the click script runs with `uv run --script`.")
        raise typer.Exit(EXIT_NOT_ASSESSED)
    if not vcf.is_file():
        raise typer.BadParameter(f"no VCF at {vcf}")

    root = (work / time.strftime("run-%Y%m%d-%H%M%S")).resolve()
    port = free_port()
    env = installation_env(root, port)
    load_env()
    try:
        ensure_ui_build(REPO_ROOT / "ui", echo=typer.echo)
    except UiBuildError as problem:
        typer.echo(f"NOT ASSESSED: {problem}")
        raise typer.Exit(EXIT_NOT_ASSESSED) from problem
    modules_dir = compile_modules(root, [MODULE_SPEC, OTHER_MODULE_SPEC])
    typer.echo(f"Installation at {root}; modules compiled into {modules_dir}.")

    base = f"http://127.0.0.1:{port}"
    log_path = root / "server.log"
    with log_path.open("wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "just_dna_lite.api"],
            cwd=REPO_ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            status = wait_for_status(base, server, SERVER_WAIT_SEC)
            if status is None:
                typer.echo(f"NOT ASSESSED: the server never answered {base}/api/status; its log is {log_path}.")
                code = EXIT_NOT_ASSESSED
            else:
                typer.echo(f"Server up at {base} (pid {server.pid}): {status}")
                argv = [
                    uv, "run", "--script", str(CLICK_SCRIPT),
                    "--base", base, "--data", str(root), "--vcf", str(vcf.resolve()), "--shots", str(root / "shots"),
                    "--chromium", str(browser), "--module", module_name(MODULE_SPEC),
                    "--other-module", module_name(OTHER_MODULE_SPEC), "--run-timeout", str(run_timeout),
                ]
                browser_proxy = proxy or os.getenv("https_proxy") or os.getenv("HTTPS_PROXY")
                if browser_proxy:
                    argv += ["--proxy", browser_proxy]
                code = subprocess.run(argv, cwd=REPO_ROOT, check=False).returncode
        finally:
            stop_group(server)
            stopped = stop_workers(root)
    if stopped:
        typer.echo(f"Stopped job workers still running: {stopped}")
    typer.echo(f"Server log: {log_path}; screenshots: {root / 'shots'}; exit {code}.")
    raise typer.Exit(code)


if __name__ == "__main__":
    cli()
