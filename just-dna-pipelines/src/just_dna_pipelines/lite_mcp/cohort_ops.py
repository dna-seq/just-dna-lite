"""What one can do with a user's cohorts and samples, the same functions behind the HTTP API's routes and the MCP
server's tools (Anton, 2026-12-22: "having same functions reused both by steamed http version of mcp and restapi makes
sense"; "I also hope that you extendwd mcp to cohort level").

Each function checks its input, does the work and returns plain models; it never speaks HTTP or MCP. A request that
cannot be met raises `Invalid` (the caller's input: the HTTP API answers 400, the MCP a tool error) or `NotFound` (no
such cohort or sample: 404). Long work never runs here: scoring, comparing and downloading each start a job, whose
worker owns ``job.json`` (`jobs`), and the caller returns the job at once.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from eliot import log_message
from filelock import Timeout
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.annotation_runner import sample_run_lock
from just_dna_pipelines.annotation.compare_update import has_results
from just_dna_pipelines.annotation.resources import get_user_output_dir, zenodo_record_url
from just_dna_pipelines.family import FamilyLabels, link_problem
from just_dna_pipelines.lite_mcp import catalog, cohort_prs, cohorts, examples, jobs, sample_qc, samples
from just_dna_pipelines.lite_mcp.catalog import SampleInfo
from just_dna_pipelines.lite_mcp.cohorts import COHORT_ID_PATTERN, Cohort, CohortNotFound, CohortState, NoPreviousCohort
from just_dna_pipelines.lite_mcp.examples import UnknownExample
from just_dna_pipelines.lite_mcp.jobs import ComparisonRequest, DownloadRequest, JobRecord, PrsRequest
from just_dna_pipelines.prs_files import DEFAULT_BASIS, ScoreBasis, check_pgs_id_count, normalize_pgs_ids
from just_dna_pipelines.species import Capability, capability_refusal, comparison_refusal

COHORT_NAME_MAX = 80
COHORT_DESCRIPTION_MAX = 4000
#: A chart's ids: one trait's scores, however many the cohort has scored over time (height had 279 in the catalog).
CHART_MAX_PGS_IDS = 300


class Invalid(ValueError):
    """The request cannot be met as asked; the message says why."""


class Unprocessable(Invalid):
    """The request is well formed and names what cannot be (a sample linked as its own ancestor); HTTP 422."""


class NotFound(LookupError):
    """No such cohort, sample, example or comparison."""


class Failed(RuntimeError):
    """The request was right and the work behind it failed; the message says why (the HTTP API answers 500)."""


class NotForSpecies(Exception):
    """What was asked for does not exist for the sample's species (the HTTP API answers 409)."""


def capability_refusals(members: list[str], capability: Capability) -> dict[str, str]:
    """Each member whose species lacks *capability*, with why (RM22). One Dagster read, of these members only. A
    member with no species saved is read as human, as everywhere; one not on this machine has none saved."""
    species = samples.member_species(members)
    return {m: r for m in members if (r := capability_refusal(species[m], capability))}


def _not_for_species(refused: dict[str, str]) -> NotForSpecies:
    return NotForSpecies("; ".join(f"{m}: {r}" for m, r in refused.items()))


def _scoreable(members: list[str], names: Optional[list[str]] = None
               ) -> tuple[list[str], Optional[list[str]], dict[str, str]]:
    """The members polygenic scores exist for, their names (when given, kept in step), and the others with why.
    One member of another species no longer refuses the whole cohort: the rest are shown and scored, and that
    member is named with its reason. `NotForSpecies` only when no member is left."""
    refused = capability_refusals(members, "prs")
    kept = [m for m in members if m not in refused]
    if members and not kept:
        raise _not_for_species(refused)
    kept_names = None if names is None else [n for m, n in zip(members, names) if m not in refused]
    return kept, kept_names, refused


class ComparisonFile(BaseModel):
    """One written comparison, with what its manifest says was compared."""

    name: str
    size_bytes: int
    modified_at: str = Field(description="ISO-8601, UTC")
    url: str = Field(description="Path of the HTTP route that serves the file")
    labels: list[str] = Field(default_factory=list)
    samples: list[str] = Field(default_factory=list, description="Sample ids (user/sample) where the folder is a user's sample")
    modules: list[str] = Field(default_factory=list, description="Modules compared")
    not_compared: list[str] = Field(default_factory=list, description="Modules only some samples ran")
    per_person: Optional[list[str]] = Field(
        default=None,
        description="Sections the page shows separately for each person; None for a comparison written before "
                    "its manifest recorded them",
    )
    versions_differ: dict[str, dict[str, list[Optional[str]]]] = Field(
        default_factory=dict, description="Per module whose version differed (allowed): label to [version, digest]"
    )


def plain_component(value: str, what: str) -> str:
    """A single path component: no separators, no parent or hidden names, nothing empty; else Invalid."""
    if not value or value.startswith(".") or ".." in value or "/" in value or "\\" in value or "\x00" in value:
        raise Invalid(f"{value!r} is not a valid {what}")
    return value


def parse_sample_id(value: str) -> tuple[str, str]:
    """``(user, sample)`` of a ``user/sample`` id, each part a plain path component."""
    parts = value.split("/")
    if len(parts) != 2:
        raise Invalid(f"{value!r} is not a sample id (user/sample)")
    return plain_component(parts[0], "user"), plain_component(parts[1], "sample")


def check_members(members: list[str], user: str) -> list[str]:
    """The members, if each is a listed sample, or a public genome *user* has not downloaded yet named by the id it
    will get, and none repeats."""
    for member in members:
        parse_sample_id(member)
    repeated = sorted({m for m in members if members.count(m) > 1})
    if repeated:
        raise Invalid(f"Listed more than once: {', '.join(repeated)}")
    listed = catalog.sample_refs()
    known = {s.sample_id for s in listed} | set(examples.pending_public_samples(user, listed))
    unknown = [m for m in members if m not in known]
    if unknown:
        raise Invalid(f"Not a sample of this installation: {', '.join(unknown)}. See the sample listing.")
    return members


def _text(value: Optional[str], limit: int, what: str) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if len(value) > limit:
        raise Invalid(f"The {what} is longer than {limit} characters")
    return value


def with_downloads(user: str, state: CohortState) -> CohortState:
    """The state with each cohort's members that are public genomes not on this machine yet, and those gone."""
    listed = catalog.sample_refs()
    return examples.with_download_state(state, examples.pending_public_samples(user, listed),
                                        {s.sample_id for s in listed})


def _served(user: str, cohort: Cohort) -> Cohort:
    return with_downloads(user, CohortState(cohorts=[cohort])).cohorts[0]


def listed_sample(user: str, sample: str) -> SampleInfo:
    """The listed sample ``user/sample``; NotFound when the installation has no such VCF."""
    sample_id = f"{plain_component(user, 'user')}/{plain_component(sample, 'sample')}"
    found = catalog.get_sample(user, sample)   # this sample's details only: one Dagster read of one sample
    if found is None:
        raise NotFound(f"No sample {sample_id!r}")
    return found


def list_cohorts(user: str) -> CohortState:
    """The user's cohorts, newest first, with the first two as ``current`` and ``previous``."""
    return with_downloads(user, cohorts.read_cohorts(plain_component(user, "user")))


def _stored_cohort(user: str, cohort_id: str) -> Cohort:
    if not COHORT_ID_PATTERN.fullmatch(cohort_id):
        raise NotFound(f"No cohort {cohort_id!r}")
    try:
        return cohorts.get_cohort(plain_component(user, "user"), cohort_id)
    except CohortNotFound as exc:
        raise NotFound(f"No cohort {cohort_id!r}") from exc


def get_cohort(user: str, cohort_id: str) -> Cohort:
    return _served(user, _stored_cohort(user, cohort_id))


def create_cohort(user: str, name: str = "", members: Optional[list[str]] = None, description: str = "") -> Cohort:
    """A new cohort, first in the list."""
    plain_component(user, "user")
    cohort = cohorts.create_cohort(user, _text(name, COHORT_NAME_MAX, "name") or "",
                                   check_members(members or [], user),
                                   _text(description, COHORT_DESCRIPTION_MAX, "description") or "")
    return _served(user, cohort)


def change_cohort(user: str, cohort_id: str, name: Optional[str] = None, description: Optional[str] = None,
                  members: Optional[list[str]] = None) -> Cohort:
    """Rename a cohort, set its description or its members; what is left out (None) stays."""
    _stored_cohort(user, cohort_id)
    try:
        changed = cohorts.update_cohort(
            user, cohort_id, name=_text(name, COHORT_NAME_MAX, "name"),
            members=None if members is None else check_members(members, user),
            description=_text(description, COHORT_DESCRIPTION_MAX, "description"),
        )
    except CohortNotFound as exc:
        raise NotFound(f"No cohort {cohort_id!r}") from exc
    return _served(user, changed)


def delete_cohort(user: str, cohort_id: str) -> None:
    """Remove a cohort from the list; the comparisons written for it stay."""
    _stored_cohort(user, cohort_id)
    try:
        cohorts.delete_cohort(user, cohort_id)
    except CohortNotFound as exc:
        raise NotFound(f"No cohort {cohort_id!r}") from exc


def set_current(user: str, members: list[str]) -> CohortState:
    return with_downloads(user, cohorts.set_current(plain_component(user, "user"), check_members(members, user)))


def start_new(user: str, members: list[str], name: str = "") -> CohortState:
    plain_component(user, "user")
    return with_downloads(user, cohorts.start_new(user, check_members(members, user),
                                                  _text(name, COHORT_NAME_MAX, "name") or ""))


def name_current(user: str, name: str) -> CohortState:
    plain_component(user, "user")
    return with_downloads(user, cohorts.set_current_name(user, _text(name, COHORT_NAME_MAX, "name") or ""))


def restore_previous(user: str) -> CohortState:
    plain_component(user, "user")
    try:
        return with_downloads(user, cohorts.restore_previous(user))
    except NoPreviousCohort as exc:
        raise Invalid(f"{user} has no previous cohort") from exc


def list_example_cohorts(user: str) -> list[examples.ExampleCohortView]:
    """The configured example cohorts, each member on this machine (its sample id) or not downloaded yet."""
    return examples.example_cohorts(plain_component(user, "user"), catalog.sample_refs())


def add_example_cohort(user: str, example_id: str) -> Cohort:
    """A new cohort, first in the list, made from an example."""
    plain_component(user, "user")
    try:
        examples.find_example(example_id)
    except UnknownExample as exc:
        raise NotFound(f"No example cohort {example_id!r}") from exc
    view = next(v for v in examples.example_cohorts(user, catalog.sample_refs()) if v.example_id == example_id)
    return _served(user, cohorts.create_cohort(user, view.name, [m.sample_id for m in view.members], view.description))


def start_download(user: str, sample_ids: list[str]) -> JobRecord:
    """A job fetching public genomes *user* lacks, each named by the id a cohort lists as not downloaded."""
    plain_component(user, "user")
    if not sample_ids:
        raise Invalid("Name at least one sample to download")
    if len(set(sample_ids)) != len(sample_ids):
        raise Invalid("A sample is listed more than once")
    pending = examples.pending_public_samples(user, catalog.sample_refs())
    unknown = [s for s in sample_ids if s not in pending]
    if unknown:
        raise Invalid(f"Not a public genome {user} lacks: {', '.join(unknown)}. See a cohort's not_downloaded.")
    aliases = [examples.alias_of(pending[s]) for s in sample_ids]
    return jobs.create_download_job(sample_ids, DownloadRequest(user=user, aliases=aliases))


def start_zenodo_import(user: str, record: str, species: str = "") -> JobRecord:
    """A job importing the VCF of one Zenodo record into *user*'s folder (the Reflex UI's *Import from Zenodo*).
    *record* is the record's address, its DOI or its number; anything else is `Invalid` before a job exists. Whether
    the record is open, permissively licensed and holds a VCF is read by the worker, since that asks Zenodo."""
    plain_component(user, "user")
    try:
        record_url = zenodo_record_url(record)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    return jobs.create_zenodo_import_job(user, record_url, species)


def cohort_scores(user: str, cohort_id: str,
                  basis: ScoreBasis = DEFAULT_BASIS) -> cohort_prs.CohortPrs:
    """Every polygenic score any member has, side by side, grouped by trait. Reading scores nothing. A member of
    a species without polygenic scores has a cell saying so in every row (and is listed in `not_for_species`);
    the other members are shown as ever. A cohort with no member left answers `NotForSpecies`."""
    members = _stored_cohort(user, cohort_id).members
    _, _, refused = _scoreable(members)
    return cohort_prs.cohort_prs(members, refused, basis)


def _listed_for_scores(user: str, sample: str) -> str:
    """The listed sample's id, or `NotForSpecies` when polygenic scores do not exist for its species: read from
    the listing's own record of the sample, so one sample's route reads Dagster once."""
    found = listed_sample(user, sample)
    refused = capability_refusal(found.species, "prs")
    if refused:
        raise _not_for_species({found.sample_id: refused})
    return found.sample_id


def sample_scores(user: str, sample: str,
                  basis: ScoreBasis = DEFAULT_BASIS) -> cohort_prs.CohortPrs:
    """One sample's polygenic scores, as a cohort of one."""
    return cohort_prs.cohort_prs([_listed_for_scores(user, sample)], basis=basis)


def _pgs_ids(pgs_ids: list[str], limit: int) -> list[str]:
    try:
        ids = normalize_pgs_ids([i for i in pgs_ids if i.strip()])
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    if not ids or len(ids) > limit:
        raise Invalid(f"name 1 to {limit} PGS ids")
    return ids


def _job_pgs_ids(pgs_ids: list[str]) -> list[str]:
    """The ids a PRS job scores: at least one, and no more than one request may name (`prs_files.max_pgs_ids`)."""
    try:
        ids = normalize_pgs_ids([i for i in pgs_ids if i.strip()])
        check_pgs_id_count(ids)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    if not ids:
        raise Invalid("name at least one PGS id")
    return ids


def _series_names(members: list[str], names: Optional[list[str]]) -> Optional[list[str]]:
    if names is None:
        return None
    names = [n.strip() for n in names]
    if len(names) != len(members):
        raise Invalid(f"Give one name per member, in order: {len(members)} members, {len(names)} names")
    if any(not n or len(n) > COHORT_NAME_MAX for n in names):
        raise Invalid(f"Each name needs 1 to {COHORT_NAME_MAX} characters")
    if len(set(names)) != len(names):
        raise Invalid("Each member needs a name of its own")
    return names


def _chart(members: list[str], pgs_ids: list[str], names: Optional[list[str]], refused: dict[str, str],
           basis: ScoreBasis = DEFAULT_BASIS
           ) -> dict[str, Any]:
    try:
        spec = cohort_prs.prs_chart(members, _pgs_ids(pgs_ids, CHART_MAX_PGS_IDS), names, basis)
    except cohort_prs.NothingToChart as exc:
        raise Invalid(str(exc)) from exc
    if refused:
        # Vega-Lite's own place for what a chart's maker wants to say beside it: who is not drawn, and why.
        spec["usermeta"] = {**spec.get("usermeta", {}), "not_for_species": refused}
    return spec


def score_chart(members: list[str], pgs_ids: list[str], names: Optional[list[str]] = None,
                basis: ScoreBasis = DEFAULT_BASIS) -> dict[str, Any]:
    """just-prs's distribution chart (Vega-Lite) of these scores, one series per member, named by *names* (one per
    member, in order) or else by each sample's name. A member of a species without polygenic scores is not drawn
    and is named with the reason under the spec's ``usermeta.not_for_species``."""
    kept, kept_names, refused = _scoreable(members, _series_names(members, names))
    return _chart(kept, pgs_ids, kept_names, refused, basis)


def cohort_chart(user: str, cohort_id: str, pgs_ids: list[str], names: Optional[list[str]] = None,
                 basis: ScoreBasis = DEFAULT_BASIS) -> dict[str, Any]:
    return score_chart(_stored_cohort(user, cohort_id).members, pgs_ids, names, basis)


def sample_chart(user: str, sample: str, pgs_ids: list[str], names: Optional[list[str]] = None,
                 basis: ScoreBasis = DEFAULT_BASIS) -> dict[str, Any]:
    members = [_listed_for_scores(user, sample)]
    return _chart(members, pgs_ids, _series_names(members, names), {}, basis)


def sample_question(user: str, sample: str, pgs_id: str,
                    basis: ScoreBasis = DEFAULT_BASIS) -> str:
    """The question a local model is asked about this sample's result for one score (`cohort_prs.score_question`)."""
    member = _listed_for_scores(user, sample)
    [wanted] = _pgs_ids([pgs_id], 1)
    try:
        return cohort_prs.score_question(member, wanted, basis)
    except cohort_prs.NotScored as exc:
        raise NotFound(str(exc)) from exc


#: One extract at a time: each reads a whole genome into its process's memory.
_EXTRACTING = threading.Lock()


def score_variants(user: str, sample: str, pgs_id: str, top: Optional[int], suffix: Literal[".csv", ".parquet"],
                   basis: ScoreBasis = DEFAULT_BASIS) -> Path:
    """A file in a new temporary folder (the caller removes it) with the *top* variants that move this sample's score
    most, or all of them (`annotation.score_variants`, in a process of its own). `NotFound` when the score has no
    saved result in this reading: the table explains a result that is there."""
    member = _listed_for_scores(user, sample)
    [wanted] = _pgs_ids([pgs_id], 1)
    if not cohort_prs.has_result(member, wanted, basis):
        raise NotFound(f"{member} has no result for {wanted}: score it first")
    normalized = cohort_prs.sample_dir(member) / cohort_prs.NORMALIZED_PARQUET_NAME
    if not normalized.is_file():
        raise NotFound(f"{member} has no prepared genome on this machine")
    folder = Path(tempfile.mkdtemp(prefix="just-dna-score-variants-"))
    output = folder / f"{sample}_{wanted}_{f'top{top}' if top else 'all'}_variants{suffix}"
    request = {"normalized": str(normalized), "pgs_id": wanted, "top": top, "restore": not basis.as_read, "output": str(output)}
    with _EXTRACTING:
        ran = subprocess.run([sys.executable, "-m", "just_dna_pipelines.annotation.score_variants", json.dumps(request)],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ran.returncode != 0 or not output.is_file():
        shutil.rmtree(folder, ignore_errors=True)
        log_message(message_type="api:score_variants_failed", pgs_id=wanted, stderr=ran.stderr[-4000:])
        raise Failed(f"The variants of {wanted} could not be listed: {(ran.stderr.strip().splitlines() or ['no reason given'])[-1]}")
    return output


def _summary(members: list[str], pgs_ids: list[str], names: Optional[list[str]], refused: dict[str, str],
             basis: ScoreBasis = DEFAULT_BASIS, models: cohort_prs.ModelScope = "high_moderate"
             ) -> cohort_prs.TraitSummary:
    found = cohort_prs.trait_summary(members, _pgs_ids(pgs_ids, CHART_MAX_PGS_IDS), names, basis, models)
    return found.model_copy(update={"not_for_species": refused})


def score_summary(members: list[str], pgs_ids: list[str], names: Optional[list[str]] = None,
                  basis: ScoreBasis = DEFAULT_BASIS, models: cohort_prs.ModelScope = "high_moderate") -> cohort_prs.TraitSummary:
    """Each member's summary of these scores; a member of a species without polygenic scores has none and is
    named with the reason in ``not_for_species``."""
    kept, kept_names, refused = _scoreable(members, _series_names(members, names))
    return _summary(kept, pgs_ids, kept_names, refused, basis, models)


def cohort_summary(user: str, cohort_id: str, pgs_ids: list[str], names: Optional[list[str]] = None,
                   basis: ScoreBasis = DEFAULT_BASIS, models: cohort_prs.ModelScope = "high_moderate"
                   ) -> cohort_prs.TraitSummary:
    return score_summary(_stored_cohort(user, cohort_id).members, pgs_ids, names, basis, models)


def sample_summary(user: str, sample: str, pgs_ids: list[str], names: Optional[list[str]] = None,
                   basis: ScoreBasis = DEFAULT_BASIS, models: cohort_prs.ModelScope = "high_moderate"
                   ) -> cohort_prs.TraitSummary:
    members = [_listed_for_scores(user, sample)]
    return _summary(members, pgs_ids, _series_names(members, names), {}, basis, models)


def _start_scoring(user: str, members: list[str], pgs_ids: list[str], refused: dict[str, str],
                   basis: ScoreBasis = DEFAULT_BASIS) -> JobRecord:
    """A job scoring the ids for each member (each against their own inferred ancestry), a file nothing has read yet
    being read first; a member whose file is not on this machine is refused, naming it. A member in *refused* (its species has no
    polygenic scores) is not scored: its entry in the job is `skipped` from the start, with the reason."""
    ids = _job_pgs_ids(pgs_ids)
    if not members:
        raise Invalid("The cohort has no members")
    scored = [m for m in members if m not in refused]
    unready = {m: r for m in scored if (r := cohort_prs.cannot_run_reason(m)) is not None}
    if unready:
        raise Invalid("; ".join(f"{m}: {r}" for m, r in unready.items()))
    return jobs.create_prs_job(members, PrsRequest(
        user=user, pgs_ids=ids, sample_dirs=[str(cohort_prs.sample_dir(m)) for m in scored],
        basis=basis), refused)


def start_cohort_scoring(user: str, cohort_id: str, pgs_ids: list[str],
                         basis: ScoreBasis = DEFAULT_BASIS) -> JobRecord:
    """A job scoring the ids for every member of the cohort polygenic scores exist for; the others are in the
    job as skipped, each with its reason. `NotForSpecies` when no member is left."""
    return start_member_scoring(user, _stored_cohort(user, cohort_id).members, pgs_ids, basis)


def start_member_scoring(user: str, members: list[str], pgs_ids: list[str],
                         basis: ScoreBasis = DEFAULT_BASIS) -> JobRecord:
    """`start_cohort_scoring` for members named one by one (a run started again, whose cohort may have changed)."""
    _, _, refused = _scoreable(members)
    return _start_scoring(user, members, pgs_ids, refused, basis)


def start_sample_scoring(user: str, sample: str, pgs_ids: list[str],
                         basis: ScoreBasis = DEFAULT_BASIS) -> JobRecord:
    """A job scoring the ids for one genome, as a cohort of one (report-ui-builder, 2026-12-22: the sample tab
    could read scores but not compute them)."""
    return _start_scoring(user, [_listed_for_scores(user, sample)], pgs_ids, {}, basis)


def _remove_scores(members: list[str], pgs_ids: list[str]) -> list[str]:
    ids = _job_pgs_ids(pgs_ids)
    removed: set[str] = set()
    folders = {m: f for m in members if (f := cohort_prs.sample_dir(m)).is_dir()}
    with ExitStack() as held:                      # everyone's lock before anything goes, so it is all or nothing
        for member, folder in folders.items():
            try:
                held.enter_context(sample_run_lock(folder).acquire(timeout=0))
            except Timeout as exc:
                raise Invalid(f"An analysis of {member} is running: remove the scores once it has ended") from exc
        for folder in folders.values():
            removed |= cohort_prs.remove_scores(folder, ids)
    if not removed:
        raise NotFound(f"No saved result for {', '.join(ids)}")
    return sorted(removed)


def remove_cohort_scores(user: str, cohort_id: str, pgs_ids: list[str]) -> list[str]:
    """Remove these scores' saved results of every member; the ids that had one. `NotFound` when none had."""
    return _remove_scores(_stored_cohort(user, cohort_id).members, pgs_ids)


def remove_sample_scores(user: str, sample: str, pgs_ids: list[str]) -> list[str]:
    """Remove these scores' saved results of one sample, as `remove_cohort_scores`."""
    return _remove_scores([_listed_for_scores(user, sample)], pgs_ids)


def comparable_sample_dir(sample_id: str, annotate: bool) -> Path:
    """The output folder of a sample that can be compared: one holding an annotation run's results or, with
    *annotate*, one whose file is on this machine, which the job annotates first."""
    user, sample = parse_sample_id(sample_id)
    directory = get_user_output_dir() / user / sample
    if not has_results(directory) and not (annotate and cohort_prs.cannot_run_reason(sample_id) is None):
        raise Invalid(f"{sample_id} has no annotations to compare" + (
            ", and its file is not on this machine: download it first" if annotate
            else ": leave allow_mismatch out and it is annotated first"))
    return directory


def comparison_labels(sample_ids: list[str], labels: Optional[list[str]]) -> list[str]:
    """The labels a comparison shows and names its file with: the given ones, checked, else each sample's name
    (``user-sample`` where two users have a sample of one name)."""
    if labels is None:
        names = [parse_sample_id(s)[1] for s in sample_ids]
        labels = [n if names.count(n) == 1 else s.replace("/", "-") for n, s in zip(names, sample_ids)]
    if len(labels) != len(sample_ids):
        raise Invalid("Give one label per sample, in order")
    for label in labels:
        plain_component(label, "label")
    if len(set(labels)) != len(labels):
        raise Invalid("Each sample needs a label of its own")
    return labels


def start_comparison(user: str, sample_ids: list[str], labels: Optional[list[str]] = None,
                     allow_mismatch: bool = False) -> JobRecord:
    """A job comparing the samples in one report (RM20). A sample nothing was run on yet is annotated first, and where a
    module's version differs between them the outdated ones again (`compare_update`), unless *allow_mismatch*."""
    plain_component(user, "user")
    if len(sample_ids) < 2:
        raise Invalid("Compare two or more samples")
    if len(set(sample_ids)) != len(sample_ids):
        raise Invalid("A sample is listed more than once")
    for sample_id in sample_ids:
        parse_sample_id(sample_id)
    # One species, and one that has modules (RM22): refused here, before any job, naming each sample.
    refused = comparison_refusal(samples.member_species(sample_ids))
    if refused:
        raise NotForSpecies(refused)
    sample_dirs = [comparable_sample_dir(s, annotate=not allow_mismatch) for s in sample_ids]
    return jobs.create_comparison_job(sample_ids, ComparisonRequest(
        sample_dirs=[str(d) for d in sample_dirs], labels=comparison_labels(sample_ids, labels),
        out_dir=str(cohorts.comparisons_dir(user)), user=user, allow_mismatch=allow_mismatch,
    ))


def _sample_id_of(folder: str) -> str:
    """``user/sample`` for a sample folder under the user output directory, else the folder as written."""
    path = Path(folder)
    root = get_user_output_dir()
    if path.is_relative_to(root):
        return "/".join(path.relative_to(root).parts)
    # Written under another output directory (the data moved: a new JUST_DNA_PIPELINES_OUTPUT_DIR, a container
    # mount, a reclone): a sample folder is always <output>/<user>/<sample>, so its last two parts name it.
    return "/".join(path.parts[-2:]) if len(path.parts) >= 2 else folder


def _read_manifest(path: Path) -> dict[str, Any]:
    """A comparison's manifest, or {} when it is missing or unreadable: one broken file must not hide the list."""
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        log_message(message_type="comparison_manifest_unreadable", path=str(path), error=str(exc))
        return {}


def list_comparisons(user: str) -> list[ComparisonFile]:
    """A user's written comparisons, newest first, each with its manifest's labels, samples and modules."""
    directory = cohorts.comparisons_dir(plain_component(user, "user"))
    if not directory.is_dir():
        return []
    stats = [(path, path.stat()) for path in directory.glob("*.html") if path.is_file()]
    stats.sort(key=lambda item: (-item[1].st_mtime, item[0].name))
    files: list[ComparisonFile] = []
    for path, stat in stats:
        manifest_path = path.with_suffix(".manifest.json")
        manifest = _read_manifest(manifest_path)
        files.append(ComparisonFile(
            name=path.name,
            size_bytes=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            url=f"/api/users/{user}/comparisons/{path.name}",
            labels=manifest.get("labels", []),
            samples=[_sample_id_of(d) for d in manifest.get("samples", [])],
            modules=manifest.get("modules", []),
            not_compared=manifest.get("not_compared", []),
            per_person=manifest.get("per_person"),
            versions_differ=manifest.get("versions_differ", {}),
        ))
    return files


def sample_quality(user: str, sample: str) -> sample_qc.SampleQc:
    """The sample's sequencing quality, read once from its normalized file and cached beside it."""
    found = listed_sample(user, sample)
    qc = sample_qc.sample_qc(found.sample_id, cohort_prs.sample_dir(found.sample_id))
    if not found.capabilities.ancestry:
        # The panels are human: an ancestry cached for another species' file is not shown (RM22).
        return qc.model_copy(update={"ancestry": None, "ancestry_confidence": None})
    return qc


def sample_details(user: str, sample: str) -> samples.SampleDetails:
    return samples.read_details(listed_sample(user, sample).sample_id)


def change_sample_details(user: str, sample: str, change: samples.SampleDetailsChange) -> samples.SampleDetails:
    """Save the change. A parent link is checked first (`family.link_problem`): `Unprocessable` for a sample
    linked as its own parent or ancestor, one sample as both parents, or a parent that is no sample here."""
    sample_id = listed_sample(user, sample).sample_id
    if change.father is not None or change.mother is not None:
        saved = samples.read_details(sample_id).family()
        wanted = saved.model_copy(update={k: v.strip() for k in ("father", "mother")
                                          if (v := getattr(change, k)) is not None})
        problem = link_problem(sample_id, wanted, *_ancestors(wanted))
        if problem:
            raise Unprocessable(problem)
    return samples.write_details(sample_id, change)


def _ancestors(labels: FamilyLabels) -> tuple[dict[str, FamilyLabels], set[str]]:
    """The saved labels of every sample the parent links reach, and which of the linked samples exist."""
    everyone: dict[str, FamilyLabels] = {}
    known: set[str] = set()
    frontier = [p for p in (labels.father, labels.mother) if p]
    while frontier:
        parent = frontier.pop()
        if parent in everyone:
            continue
        user, _, name = parent.partition("/")
        exists = bool(user and name and "/" not in name and catalog.get_sample(user, name) is not None)
        everyone[parent] = samples.read_details(parent).family() if exists else FamilyLabels()
        if exists:
            known.add(parent)
            frontier.extend(p for p in (everyone[parent].father, everyone[parent].mother) if p)
    return everyone, known
