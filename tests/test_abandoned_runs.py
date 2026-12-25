"""A run whose process was killed is ended in Dagster by whoever starts next, and a run still at work never is.

The processes are real: each executes a Dagster job of one endless step, and one of them is killed with SIGKILL, as the
system does when memory runs out. Until 2026-12-25 only a job's own worker was looked after, so a run of `uv run
annotate`, of the web UI or of a job that died earlier read STARTED for ever.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import psutil
import pytest
from dagster import DagsterInstance, DagsterRunStatus, job, op
from typer.testing import CliRunner

from just_dna_lite.cli import app
from just_dna_pipelines.annotation import abandoned_runs
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.lite_mcp import server
from webui import dagster_reads

ENDLESS_RUN = """
import sys, time
from dagster import DagsterInstance, job, op
@op
def endless():
    print("at work", flush=True)
    time.sleep(300)
@job
def endless_job():
    endless()
endless_job.execute_in_process(instance=DagsterInstance.get(), run_id=sys.argv[1], raise_on_error=False)
"""


@op
def _nothing() -> None:
    pass


@job
def _trivial_job() -> None:
    _nothing()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("DAGSTER_HOME", "dagster")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    ensure_dagster_home()
    return tmp_path


@pytest.fixture
def two_runs(home: Path) -> Iterator[tuple[str, int, str]]:
    """The run of a killed process with that process's id, and the run of one still at work."""
    started = []
    for _ in range(2):
        run_id = str(uuid.uuid4())
        process = subprocess.Popen([sys.executable, "-c", ENDLESS_RUN, run_id], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True)
        started.append((run_id, process))
    try:
        for _, process in started:
            assert process.stdout.readline() == "at work\n"
        (dead, killed), (alive, _) = started
        killed.send_signal(signal.SIGKILL)
        killed.wait(timeout=30)
        yield dead, killed.pid, alive
    finally:
        for _, process in started:
            process.kill()
            process.wait(timeout=30)


def _command_line() -> None:
    result = CliRunner().invoke(app, ["cleanup-runs"])
    assert result.exit_code == 0, result.output
    assert "Ended 1 run(s)" in result.output and "still running, left alone" in result.output


@pytest.mark.parametrize("starts", [server.settle_dead_jobs, dagster_reads.end_runs_of_dead_processes, _command_line],
                         ids=["api-or-mcp-server", "web-ui", "cleanup-runs"])
def test_only_the_run_of_the_killed_process_is_ended(two_runs: tuple[str, int, str], starts: Callable[[], object]) -> None:
    dead, pid, alive = two_runs
    with DagsterInstance.get() as instance:
        assert {instance.get_run_by_id(r).status for r in (dead, alive)} == {DagsterRunStatus.STARTED}
        assert not abandoned_runs.none_in_progress()
        starts()
        assert instance.get_run_by_id(dead).status == DagsterRunStatus.FAILURE
        assert instance.get_run_by_id(alive).status == DagsterRunStatus.STARTED
        said = [entry.message for entry in instance.all_logs(dead)]
        assert any(f"The process running this ({pid}) ended without finishing it" in words for words in said), said
        assert abandoned_runs.end_abandoned_runs(instance) == []                      # said once


def test_a_dry_run_changes_nothing_and_a_run_being_stopped_ends_as_canceled(two_runs: tuple[str, int, str]) -> None:
    dead, _, alive = two_runs
    result = CliRunner().invoke(app, ["cleanup-runs", "--dry-run"])
    assert "1 run(s) to end; nothing was changed" in result.output, result.output
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(dead).status == DagsterRunStatus.STARTED
        instance.report_run_canceling(instance.get_run_by_id(dead))
        assert [r.run_id for r in abandoned_runs.end_abandoned_runs(instance)] == [dead]
        assert instance.get_run_by_id(dead).status == DagsterRunStatus.CANCELED


def test_a_run_no_process_is_known_for_is_left_alone(home: Path) -> None:
    with DagsterInstance.get() as instance:
        run = instance.create_run_for_job(_trivial_job, status=DagsterRunStatus.STARTED)
        assert [r.process for r in abandoned_runs.runs_in_progress(instance)] == ["unknown"]
        assert abandoned_runs.end_abandoned_runs(instance) == []
        assert instance.get_run_by_id(run.run_id).status == DagsterRunStatus.STARTED


def test_a_process_id_that_passed_to_another_program_is_not_the_run_s_process() -> None:
    here = os.getpid()
    born = psutil.Process(here).create_time()
    assert abandoned_runs._still_runs(here, time.time())
    assert not abandoned_runs._still_runs(here, born - 60)          # an event written before this process existed


def test_a_server_with_no_run_in_progress_opens_no_dagster(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with DagsterInstance.get() as instance:
        _trivial_job.execute_in_process(instance=instance)

    def opened() -> None:
        raise AssertionError("Dagster was opened")

    monkeypatch.setattr(abandoned_runs, "end_abandoned_runs", opened)
    monkeypatch.setattr(server, "write_traceback", opened)          # what a failure inside would reach
    monkeypatch.setattr(server.DagsterInstance, "get", staticmethod(opened))
    assert abandoned_runs.none_in_progress()
    server.settle_dead_jobs()


def test_a_run_table_that_cannot_be_read_is_never_taken_for_an_empty_one(home: Path) -> None:
    database = home / "dagster" / "history" / "runs.db"
    assert not abandoned_runs.none_in_progress(home / "nowhere")
    for suffix in ("-wal", "-shm"):
        database.with_name(database.name + suffix).unlink(missing_ok=True)
    database.write_bytes(b"not a database")
    assert not abandoned_runs.none_in_progress()
