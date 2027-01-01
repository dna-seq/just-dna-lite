"""Ancestry for a sample or a cohort: the models, what is stored, and a run as a job of kind ``ancestry`` (RM23).

The same functions serve the HTTP API's routes. Reading computes nothing (`ancestry.results`); a run is its
worker's (`lite_mcp.ancestry_worker`), never this process. A request that cannot be met raises `cohort_ops`'s
`Invalid`, `NotFound` or `NotForSpecies`.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from just_dna_pipelines.ancestry.artefacts import (
    can_run,
    is_downloadable,
    is_installed,
    not_installed_reason,
    with_required_models,
)
from just_dna_pipelines.ancestry.models import MODELS, AncestryModel, Artefact, Group, ModelDetails, ModelKind, Reference
from just_dna_pipelines.ancestry.results import SampleAncestry, sample_state
from just_dna_pipelines.annotation.ancestry_words import PLAIN, TESTED
from just_dna_pipelines.lite_mcp import catalog, cohort_prs, jobs, samples
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, NotForSpecies, _stored_cohort, listed_sample, plain_component
from just_dna_pipelines.lite_mcp.jobs import AncestryRequest, JobRecord
from just_dna_pipelines.species import capability_refusal


class AncestryTest(BaseModel):
    """One row of a model's test table, as the HTML report prints it."""

    tested: str
    people: str = Field(description="How many people it was tested on; empty where the test counts none")
    result: str


class AncestryModelView(BaseModel):
    """One ancestry model, and whether this machine can run it."""

    id: str
    title: str
    description: str
    kind: ModelKind
    version: int
    groups: list[Group]
    caveats: list[str]
    headline: str = Field(description="The one short sentence to keep visible when the model's text folds. A "
                                      "mixture's result carries a longer `reading` to show beside its shares.")
    plain: list[str] = Field(description="What the model does and how to read its answer, the HTML report's own "
                                         "sentences (`annotation.ancestry_words`)")
    tested: list[AncestryTest] = Field(description="How it did when tested, the HTML report's table")
    requires: list[str] = Field(description="Models a run computes first, because this one reads their answer")
    installed: bool = Field(description="Every file the model needs is on this machine")
    downloadable: bool = Field(description="Not installed, and every missing file is published: a run downloads them "
                                           "first, so a run can be offered")
    reference: Reference
    artefacts: list[Artefact] = Field(description="The files it needs under the cache's ancestry/<id>/ folder")
    details: ModelDetails = Field(description="For a fold: the method, what it was trained and validated on, the "
                                              "accuracy measured and where it fails, each in plain sentences")
    show_populations: bool = Field(description="A population model whose leading group may head a page; false for "
                                               "one whose list of populations belongs under a fold")
    default_for: str = Field(description="In a reader's words, the genomes this population model is the default "
                                         "for; empty for a model that is no default. Which one is the default for "
                                         "a given sample is that sample's `default_population_model`")


class AncestryStart(BaseModel):
    """The body of a run: which models, and whether a mixture gets bootstrap intervals."""

    models: list[str] = Field(default_factory=list, description="Model ids; empty runs every model installed on this "
                                                                "machine and every one whose files a run downloads")
    intervals: bool = Field(False, description="Bootstrap intervals for a mixture (8 to 17 minutes a genome)")


class MemberAncestry(SampleAncestry):
    """One cohort member's state, as the sample route gives it."""

    sample_id: str


class CohortAncestry(BaseModel):
    """Every member's state, in member order."""

    cohort_id: str
    members: list[MemberAncestry]


def _view(model: AncestryModel) -> AncestryModelView:
    return AncestryModelView(
        id=model.id, title=model.title, description=model.description, kind=model.kind, version=model.version,
        groups=list(model.groups), caveats=list(model.caveats), headline=model.headline,
        plain=list(PLAIN[model.id]), requires=list(model.requires),
        tested=[AncestryTest(tested=what, people=people, result=result) for what, people, result in TESTED[model.id]],
        installed=is_installed(model), downloadable=is_downloadable(model),
        reference=model.reference, artefacts=list(model.artefacts), details=model.details,
        show_populations=model.show_populations, default_for=model.default_for,
    )


def list_models() -> list[AncestryModelView]:
    """The ancestry models, with whether each one's files are on this machine."""
    return [_view(model) for model in MODELS.values()]


def sample_ancestry(user: str, sample: str) -> SampleAncestry:
    """What is stored for one listed sample. A sample of another species answers with the reason and every
    model ``not_assessed``."""
    found = listed_sample(user, sample)
    return sample_state(cohort_prs.sample_dir(found.sample_id), found.species)


def cohort_ancestry(user: str, cohort_id: str) -> CohortAncestry:
    """What is stored for each member, in member order. A member not on this machine yet has every model
    ``not_computed``, saying it is not prepared."""
    members = _stored_cohort(user, cohort_id).members
    species = samples.member_species(members)
    return CohortAncestry(cohort_id=cohort_id, members=[
        MemberAncestry(sample_id=m, **sample_state(cohort_prs.sample_dir(m), species[m]).model_dump())
        for m in members
    ])


def _model_ids(model_ids: list[str]) -> list[str]:
    """The ids a job runs: the named ones, each registered and either installed or downloaded by the run's
    worker (`artefacts.can_run`), in the registry's order; every such model when none is named."""
    unknown = [m for m in model_ids if m not in MODELS]
    if unknown:
        raise Invalid(f"Unknown ancestry model: {', '.join(unknown)}. Known: {', '.join(MODELS)}")
    missing = [m for m in model_ids if not can_run(MODELS[m])]
    if missing:
        raise Invalid(" ".join(not_installed_reason(MODELS[m]) for m in missing))
    chosen = [m for m in MODELS if m in model_ids] if model_ids else [m for m in MODELS if can_run(MODELS[m])]
    if not chosen:
        raise Invalid("No ancestry model is installed on this machine")
    # A model that reads another's answer has that one run first by the worker (`compute.with_required_models`);
    # the job names it, so its progress and its reason, if it gives none, are the job's.
    return [model.id for model in with_required_models([MODELS[m] for m in chosen], fetch_missing=True)]


def _start(user: str, members: list[str], body: AncestryStart, refused: dict[str, str]) -> JobRecord:
    """A job running the models for each member. A member in *refused* (its species) and one whose file is not on this
    machine keep their entries, `skipped` from the start with the reason; the rest each succeed or fail alone, a
    file nothing has read yet being read first."""
    model_ids = _model_ids(body.models)
    if not members:
        raise Invalid("The cohort has no members")
    skipped = dict(refused)
    skipped.update({m: reason for m in members
                    if m not in refused and (reason := cohort_prs.cannot_run_reason(m)) is not None})
    run = [m for m in members if m not in skipped]
    if not run:
        if all(m in refused for m in members):
            raise NotForSpecies("; ".join(f"{m}: {r}" for m, r in refused.items()))
        raise Invalid("; ".join(f"{m}: {r}" for m, r in skipped.items()))
    listed = {s.sample_id: s for s in catalog.list_samples().samples}
    return jobs.create_ancestry_job(members, AncestryRequest(
        user=user, model_ids=model_ids, intervals=body.intervals,
        sample_dirs=[str(cohort_prs.sample_dir(m)) for m in run],
        species=[listed[m].species if m in listed else None for m in run],
        declared_builds=[listed[m].declared_build if m in listed else None for m in run],
    ), skipped)


def start_sample_ancestry(user: str, sample: str, body: AncestryStart) -> JobRecord:
    """A job running the models for one genome. `NotForSpecies` for a sample of another species; `Invalid`
    for one whose file is gone, an unknown model or one that is not installed."""
    found = listed_sample(user, sample)
    refusal = capability_refusal(found.species, "ancestry")
    return _start(plain_component(user, "user"), [found.sample_id], body, {found.sample_id: refusal} if refusal else {})


def start_cohort_ancestry(user: str, cohort_id: str, body: AncestryStart) -> JobRecord:
    """One job over every member of the cohort; each member is an entry of its own, so one that cannot be
    run (another species, not on this machine) or fails says why and the others go on."""
    return start_member_ancestry(user, _stored_cohort(user, cohort_id).members, body)


def start_member_ancestry(user: str, members: list[str], body: AncestryStart) -> JobRecord:
    """`start_cohort_ancestry` for members named one by one (a run started again, whose cohort may have changed)."""
    species = samples.member_species(members)
    refused = {m: r for m in members if (r := capability_refusal(species[m], "ancestry"))}
    return _start(plain_component(user, "user"), members, body, refused)

