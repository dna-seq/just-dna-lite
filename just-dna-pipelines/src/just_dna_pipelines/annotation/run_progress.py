"""What a Dagster step tells whoever runs it in this process: how far it has come, what it could not do, its answer.

A step that works through many units (a polygenic scoring run's ids) calls :func:`report_progress`; a caller that
executes the job in its own process hears of it inside :func:`listen_to_progress` and can write it where a person
follows the job (``lite_mcp.prs_worker`` writes ``job.json``). With nobody listening, as in a run started from the
Dagster UI, a report goes nowhere and the step's own log lines are what is left.

A step that did its work but not all of it (two of ten scores have no scoring file) succeeds, warns in its log and
says what is missing under :data:`SHORTFALL_KEY` in its materialization, where the caller reads it.

A command that prints what a step computed takes it inside :func:`collect_answer`: the step hands over the objects it
has (:func:`give_answer`), some of which it stores nowhere (a model that could not be assessed).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Optional

#: Materialization metadata: what a step that succeeded could not do, in words; absent when nothing is missing.
SHORTFALL_KEY = "not_done"

#: Units done, units in all, and what is being done now where the units do not say it.
ProgressListener = Callable[[int, int, Optional[str]], None]

_listener: ContextVar[Optional[ProgressListener]] = ContextVar("run_progress_listener", default=None)


@contextmanager
def listen_to_progress(listener: ProgressListener) -> Iterator[None]:
    """Have *listener* called with every report made while the block runs, in this thread's context."""
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)


def report_progress(done: int, total: int, doing: Optional[str] = None) -> None:
    listener = _listener.get()
    if listener is not None:
        listener(done, total, doing)


_answers: ContextVar[Optional[list[Any]]] = ContextVar("run_answers", default=None)


@contextmanager
def collect_answer() -> Iterator[list[Any]]:
    """The list every :func:`give_answer` made while the block runs adds to, in this thread's context."""
    answers: list[Any] = []
    token = _answers.set(answers)
    try:
        yield answers
    finally:
        _answers.reset(token)


def give_answer(answer: Any) -> None:
    answers = _answers.get()
    if answers is not None:
        answers.append(answer)
