"""Runs whose process is gone, ended in Dagster.

A run executes in a process of its own (a job's worker, ``uv run annotate``, the web UI's spawned child, Dagster's own
launcher). When that process is killed or crashes nobody tells Dagster, and the run reads STARTED for ever. A job's
own runs are ended as soon as its worker is found dead (``lite_mcp.server.close_dead_runs``); this finds every other
one, whoever started it and however long ago, by the process ids Dagster keeps on a run's events.

**A run is ended only when it is shown to be dead**: its events name at least one process, and none of them still
runs. A process that started after the event is another program that was given the same id. A run whose events name no
process is left alone. The ids are this machine's, as a Dagster home on SQLite is.
"""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from typing import Literal, Optional

import psutil
from dagster import DagsterInstance, DagsterRunStatus, RunsFilter
from pydantic import BaseModel, Field

from just_dna_pipelines.lite_mcp.turn import START_TOLERANCE_SECONDS

#: The statuses in which some process should be at work on the run.
IN_PROGRESS = (DagsterRunStatus.STARTING, DagsterRunStatus.STARTED, DagsterRunStatus.CANCELING)

#: A run being launched is named by its launcher only until its own process has written its first event.
LAUNCH_GRACE_SECONDS = 120.0


class RunInProgress(BaseModel):
    """A run Dagster holds for in progress, and what its processes say."""

    run_id: str
    job_name: str
    partition: Optional[str]
    status: str
    process: Literal["alive", "gone", "unknown"] = Field(description="unknown: its events name no process")
    pids: list[int] = Field(description="The processes its events name, in order")


def _still_runs(pid: int, seen_at: float) -> bool:
    """Whether the process that wrote an event at *seen_at* is still there. One that cannot be read counts as there."""
    try:
        process = psutil.Process(pid)
        return process.status() != psutil.STATUS_ZOMBIE and process.create_time() <= seen_at + START_TOLERANCE_SECONDS
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        return True


def runs_in_progress(instance: DagsterInstance) -> list[RunInProgress]:
    """Every run Dagster holds for in progress, each with whether a process is still at work on it."""
    found: list[RunInProgress] = []
    for run in instance.get_runs(filters=RunsFilter(statuses=list(IN_PROGRESS))):
        first_seen: dict[int, float] = {}
        latest = 0.0
        for entry in instance.all_logs(run.run_id):
            latest = max(latest, entry.timestamp)
            if entry.dagster_event is not None and entry.dagster_event.pid is not None:
                first_seen.setdefault(entry.dagster_event.pid, entry.timestamp)
        launching = run.status == DagsterRunStatus.STARTING and time.time() - latest < LAUNCH_GRACE_SECONDS
        if not first_seen:
            process = "unknown"
        elif launching or any(_still_runs(pid, at) for pid, at in first_seen.items()):
            process = "alive"
        else:
            process = "gone"
        found.append(RunInProgress(run_id=run.run_id, job_name=run.job_name, status=run.status.value, process=process,
                                   partition=run.tags.get("dagster/partition"), pids=list(first_seen)))
    return found


def end_abandoned_runs(instance: DagsterInstance) -> list[RunInProgress]:
    """End the runs whose process is gone, one being canceled as canceled and any other as failed, and return them."""
    ended: list[RunInProgress] = []
    for found in runs_in_progress(instance):
        run = instance.get_run_by_id(found.run_id)
        if found.process != "gone" or run is None or run.is_finished:    # it may have ended since it was listed
            continue
        words = (f"The process running this ({', '.join(map(str, found.pids))}) ended without finishing it: it was "
                 "stopped or killed (by the system when memory runs out, for example), or it crashed.")
        if run.status == DagsterRunStatus.CANCELING:
            instance.report_run_canceled(run, message=words)
        else:
            instance.report_run_failed(run, message=words)
        ended.append(found)
    return ended


def none_in_progress(dagster_home: Optional[Path] = None) -> bool:
    """Whether the run table surely holds no run in progress, asked of its SQLite file directly: opening Dagster costs
    a server about a second at every start. Anything unexpected (no such column, another storage) is a no."""
    database = (dagster_home or Path(os.environ["DAGSTER_HOME"])) / "history" / "runs.db"
    if not database.is_file():
        return False
    marks = ", ".join("?" * len(IN_PROGRESS))
    try:
        connection = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            found = connection.execute(f"SELECT 1 FROM runs WHERE status IN ({marks}) LIMIT 1",
                                       [status.value for status in IN_PROGRESS]).fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return False
    return found is None
