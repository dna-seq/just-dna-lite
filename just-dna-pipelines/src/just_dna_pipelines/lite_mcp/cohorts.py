"""A user's cohorts: named groups of samples, saved with the user's data (docs/UI_REWRITE_PLAN.md, "Cohorts in the
sample panel"; Anton, 2026-12-21: cohorts on the left, each opening with the same parts as a sample plus *About cohort*).

One file per user, ``<output>/users/<user>/cohorts.json`` (the user output directory the API and the web UI share), so
both UIs read the same cohorts. It holds a list of cohorts, newest first; each has an id the API names it by, a name
and a description (both may be empty; the description is *About cohort*'s text), and its members (sample ids,
``user/sample``, in the order they were added). Comparisons of a cohort are written beside it, in
``<user>/comparisons/`` (the folder ``pipelines compare-report`` writes to).

The first two cohorts of the list are also served as ``current`` and ``previous`` (with their names), the shape the
cohort strip on main was built on: ``set_current`` edits the first, ``start_new`` puts a new one first, and
``restore_previous`` swaps the first two, so a second restore undoes it. A file of that first shape (``current`` and
``previous`` keys, 2026-12-21 only) is read as the two cohorts it held and written in the list shape once, so the ids it
was given stay the ids the UI was told.

Every change is a read, a change and an atomic write (temp file, then replace) under one lock per process, so two
requests of the API, which serves from a thread pool, never lose each other's edit.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable, Optional

from filelock import FileLock
from pydantic import BaseModel, Field, computed_field

from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.lite_mcp.catalog import write_json
from just_dna_pipelines.lite_mcp.jobs import utc_now

COHORTS_FILE = "cohorts.json"
COMPARISONS_DIR = "comparisons"
COHORT_ID_PREFIX = "c-"
COHORT_ID_PATTERN = re.compile(r"^c-[0-9a-f]{8}$")

_WRITE_LOCK = threading.Lock()


class CohortFileBroken(ValueError):
    """The user's cohorts.json is not readable JSON; nothing is written over it."""


@contextmanager
def _locked(user: str) -> Iterator[None]:
    """This process's lock, then a file lock beside the user's cohorts.json: the MCP server and the API are separate
    processes (``uv run start``), and both read, edit and write the file."""
    path = cohorts_path(user)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITE_LOCK, FileLock(str(path.with_name(f".{path.name}.lock")), timeout=30):
        yield


class Cohort(BaseModel):
    """One named group of samples."""

    cohort_id: str = Field(description="The id the API names the cohort by; stays the same when it is renamed")
    name: str = Field("", description="The cohort's name; empty when unnamed")
    description: str = Field("", description="About cohort: free text the user writes; empty when none")
    members: list[str] = Field(default_factory=list, description="Sample ids (user/sample), in the order they were added")
    created_at: str = Field(description="ISO-8601, UTC")
    updated_at: str = Field(description="ISO-8601, UTC")
    not_downloaded: list[str] = Field(
        default_factory=list,
        description="Members that are public genomes not on this machine yet (set when served, never stored)",
    )
    missing: list[str] = Field(
        default_factory=list,
        description="Members that are no sample of this machine and no public genome to download, such as a deleted "
                    "sample (set when served, never stored)",
    )


class CohortList(BaseModel):
    """A user's cohorts, newest first, as stored."""

    cohorts: list[Cohort] = Field(default_factory=list)
    updated_at: Optional[str] = Field(None, description="ISO-8601, UTC; None before the first change")


class CohortState(CohortList):
    """The list, plus its first two cohorts as ``current`` and ``previous`` (empty when there are fewer)."""

    @computed_field(description="Members of the first cohort; empty when none")  # type: ignore[prop-decorator]
    @property
    def current(self) -> list[str]:
        return self.cohorts[0].members if self.cohorts else []

    @computed_field(description="Members of the second cohort; empty when none")  # type: ignore[prop-decorator]
    @property
    def previous(self) -> list[str]:
        return self.cohorts[1].members if len(self.cohorts) > 1 else []

    @computed_field(description="Name of the first cohort")  # type: ignore[prop-decorator]
    @property
    def current_name(self) -> str:
        return self.cohorts[0].name if self.cohorts else ""

    @computed_field(description="Name of the second cohort")  # type: ignore[prop-decorator]
    @property
    def previous_name(self) -> str:
        return self.cohorts[1].name if len(self.cohorts) > 1 else ""


class CohortNotFound(KeyError):
    """No cohort of that id for the user."""


class NoPreviousCohort(LookupError):
    """``restore_previous`` with fewer than two cohorts."""


def user_dir(user: str) -> Path:
    return get_user_output_dir() / user


def cohorts_path(user: str) -> Path:
    return user_dir(user) / COHORTS_FILE


def comparisons_dir(user: str) -> Path:
    return user_dir(user) / COMPARISONS_DIR


def new_cohort_id() -> str:
    return f"{COHORT_ID_PREFIX}{secrets.token_hex(4)}"


def _new_cohort(name: str, members: list[str], description: str = "") -> Cohort:
    now = utc_now()
    return Cohort(cohort_id=new_cohort_id(), name=name, description=description, members=members, created_at=now,
                  updated_at=now)


def _from_current_and_previous(raw: dict[str, Any]) -> CohortList:
    """The cohorts a file of the first shape held, current first; an empty previous cohort is left out, an empty
    current one too unless it has a name."""
    stamp = raw.get("updated_at") or utc_now()
    found: list[Cohort] = []
    for members_key, name_key in (("current", "current_name"), ("previous", "previous_name")):
        members = list(raw.get(members_key) or [])
        name = str(raw.get(name_key) or "")
        if members or name:
            found.append(Cohort(cohort_id=new_cohort_id(), name=name, members=members, created_at=stamp,
                                updated_at=stamp))
    return CohortList(cohorts=found, updated_at=raw.get("updated_at"))


def _stored(state: CohortList) -> dict[str, Any]:
    """What the file holds: the list without the download state, which is read from the machine each time."""
    return state.model_dump(mode="json", exclude={"cohorts": {"__all__": {"not_downloaded", "missing"}}})


def _read(user: str) -> CohortList:
    path = cohorts_path(user)
    if not path.is_file():
        return CohortList()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CohortFileBroken(f"{path.name} of {user} is not readable JSON ({exc}); restore or remove it") from exc
    if "cohorts" not in raw and ("current" in raw or "previous" in raw):
        converted = _from_current_and_previous(raw)
        write_json(path, _stored(converted))
        return converted
    return CohortList.model_validate(raw)


def read_cohorts(user: str) -> CohortState:
    """The user's cohorts; an empty list when the user has never saved any (reading writes nothing then)."""
    with _locked(user):
        return CohortState.model_validate(_read(user).model_dump())


def _change(user: str, edit: Callable[[list[Cohort]], list[Cohort]]) -> CohortState:
    """Read, apply *edit* to the list, write it stamped; all under the lock. *edit* may raise to write nothing."""
    with _locked(user):
        state = _read(user)
        stored = CohortList(cohorts=edit(list(state.cohorts)), updated_at=utc_now())
        write_json(cohorts_path(user), _stored(stored))
        return CohortState.model_validate(stored.model_dump())


def _replace(cohorts: list[Cohort], cohort_id: str, **changes: Any) -> tuple[list[Cohort], Cohort]:
    for index, cohort in enumerate(cohorts):
        if cohort.cohort_id == cohort_id:
            changed = cohort.model_copy(update={**changes, "updated_at": utc_now()})
            return [*cohorts[:index], changed, *cohorts[index + 1:]], changed
    raise CohortNotFound(cohort_id)


def get_cohort(user: str, cohort_id: str) -> Cohort:
    for cohort in read_cohorts(user).cohorts:
        if cohort.cohort_id == cohort_id:
            return cohort
    raise CohortNotFound(cohort_id)


def create_cohort(user: str, name: str, members: list[str], description: str = "") -> Cohort:
    """A new cohort, put first in the list."""
    cohort = _new_cohort(name, members, description)
    _change(user, lambda cohorts: [cohort, *cohorts])
    return cohort


def update_cohort(user: str, cohort_id: str, name: Optional[str] = None, members: Optional[list[str]] = None,
                  description: Optional[str] = None) -> Cohort:
    """Rename a cohort, set its description or members; what is None stays as it was, and so does its place."""
    changes = {key: value for key, value in (("name", name), ("members", members), ("description", description))
               if value is not None}
    found: list[Cohort] = []

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        updated, changed = _replace(cohorts, cohort_id, **changes)
        found.append(changed)
        return updated

    _change(user, edit)
    return found[0]


def delete_cohort(user: str, cohort_id: str) -> None:
    """Remove a cohort from the list; its comparisons stay in ``comparisons/``."""

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        kept = [c for c in cohorts if c.cohort_id != cohort_id]
        if len(kept) == len(cohorts):
            raise CohortNotFound(cohort_id)
        return kept

    _change(user, edit)


def set_current(user: str, members: list[str]) -> CohortState:
    """Set the first cohort's members, making one when there is none."""

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        if not cohorts:
            return [_new_cohort("", members)]
        return _replace(cohorts, cohorts[0].cohort_id, members=members)[0]

    return _change(user, edit)


def set_current_name(user: str, name: str) -> CohortState:
    """Name the first cohort (an empty name unnames it), making an empty one when there is none."""

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        if not cohorts:
            return [_new_cohort(name, [])]
        return _replace(cohorts, cohorts[0].cohort_id, name=name)[0]

    return _change(user, edit)


def start_new(user: str, members: list[str], name: str = "") -> CohortState:
    """Put a new cohort first; the one it replaces becomes ``previous``. An empty, unnamed first cohort is dropped
    rather than kept as a blank entry in the list."""

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        if cohorts and not cohorts[0].members and not cohorts[0].name and not cohorts[0].description:
            cohorts = cohorts[1:]
        return [_new_cohort(name, members), *cohorts]

    return _change(user, edit)


def restore_previous(user: str) -> CohortState:
    """Swap the first two cohorts, so a second restore undoes it; NoPreviousCohort with fewer than two."""

    def edit(cohorts: list[Cohort]) -> list[Cohort]:
        if len(cohorts) < 2:
            raise NoPreviousCohort(user)
        return [cohorts[1], cohorts[0], *cohorts[2:]]

    return _change(user, edit)
