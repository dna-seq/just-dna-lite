"""Public genomes a user does not have yet, and the example cohorts made of them (Anton, 2026-12-21: "anton+livia
... as downloadable example cohort"; "samples on this machine and samples scheduled for download"; a cohort with a
sample not downloaded carries a warning).

A configured public genome (``immutable_mode.default_samples``) that is not in a user's input folder still has the
sample id it will get there, ``<user>/<file stem>``: placing it (``resources.resolve_default_sample``) copies the VCF
under its own file name. So a cohort may name it before it is downloaded, and every cohort read says which of its
members are such genomes (``Cohort.not_downloaded``). Example cohorts (``modules.yaml`` ``example_cohorts``) list
public genomes by alias; added for a user, each member becomes a sample of that user's, or of another user's when
only another one has it (the public demo's first), else the id it will get.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, Field

from just_dna_pipelines.lite_mcp.cohorts import CohortState
from just_dna_pipelines.annotation.annotation_runner import sample_name_from_vcf
from just_dna_pipelines.annotation.resources import default_sample_aliases, list_default_sample_alias_map
from just_dna_pipelines.lite_mcp.catalog import SampleInfo, SampleRef
from just_dna_pipelines.module_config import MODULES_CONFIG, DefaultSample, ExampleCohort, get_immutable_config


PUBLIC_USER = "public"


class ExampleMember(BaseModel):
    """One public genome of an example cohort, as it stands for one user."""

    label: str
    license: str = ""
    sample_id: str = Field(description="The id the cohort names it by: a sample of this machine, or the one it will get")
    on_this_machine: bool


class ExampleCohortView(BaseModel):
    """An example cohort, as it stands for one user."""

    example_id: str
    name: str
    description: str
    members: list[ExampleMember]
    all_on_this_machine: bool


class UnknownExample(KeyError):
    """No example cohort of that id."""


def future_sample_id(user: str, default: DefaultSample) -> str:
    """The id a public genome gets once placed in *user*'s input folder."""
    return f"{user}/{sample_name_from_vcf_name(default.filename)}"


def sample_name_from_vcf_name(filename: str) -> str:
    return sample_name_from_vcf(Path(filename))


def alias_of(default: DefaultSample) -> str:
    """The shortest alias that resolves to *default* and to no other genome (what ``resolve_default_sample`` takes)."""
    resolving = list_default_sample_alias_map()
    return sorted((a for a in default_sample_aliases(default) if resolving.get(a) == default),
                  key=lambda a: (len(a), a))[0]


def pending_public_samples(user: str, listed: Sequence[SampleRef | SampleInfo]) -> dict[str, DefaultSample]:
    """Future ids of the public genomes *user* does not have yet, each mapped to its configuration."""
    listed_ids = {s.sample_id for s in listed}
    pending: dict[str, DefaultSample] = {}
    for default in get_immutable_config().default_samples:
        if not default.filename:
            continue
        future = future_sample_id(user, default)
        if future not in listed_ids:
            pending[future] = default
    return pending


def with_download_state(state: CohortState, pending: dict[str, DefaultSample], listed_ids: set[str]) -> CohortState:
    """The state with each cohort's members that are public genomes not downloaded yet, and those that are neither
    that nor a sample of this machine (a deleted sample)."""
    return state.model_copy(update={"cohorts": [
        c.model_copy(update={
            "not_downloaded": [m for m in c.members if m in pending],
            "missing": [m for m in c.members if m not in pending and m not in listed_ids],
        })
        for c in state.cohorts
    ]})


def _member_for(user: str, default: DefaultSample, listed: Sequence[SampleRef | SampleInfo]) -> ExampleMember:
    stem = sample_name_from_vcf_name(default.filename)
    holders = [s for s in listed if s.sample == stem]
    # The user's own copy, else the public demo's, else any other folder's (review folders hold copies too).
    found = min(holders, key=lambda s: (s.user != user, s.user != PUBLIC_USER, s.user), default=None)
    return ExampleMember(
        label=default.label,
        license=default.license,
        sample_id=found.sample_id if found else future_sample_id(user, default),
        on_this_machine=found is not None,
    )


def example_cohorts(user: str, listed: Sequence[SampleRef | SampleInfo]) -> list[ExampleCohortView]:
    """Every configured example cohort, as it stands for *user*."""
    aliases = list_default_sample_alias_map()
    views: list[ExampleCohortView] = []
    for example in MODULES_CONFIG.example_cohorts:
        members = [_member_for(user, aliases[a.strip().lower()], listed) for a in example.members
                   if a.strip().lower() in aliases]
        views.append(ExampleCohortView(example_id=example.example_id, name=example.name,
                                       description=example.description, members=members,
                                       all_on_this_machine=all(m.on_this_machine for m in members)))
    return views


def find_example(example_id: str) -> ExampleCohort:
    for example in MODULES_CONFIG.example_cohorts:
        if example.example_id == example_id:
            return example
    raise UnknownExample(example_id)
