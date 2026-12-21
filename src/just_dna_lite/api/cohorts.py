"""A user's cohorts: the sample panel's state, saved with the user's data (docs/UI_REWRITE_PLAN.md, "Cohorts in the
sample panel").

One file per user, ``<output>/users/<user>/cohorts.json`` (the user output directory the API and the web UI share), so
both UIs read the same cohort. It holds the ``current`` cohort (sample ids, ``user/sample``, in the order they were
added) and the ``previous`` one, the last cohort the user replaced. Comparisons of a cohort are written beside it, in
``<user>/comparisons/`` (the folder ``pipelines compare-report`` writes to).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.lite_mcp.catalog import write_json
from just_dna_pipelines.lite_mcp.jobs import utc_now

COHORTS_FILE = "cohorts.json"
COMPARISONS_DIR = "comparisons"


class CohortState(BaseModel):
    """A user's current cohort and the one it replaced."""

    current: list[str] = Field(default_factory=list, description="Sample ids (user/sample) of the current cohort, in order")
    previous: list[str] = Field(default_factory=list, description="The cohort the current one replaced; empty when none")
    current_name: str = Field("", description="The current cohort's name; empty when unnamed")
    previous_name: str = Field("", description="The previous cohort's name; empty when unnamed")
    updated_at: Optional[str] = Field(None, description="ISO-8601, UTC; None before the first change")


def user_dir(user: str) -> Path:
    return get_user_output_dir() / user


def cohorts_path(user: str) -> Path:
    return user_dir(user) / COHORTS_FILE


def comparisons_dir(user: str) -> Path:
    return user_dir(user) / COMPARISONS_DIR


def read_cohorts(user: str) -> CohortState:
    """The user's cohorts; empty ones when the user has never saved any."""
    path = cohorts_path(user)
    if not path.is_file():
        return CohortState()
    return CohortState.model_validate_json(path.read_text(encoding="utf-8"))


def save_cohorts(user: str, state: CohortState) -> CohortState:
    """Write the state (temp file, then replace) and return it as written."""
    stamped = state.model_copy(update={"updated_at": utc_now()})
    write_json(cohorts_path(user), stamped.model_dump(mode="json"))
    return stamped


def set_current(user: str, members: list[str]) -> CohortState:
    """Replace the current cohort's members; the previous cohort stays as it was."""
    return save_cohorts(user, read_cohorts(user).model_copy(update={"current": members}))


def set_current_name(user: str, name: str) -> CohortState:
    """Name the current cohort (Anton, 2026-12-21: "we can name cohort"); an empty name unnames it."""
    return save_cohorts(user, read_cohorts(user).model_copy(update={"current_name": name}))


def start_new(user: str, members: list[str], name: str = "") -> CohortState:
    """Begin a new current cohort with *members*; the one it replaces, with its name, becomes ``previous``."""
    state = read_cohorts(user)
    return save_cohorts(user, CohortState(current=members, previous=state.current, current_name=name,
                                          previous_name=state.current_name))


def restore_previous(user: str) -> CohortState:
    """Make the previous cohort current again; the one it replaces becomes ``previous`` (so a second restore undoes it).
    Names travel with their cohorts."""
    state = read_cohorts(user)
    return save_cohorts(user, CohortState(current=state.previous, previous=state.current,
                                          current_name=state.previous_name, previous_name=state.current_name))
