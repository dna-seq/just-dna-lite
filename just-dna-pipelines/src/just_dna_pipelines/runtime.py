from __future__ import annotations

import os
import sys
import threading
import time
import re
import psutil
from contextlib import contextmanager
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional, Any
from just_dna_pipelines.models import ResourceReport

import fsspec.config
from eliot import start_action
from dotenv import load_dotenv

from just_dna_pipelines.config import get_default_workers, get_parquet_workers

try:
    import resource
except ImportError:  # Windows has no resource module; psutil's peak_wset stands in there
    resource = None

# How often resource_tracker samples the resident set while its block runs.
RSS_SAMPLE_INTERVAL_SEC = 0.2


def _is_workspace_root(path: Path) -> bool:
    pyproject = path / "pyproject.toml"
    return pyproject.is_file() and "[tool.uv.workspace]" in pyproject.read_text(encoding="utf-8")


def _first_workspace_root(start: Path) -> Optional[Path]:
    for candidate in (start, *start.parents):
        if _is_workspace_root(candidate):
            return candidate
    return None


def find_workspace_root() -> Optional[Path]:
    """The just-dna-lite checkout this process belongs to, or None outside one.

    ``$JUST_DNA_PIPELINES_ROOT`` wins, then the checkout this package is installed from (an editable
    install lives inside it), then the nearest uv workspace above the working directory.
    """
    override = os.environ.get("JUST_DNA_PIPELINES_ROOT")
    if override and Path(override).is_dir():
        return Path(override).resolve()
    return _first_workspace_root(Path(__file__).resolve().parent) or _first_workspace_root(Path.cwd().resolve())


# just-prs 0.12.5 starts a thread in a long-running process that asks Hugging Face for a newer score list and
# rescans the catalog's Polars frames. A thread doing Polars work inside the web process is what hung the demo for
# 85 s (CLAUDE.md, "PRS results views are built in worker processes"), so the list is checked at catalog load only
# unless the environment or ``.env`` names another age.
PRS_CATALOG_MAX_AGE_ENV = "PRS_CATALOG_MAX_AGE_HOURS"


def load_env(override: bool = False) -> Optional[str]:
    """Load this checkout's ``.env`` (see :func:`_load_env_file`), then set the defaults a ``.env`` may override."""
    loaded = _load_env_file(override)
    os.environ.setdefault(PRS_CATALOG_MAX_AGE_ENV, "0")
    honour_proxy_in_fsspec()
    return loaded


def honour_proxy_in_fsspec() -> None:
    """Make every fsspec HTTP read of this process follow ``http_proxy`` / ``https_proxy``, a library's too.

    aiohttp ignores them unless told, so behind a proxy just-prs could not read the PGS Catalog's sheets (2026-12-28).
    A setting already made, or one a caller passes, wins.
    """
    for protocol in ("http", "https"):
        fsspec.config.conf.setdefault(protocol, {}).setdefault("client_kwargs", {}).setdefault("trust_env", True)


def _load_env_file(override: bool = False) -> Optional[str]:
    """Load this checkout's ``.env``, never one that lives above it.

    Searches from the working directory up to the workspace root and stops there, so running from
    ``just-dna-pipelines/`` or ``webui/`` still finds the root ``.env``. python-dotenv's own
    ``find_dotenv`` keeps climbing: a checkout with no ``.env`` then read ``~/sources/.env`` (another
    project's) and built every report link on its ``DEPLOY_URL``. With no ``.env``, the root's
    ``.env.template`` supplies the defaults.

    Returns:
        The path of the file loaded, or None when there is none.
    """
    root = find_workspace_root()
    if root is None:
        return None
    cwd = Path.cwd().resolve()
    search = [cwd, *cwd.parents] if cwd == root or root in cwd.parents else [root]
    for directory in search:
        env_path = directory / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=override)
            return str(env_path)
        if directory == root:
            break
    template = root / ".env.template"
    if template.is_file():
        load_dotenv(template, override=override)
        return str(template)
    return None


@contextmanager
def environ_guard():
    """Undo whatever the enclosed code adds to or changes in ``os.environ``.

    For importing a dependency that calls a bare ``load_dotenv()`` at import time (just-dna-registry
    does): that walks up from the dependency's own directory and can read a ``.env`` outside this
    checkout. Inside the block the import sees whatever it loaded; afterwards ``os.environ`` is
    exactly what it was, so only our own ``load_env`` decides the configuration. Call ``load_env``
    first, so values from this checkout's ``.env`` are already in place and are not reverted.
    """
    before = dict(os.environ)
    try:
        yield
    finally:
        for key in [k for k in os.environ if k not in before]:
            del os.environ[key]
        for key, value in before.items():
            if os.environ.get(key) != value:
                os.environ[key] = value


def process_high_water_bytes() -> Optional[int]:
    """The largest resident set this process has had since it started, in bytes; None where the OS keeps none."""
    if resource is not None:
        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return maxrss if sys.platform == "darwin" else maxrss * 1024
    return getattr(psutil.Process(os.getpid()).memory_info(), "peak_wset", None)


class _RssSampler:
    """Samples the process's resident set on a daemon thread and keeps the largest reading."""

    def __init__(self, process: psutil.Process, interval: float) -> None:
        self._process = process
        self._interval = interval
        self._stop = threading.Event()
        self.max_rss = process.memory_info().rss
        self._thread = threading.Thread(target=self._run, name="resource_tracker_rss", daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self.max_rss = max(self.max_rss, self._process.memory_info().rss)

    def __enter__(self) -> "_RssSampler":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()
        self.max_rss = max(self.max_rss, self._process.memory_info().rss)


@contextmanager
def resource_tracker(name: str = "resource_usage", context: Optional[Any] = None):
    """
    Context manager to track execution time, CPU and peak memory usage.

    Peak memory is the largest resident set while the block ran. When the block set a new record for the
    process, the operating system's high-water mark gives it exactly; otherwise it is the largest of readings
    taken every RSS_SAMPLE_INTERVAL_SEC, which can miss a shorter spike.

    Args:
        name: Name of the resource being tracked
        context: Optional Dagster context. If provided, metadata will be logged to Dagster.
    """
    process = psutil.Process(os.getpid())
    start_time = time.perf_counter()
    start_mem = process.memory_info().rss
    start_high_water = process_high_water_bytes()

    # Start CPU tracking
    process.cpu_percent(interval=None)

    data = {"name": name, "start_time": start_time, "start_mem": start_mem}
    with _RssSampler(process, RSS_SAMPLE_INTERVAL_SEC) as sampler:
        yield data

    end_time = time.perf_counter()
    end_mem = process.memory_info().rss
    cpu_usage = process.cpu_percent(interval=None)
    end_high_water = process_high_water_bytes()

    duration = end_time - start_time
    cpu_usage_percent = cpu_usage
    memory_delta = end_mem - start_mem
    peak_bytes = max(start_mem, end_mem, sampler.max_rss)
    if start_high_water is not None and end_high_water is not None and end_high_water > start_high_water:
        peak_bytes = max(peak_bytes, end_high_water)
    peak_memory_mb = peak_bytes / (1024 * 1024)
    memory_delta_mb = (end_mem - start_mem) / (1024 * 1024)

    report = ResourceReport(
        name=name,
        duration=duration,
        cpu_usage_percent=cpu_usage_percent,
        peak_memory_mb=peak_memory_mb,
        memory_delta_mb=memory_delta_mb,
        start_time=start_time,
        end_time=end_time,
        start_mem=start_mem,
        end_mem=end_mem,
        memory_delta=memory_delta
    )
    
    # Store report in the data dict so calling code can access it
    data["report"] = report

    # Log to Eliot/standard logger
    try:
        from dagster import get_dagster_logger
        logger = get_dagster_logger()
        logger.info(
            f"📊 Resource Report [{name}]: Duration: {report.duration:.2f}s, "
            f"CPU: {report.cpu_usage_percent:.1f}%, Peak RAM: {report.peak_memory_mb:.2f}MB"
        )
    except Exception:
        pass

    # If running inside a Dagster context, log metadata
    if context is not None:
        try:
            from dagster import MetadataValue
            
            # Clean name for metadata key
            clean_key = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')
            if not clean_key:
                clean_key = "resource_usage"
            
            # Dagster 1.13.x: context.log.info() has no metadata kwarg; use add_output_metadata
            # Note: context.log.info does not take metadata, use add_output_metadata or log separately
            # For assets, the standard way is to return Output with metadata, 
            # but inside the asset we can use context.add_output_metadata
            context.add_output_metadata({
                f"{clean_key}_duration_sec": MetadataValue.float(round(report.duration, 2)),
                f"{clean_key}_cpu_percent": MetadataValue.float(round(report.cpu_usage_percent, 1)),
                f"{clean_key}_peak_memory_mb": MetadataValue.float(round(report.peak_memory_mb, 2)),
                f"{clean_key}_memory_delta_mb": MetadataValue.float(round(report.memory_delta_mb, 2)),
            })
        except Exception:
            # Metadata logging failed
            pass


def resolve_worker_counts(
    download_workers: Optional[int] = None,
    workers: Optional[int] = None,
    parquet_workers: Optional[int] = None,
) -> tuple[int, int, int]:
    """Resolve worker counts from parameters or environment.

    - download_workers: from JUST_DNA_PIPELINES_DOWNLOAD_WORKERS or CPU count
    - workers: from JUST_DNA_PIPELINES_WORKERS via get_default_workers()
    - parquet_workers: from JUST_DNA_PIPELINES_PARQUET_WORKERS or default of 4
    """
    # Load .env if present (does not override existing env vars)
    env_path = load_env(override=False)
    if env_path:
        with start_action(action_type="load_env", env_path=env_path):
            pass

    env_dl = os.getenv("JUST_DNA_PIPELINES_DOWNLOAD_WORKERS")
    env_workers = os.getenv("JUST_DNA_PIPELINES_WORKERS")
    env_parquet = os.getenv("JUST_DNA_PIPELINES_PARQUET_WORKERS")

    resolved_download = (
        int(os.getenv("JUST_DNA_PIPELINES_DOWNLOAD_WORKERS", os.cpu_count() or 1))
        if download_workers is None
        else max(1, int(download_workers))
    )
    resolved_workers = get_default_workers() if workers is None else max(1, int(workers))
    resolved_parquet = get_parquet_workers() if parquet_workers is None else max(1, int(parquet_workers))

    with start_action(
        action_type="resolve_worker_counts",
        JUST_DNA_PIPELINES_DOWNLOAD_WORKERS=env_dl,
        JUST_DNA_PIPELINES_WORKERS=env_workers,
        JUST_DNA_PIPELINES_PARQUET_WORKERS=env_parquet,
        resolved_download=resolved_download,
        resolved_workers=resolved_workers,
        resolved_parquet=resolved_parquet,
    ):
        pass
    return resolved_download, resolved_workers, resolved_parquet





