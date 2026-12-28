"""CLI entry points for running the Reflex app."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import atexit
from pathlib import Path

from just_dna_lite.dagster_sqlite import DagsterDatabaseKeepalive
from just_dna_lite.frontend_runtime import node_too_old_for_dev_server
from just_dna_lite.inotify import CHECKED_ENV as INOTIFY_CHECKED_ENV, inotify_budget, inotify_preflight
from just_dna_lite.process import (
    create_dagster_storage_first,
    install_default_modules_first,
    detached_popen_kwargs,
    dg_dev_argv,
    find_port_listeners,
    force_kill_pids,
    process_name,
    reap_dagster_instance,
    shutdown_managed_processes,
)
from just_dna_pipelines.runtime import load_env
from just_dna_lite import serve_watchdog
from webui.forksafety import apply_process_model_guards

DEFAULT_DAGSTER_FILE = "just-dna-pipelines/src/just_dna_pipelines/annotation/definitions.py"
DEFAULT_DAGSTER_PORT = 3005


def _run_reflex(command: str, run_args: dict[str, object]) -> None:
    """Run Reflex and treat Ctrl+C as a normal shutdown."""

    from reflex.reflex import _run
    from reflex.utils import processes

    try:
        _run(**run_args)
    except KeyboardInterrupt:
        atexit.unregister(processes.atexit_handler)


def _consume_immutable_flag() -> None:
    """Set the env var if ``--immutable`` is present in sys.argv."""
    if "--immutable" in sys.argv:
        sys.argv = [a for a in sys.argv if a != "--immutable"]
        os.environ["JUST_DNA_IMMUTABLE_MODE"] = "true"


def _setup() -> None:
    """Load .env and ensure cwd is the project root (where rxconfig.py lives)."""
    load_env()
    root = Path(__file__).resolve().parents[2]
    os.chdir(root)


def _workspace_root() -> Path:
    """Return the uv workspace root that contains webui and pipeline packages."""
    return Path(__file__).resolve().parents[3]


def _resolve_dagster_port() -> int:
    """Resolve the Dagster UI port from DAGSTER_PORT."""
    port_text = os.getenv("DAGSTER_PORT", "").strip()
    if not port_text:
        return DEFAULT_DAGSTER_PORT
    try:
        return int(port_text)
    except ValueError as exc:
        raise ValueError("DAGSTER_PORT must be an integer") from exc


def _ensure_dagster_home(workspace_root: Path) -> Path:
    """Create DAGSTER_HOME and the minimal Dagster config if needed."""
    dagster_home = os.getenv("DAGSTER_HOME", "data/interim/dagster")
    dagster_home_path = Path(dagster_home)
    if not dagster_home_path.is_absolute():
        dagster_home_path = workspace_root / dagster_home_path

    dagster_home_path.mkdir(parents=True, exist_ok=True)
    (dagster_home_path / "logs").mkdir(parents=True, exist_ok=True)

    config_file = dagster_home_path / "dagster.yaml"
    if not config_file.exists():
        config_file.write_text("telemetry:\n  enabled: false\n", encoding="utf-8")

    os.environ["DAGSTER_HOME"] = str(dagster_home_path)
    return dagster_home_path


def _port_is_listening(host: str, port: int) -> bool:
    """Return True when a TCP listener is already reachable."""
    import socket

    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((probe_host, port)) == 0


def _start_dagster_for_serve() -> subprocess.Popen[bytes] | None:
    """Start Dagster web UI alongside production Reflex serve."""
    workspace_root = _workspace_root()
    dagster_file = workspace_root / os.getenv("DAGSTER_FILE", DEFAULT_DAGSTER_FILE)
    dagster_host = os.getenv("DAGSTER_HOST", "127.0.0.1")
    dagster_port = _resolve_dagster_port()
    dagster_home = _ensure_dagster_home(workspace_root)
    killed = reap_dagster_instance(dagster_home)
    if killed:
        print(
            f"Killed {len(killed)} leftover Dagster process(es) from a previous session.",
            flush=True,
        )

    if _port_is_listening(dagster_host, dagster_port):
        print(
            f"Dagster UI already appears to be listening at http://{dagster_host}:{dagster_port}.",
            flush=True,
        )
        return None

    process = subprocess.Popen(
        dg_dev_argv(dagster_file, dagster_port, dagster_host),
        cwd=workspace_root,
        **detached_popen_kwargs(),
    )
    print(f"Started Dagster UI at http://{dagster_host}:{dagster_port}", flush=True)
    print(f"Dagster home: {dagster_home}", flush=True)
    return process


def _stop_process(
    process: subprocess.Popen[bytes] | None,
    dagster_home: Path | None = None,
) -> None:
    """Stop a background process and any Dagster leftovers it left behind."""
    processes = [process] if process is not None else []
    shutdown_managed_processes(processes, dagster_home=dagster_home, force=True)


def _start_serve_watchdog(port: int) -> subprocess.Popen[bytes] | None:
    """Start the external liveness watchdog for this serve process.

    Runs as a separate process on purpose: a wedged ASGI worker cannot detect or
    recover from its own wedge, because a thread parked in a native thread pool runs no
    Python at all.  See ``webui/serve_watchdog.py``.
    """
    if os.getenv("SERVE_HEALTH_WATCHDOG", "1").strip() == "0":
        print("Serve watchdog disabled via SERVE_HEALTH_WATCHDOG=0.", flush=True)
        return None

    host = os.getenv("SERVE_HEALTH_HOST", "127.0.0.1")
    env = {
        **os.environ,
        "SERVE_WATCHDOG_PID": str(os.getpid()),
        "SERVE_WATCHDOG_URL": f"http://{host}:{port}{serve_watchdog.PROBE_PATH}",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "just_dna_lite.serve_watchdog"],
        env=env,
        **detached_popen_kwargs(),
    )
    print(f"Started serve watchdog (pid {process.pid}) probing {env['SERVE_WATCHDOG_URL']}", flush=True)
    return process


def main() -> None:
    """Start the Reflex development server.

    Supports ``--immutable`` flag to start in public demo mode.
    """
    _consume_immutable_flag()
    _setup()

    node_problem = node_too_old_for_dev_server()
    if node_problem:
        print(node_problem, file=sys.stderr, flush=True)
        raise SystemExit(1)

    already_checked = os.environ.get(INOTIFY_CHECKED_ENV) == "1"
    inotify_refusal, inotify_warning = ("", "") if already_checked else inotify_preflight(inotify_budget())
    if inotify_refusal:
        print(inotify_refusal, file=sys.stderr, flush=True)
        raise SystemExit(1)
    if inotify_warning:
        print(inotify_warning, file=sys.stderr, flush=True)

    from reflex import constants
    from reflex.utils import processes
    from reflex_base.config import environment
    from webui.deployment_urls import persist_local_backend_api_url

    environment.REFLEX_COMPILE_CONTEXT.set(constants.CompileContext.RUN)
    # Pick the port here so API_URL matches what Reflex binds.  If we let
    # Reflex auto-increment later, custom /api/... links still point at 8000.
    backend_port = processes.handle_port(
        "backend",
        constants.DefaultPorts.BACKEND_PORT,
        auto_increment=True,
    )
    persist_local_backend_api_url(backend_port)
    _run_reflex(
        "Reflex app",
        {"env": constants.Env.DEV, "backend_port": backend_port},
    )


def serve() -> None:
    """Start the single-port production server (Reflex 0.9+ unified mode).

    Self-sufficient: compiles frontend and serves everything from a single
    Python process — no separate Node.js server needed.

    Supports ``--immutable`` flag for public demo mode.
    """
    _consume_immutable_flag()

    # Before anything imports reflex (and therefore before any worker process is
    # created): pin the ASGI server and force ``spawn``.  Reflex compiles the app
    # in *this* process and then hands off to a worker; forking that worker while
    # Polars' Rayon pool is warm wedges it permanently.  See webui.forksafety.
    guards = apply_process_model_guards()
    print(
        "Process model: "
        f"server={guards['asgi_server']}, "
        f"mp_start_method={guards['mp_start_method']}, "
        f"native_pools_live={guards['native_pools_live']}",
        flush=True,
    )

    _setup()
    # The default modules a new user gets, from the module store (RM21), in a child so nothing here loads Polars.
    install_default_modules_first()
    # Before Dagster, the web UI and the compute pool open Dagster's home: together they left it two heads (#67).
    create_dagster_storage_first()

    web_dir = Path(".web")
    if web_dir.exists():
        shutil.rmtree(web_dir)
        print("Removed stale .web build directory before production serve.", flush=True)

    from webui.deployment_urls import persist_local_backend_api_url, resolve_configured_public_app_url

    app_url = resolve_configured_public_app_url()
    if app_url:
        os.environ["API_URL"] = app_url
        # Reflex 0.11: in prod mode, with `deploy_url` unset, the backend sends no CORS headers and
        # Socket.IO accepts only its own origin. Behind a proxy that terminates TLS the backend
        # sees `http://<host>` while the browser sends `https://<host>`, so the event socket would
        # be refused. Naming the public origin allows it; an explicit REFLEX_DEPLOY_URL wins.
        os.environ.setdefault("REFLEX_DEPLOY_URL", app_url)
        print(f"Using fullstack public app URL for Reflex API: {app_url}", flush=True)

    from webui.crawler_assets import generate_crawler_assets

    dagster_process = _start_dagster_for_serve()
    dagster_home = Path(os.environ["DAGSTER_HOME"]) if os.getenv("DAGSTER_HOME") else None
    if dagster_home is not None:
        # Keeps the shared SQLite WAL files from being deleted and rebuilt between queries
        # ("database is locked"); see just_dna_lite.dagster_sqlite.
        atexit.register(DagsterDatabaseKeepalive(dagster_home).close)
    atexit.register(
        shutdown_managed_processes,
        [dagster_process] if dagster_process is not None else [],
        dagster_home=dagster_home,
        force=True,
    )
    generate_crawler_assets()

    from reflex import constants
    from reflex.constants.base import RunningMode
    from reflex.utils import processes
    from reflex_base.config import environment

    # Resolve the port here instead of letting reflex auto-increment it later, so the
    # watchdog knows which URL to probe.
    port_str = os.getenv("APP_PORT", "").strip()
    port = (
        int(port_str)
        if port_str
        else processes.handle_port(
            "fullstack",
            constants.DefaultPorts.FRONTEND_PORT,
            auto_increment=True,
        )
    )

    watchdog_process = _start_serve_watchdog(port)
    atexit.register(_stop_process, watchdog_process)
    persist_local_backend_api_url(port)

    environment.REFLEX_COMPILE_CONTEXT.set(constants.CompileContext.RUN)
    _run_reflex(
        "Reflex app",
        {
            "env": constants.Env.PROD,
            "running_mode": RunningMode.FULLSTACK,
            "frontend_port": port,
            "backend_port": port,
        },
    )


def kill_ports() -> None:
    """Show and kill processes listening on ports 3000 and 8000-8010.

    Usage::

        uv run kill-ports            # show and kill default ports
        uv run kill-ports 3000       # only port 3000
        uv run kill-ports 3000 8000  # explicit list
    """
    ports = [int(p) for p in sys.argv[1:]] if len(sys.argv) > 1 else [3000, *range(8000, 8011)]
    killed_any = False
    for port in ports:
        pids = find_port_listeners(port)
        for pid in pids:
            print(f"Port {port}: killing PID {pid} ({process_name(pid)})")
        force_kill_pids(pids)
        killed_any = killed_any or bool(pids)
    if not killed_any:
        print("Nothing to kill — ports are free.")


if __name__ == "__main__":
    main()
