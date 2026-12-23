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
import psutil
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
    [(1024, 64, "32GB"), (1024, None, "128GB"), (8, None, "4GB"), (7.6, None, "3GB")],
    ids=["job-cap", "machine-capped-at-128", "small-machine-no-floor", "an-8-GB-machine-as-it-reports"],
)
def test_the_memory_limit_follows_the_usable_memory(
    monkeypatch: pytest.MonkeyPatch, machine_gb: float, cap_gb: int | None, expected: str
) -> None:
    monkeypatch.setattr(configs.psutil, "virtual_memory", lambda: type("M", (), {"total": machine_gb * GIB})())
    monkeypatch.setattr(configs, "cgroup_memory_limit_bytes", lambda: None if cap_gb is None else cap_gb * GIB)
    assert configs.get_default_duckdb_memory_limit() == expected
    assert int(expected.removesuffix("GB")) * GIB < min(machine_gb, cap_gb or machine_gb) * GIB


def test_threads_follow_the_cpus_this_process_may_use() -> None:
    # macOS has no sched_getaffinity: there the code counts logical CPUs (the Nix workflow runs on macOS and
    # failed here on every run until 2026-12-23).
    allowed = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (psutil.cpu_count(logical=True) or 4)
    assert configs.usable_cpu_count() == allowed
    assert configs.get_default_duckdb_threads() == max(2, min(int(allowed * 0.75), 16))


def test_each_connection_spills_to_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two runs on one node shared /tmp/duckdb_temp and removed each other's spill files mid-join."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first, second = configs.duckdb_temp_dir(), configs.duckdb_temp_dir()
    assert first != second
    assert Path(first).parent == Path(second).parent == tmp_path
    assert configs.duckdb_temp_dir("/somewhere/chosen") == "/somewhere/chosen"


@pytest.fixture
def no_temp_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in configs.TEMP_DIR_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def test_a_run_spills_beside_its_output_in_a_hidden_folder_of_its_own(tmp_path: Path, no_temp_variable: None) -> None:
    """Many desktops mount /tmp in RAM: a spill there spends the memory the cap was meant to save."""
    output = tmp_path / "users" / "u" / "sample"
    first, second = configs.duckdb_temp_dir(beside=output), configs.duckdb_temp_dir(beside=output)
    assert first != second
    assert Path(first).parent == Path(second).parent == output
    assert Path(first).name.startswith(".duckdb_spill_")


def test_a_temp_folder_the_environment_names_wins_over_the_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Slurm job names its node-local scratch in TMPDIR; the spill goes there, not to the output's disk."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("TMPDIR", str(scratch))
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    assert Path(configs.duckdb_temp_dir(beside=tmp_path / "output")).parent == scratch
    assert not (tmp_path / "output").exists()


def test_a_configured_folder_is_used_as_it_is_and_never_removed(tmp_path: Path, no_temp_variable: None) -> None:
    chosen = tmp_path / "chosen"
    chosen.mkdir()
    assert configs.duckdb_temp_dir(str(chosen), beside=tmp_path / "output") == str(chosen)
    configs.remove_duckdb_temp_dir(str(chosen), str(chosen))
    assert chosen.is_dir()
    made = Path(configs.duckdb_temp_dir(beside=tmp_path / "output"))
    (made / "left.tmp").write_bytes(b"x")
    configs.remove_duckdb_temp_dir(str(made), str(chosen))
    assert not made.exists()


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
