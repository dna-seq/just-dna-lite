"""A user's cohorts: named groups of samples, saved with the user's data (docs/UI_REWRITE_PLAN.md, "Cohorts in the
sample panel"; Anton, 2026-12-21: "we have cohorts on the left plus sample registry and when we click it opens on the
right").

One file per user, ``<output>/users/<user>/cohorts.json`` (the user output directory the API and the web UI share), so
both UIs read the same cohorts. It holds a list of cohorts, newest first; each has an id the API names it by, a name
(may be empty), and its members (sample ids, ``user/sample``, in the order they were added). Comparisons of a cohort
are written beside it, in ``<user>/comparisons/`` (the folder ``pipelines compare-report`` writes to).

A file written before the list (``current`` and ``previous``, 2026-12-21 only) is read as the two cohorts it held, the
current one first, and is written in the new shape at the next change.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.lite_mcp.catalog import write_json
from just_dna_pipelines.lite_mcp.jobs import utc_now

COHORTS_FILE = "cohorts.json"
COMPARISONS_DIR = "comparisons"
COHORT_ID_PREFIX = "c-"


class Cohort(BaseModel):
    """One named group of samples."""

    cohort_id: str = Field(description="The id the API names the cohort by; stays the same when it is renamed")
    name: str = Field("", description="The cohort's name; empty when unnamed")
    members: list[str] = Field(default_factory=list, description="Sample ids (user/sample), in the order they were added")
    created_at: str = Field(description="ISO-8601, UTC")
    updated_at: str = Field(description="ISO-8601, UTC")


class CohortList(BaseModel):
    """A user's cohorts, newest first."""

    cohorts: list[Cohort] = Field(default_factory=list)
    updated_at: Optional[str] = Field(None, description="ISO-8601, UTC; None before the first change")


class CohortNotFound(KeyError):
    """No cohort of that id for the user."""


def user_dir(user: str) -> Path:
    return get_user_output_dir() / user


def cohorts_path(user: str) -> Path:
    return user_dir(user) / COHORTS_FILE


def comparisons_dir(user: str) -> Path:
    return user_dir(user) / COMPARISONS_DIR


def new_cohort_id() -> str:
    return f"{COHORT_ID_PREFIX}{secrets.token_hex(4)}"


def _from_current_and_previous(raw: dict[str, Any]) -> CohortList:
    """The cohorts a file of the first shape held (``current``, ``previous`` and their names), current first; an empty
    previous cohort is left out, an empty current one too unless it has a name."""
    stamp = raw.get("updated_at") or utc_now()
    found: list[Cohort] = []
    for members_key, name_key in (("current", "current_name"), ("previous", "previous_name")):
        members = list(raw.get(members_key) or [])
        name = str(raw.get(name_key) or "")
        if members or name:
            found.append(Cohort(cohort_id=new_cohort_id(), name=name, members=members, created_at=stamp, updated_at=stamp))
    return CohortList(cohorts=found, updated_at=raw.get("updated_at"))


def read_cohorts(user: str) -> CohortList:
    """The user's cohorts; an empty list when the user has never saved any."""
    path = cohorts_path(user)
    if not path.is_file():
        return CohortList()
    raw = json.loads(path.read_text(encoding="utf-8"))
    if "cohorts" not in raw and ("current" in raw or "previous" in raw):
        converted = _from_current_and_previous(raw)
        # Written once, so the ids it was given stay the ids the UI was told.
        write_json(path, converted.model_dump(mode="json"))
        return converted
    return CohortList.model_validate(raw)


def save_cohorts(user: str, state: CohortList) -> CohortList:
    """Write the list (temp file, then replace) and return it as written."""
    stamped = state.model_copy(update={"updated_at": utc_now()})
    write_json(cohorts_path(user), stamped.model_dump(mode="json"))
    return stamped


def get_cohort(user: str, cohort_id: str) -> Cohort:
    for cohort in read_cohorts(user).cohorts:
        if cohort.cohort_id == cohort_id:
            return cohort
    raise CohortNotFound(cohort_id)


def create_cohort(user: str, name: str, members: list[str]) -> Cohort:
    """A new cohort, put first in the list."""
    state = read_cohorts(user)
    now = utc_now()
    cohort = Cohort(cohort_id=new_cohort_id(), name=name, members=members, created_at=now, updated_at=now)
    save_cohorts(user, state.model_copy(update={"cohorts": [cohort, *state.cohorts]}))
    return cohort


def update_cohort(user: str, cohort_id: str, name: Optional[str] = None, members: Optional[list[str]] = None) -> Cohort:
    """Rename a cohort, set its members, or both; what is None stays as it was. Its place in the list stays too."""
    state = read_cohorts(user)
    changed: Optional[Cohort] = None
    updated: list[Cohort] = []
    for cohort in state.cohorts:
        if cohort.cohort_id == cohort_id:
            changes: dict[str, Any] = {"updated_at": utc_now()}
            if name is not None:
                changes["name"] = name
            if members is not None:
                changes["members"] = members
            cohort = cohort.model_copy(update=changes)
            changed = cohort
        updated.append(cohort)
    if changed is None:
        raise CohortNotFound(cohort_id)
    save_cohorts(user, state.model_copy(update={"cohorts": updated}))
    return changed


def delete_cohort(user: str, cohort_id: str) -> None:
    """Remove a cohort from the list; its comparisons stay in ``comparisons/``."""
    state = read_cohorts(user)
    kept = [c for c in state.cohorts if c.cohort_id != cohort_id]
    if len(kept) == len(state.cohorts):
        raise CohortNotFound(cohort_id)
    save_cohorts(user, state.model_copy(update={"cohorts": kept}))
