"""DuckDB sizes itself from the memory and CPUs the process may use, not the whole machine.

On a 64 GB Slurm job the machine-wide reading gave DuckDB 128 GB, and the kernel killed both public
genome runs at the Ensembl join (2026-11-29). The cgroup tree here is written at test time.
"""

from __future__ import annotations

import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import multiprocessing
import pytest

from just_dna_pipelines.annotation import configs
from just_dna_pipelines.annotation.duckdb_assets import configure_duckdb_for_memory_efficiency

GIB = 1024**3


def _cgroup(tmp_path: Path, limits: dict[str, str]) -> tuple[Path, Path]:
    root = tmp_path / "cgroup"
    for relative, value in limits.items():
        node = root / relative if relative else root
        node.mkdir(parents=True, exist_ok=True)
        (node / "memory.max").write_text(f"{value}\n")
    proc = tmp_path / "proc_cgroup"
    proc.write_text("0::/slurm/job_1/step_batch\n")
    (root / "slurm/job_1/step_batch").mkdir(parents=True, exist_ok=True)
    return root, proc


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        ({"slurm/job_1": str(64 * GIB), "slurm/job_1/step_batch": "max"}, 64 * GIB),  # the job's cap, from a parent
        ({"slurm": str(32 * GIB), "slurm/job_1": str(64 * GIB)}, 32 * GIB),  # the tightest one wins
        ({"slurm/job_1/step_batch": "max"}, None),  # unlimited everywhere
        ({}, None),  # no memory controller files at all
    ],
    ids=["parent-cap", "tightest", "unlimited", "no-files"],
)
def test_the_tightest_cgroup_limit_is_read(tmp_path: Path, limits: dict[str, str], expected: int | None) -> None:
    root, proc = _cgroup(tmp_path, limits)
    assert configs.cgroup_memory_limit_bytes(root, proc) == expected


def test_no_cgroup_file_means_no_limit(tmp_path: Path) -> None:
    assert configs.cgroup_memory_limit_bytes(tmp_path, tmp_path / "missing") is None


@pytest.mark.parametrize(
    ("machine_gb", "cap_gb", "expected"),
    [(1024, 64, "48GB"), (1024, None, "128GB"), (8, None, "6GB")],
    ids=["job-cap", "machine-capped-at-128", "small-machine-no-floor"],
)
def test_the_memory_limit_follows_the_usable_memory(
    monkeypatch: pytest.MonkeyPatch, machine_gb: int, cap_gb: int | None, expected: str
) -> None:
    monkeypatch.setattr(configs.psutil, "virtual_memory", lambda: type("M", (), {"total": machine_gb * GIB})())
    monkeypatch.setattr(configs, "cgroup_memory_limit_bytes", lambda: None if cap_gb is None else cap_gb * GIB)
    assert configs.get_default_duckdb_memory_limit() == expected
    assert int(expected.removesuffix("GB")) * GIB < min(machine_gb, cap_gb or machine_gb) * GIB


def test_threads_follow_the_cpus_this_process_may_use() -> None:
    allowed = len(os.sched_getaffinity(0))
    assert configs.usable_cpu_count() == allowed
    assert configs.get_default_duckdb_threads() == max(2, min(int(allowed * 0.75), 16))


def test_each_connection_spills_to_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two runs on one node shared /tmp/duckdb_temp and removed each other's spill files mid-join."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first, second = configs.duckdb_temp_dir(), configs.duckdb_temp_dir()
    assert first != second
    assert Path(first).parent == Path(second).parent == tmp_path
    assert configs.duckdb_temp_dir("/somewhere/chosen") == "/somewhere/chosen"


def _spill(tmp: str) -> int:
    """One process, one connection, made to spill under a small memory limit."""
    tempfile.tempdir = tmp
    con = duckdb.connect()
    configure_duckdb_for_memory_efficiency(con)
    con.execute("SET memory_limit='64MB'")
    con.execute("SET threads=2")
    rows = con.execute(
        "SELECT count(*) FROM (SELECT md5(range::VARCHAR) AS v FROM range(6000000) ORDER BY v)"
    ).fetchone()[0]
    con.close()
    return rows


def test_two_spilling_processes_do_not_break_each_other(tmp_path: Path) -> None:
    """Two processes spill at once, as two Slurm jobs on one node did; both must finish."""
    with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn")) as pool:
        assert list(pool.map(_spill, [str(tmp_path)] * 2)) == [6_000_000, 6_000_000]
