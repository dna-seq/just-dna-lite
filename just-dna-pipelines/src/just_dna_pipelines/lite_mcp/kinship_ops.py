"""Relatedness for a cohort: the stored pairs beside the family labels, and a run as a job of kind ``kinship``.

The same functions serve the HTTP API's routes. Reading computes nothing (`kinship.stored_pair`); a run is its
worker's (`lite_mcp.kinship_worker`), never this process. A request that cannot be met raises `cohort_ops`'s
`Invalid` or `NotFound`.
"""

from __future__ import annotations

from itertools import combinations

from pydantic import BaseModel, Field

from just_dna_pipelines.family import (
    AGREEMENT_LABELS,
    FAMILY_ROLE_LABELS,
    RELATION_WORDS,
    FamilyLabels,
    PedigreeRow,
    link_problem,
    pedigree_labels,
)
from just_dna_pipelines.kinship import LabelledPair, stored_pair, with_labels
from just_dna_pipelines.lite_mcp import catalog, cohort_prs, jobs, samples
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, _stored_cohort, plain_component
from just_dna_pipelines.lite_mcp.jobs import JobRecord, KinshipRequest


class Choice(BaseModel):
    id: str
    label: str


class KinshipVocabulary(BaseModel):
    """The words the labels and the answers use, so a UI lists them without a copy of its own."""

    family_roles: list[Choice]
    relations: list[Choice]
    agreements: list[Choice]


class CohortKinship(BaseModel):
    """Every pair of a cohort's members, in member order."""

    cohort_id: str
    members: list[str]
    disagreements: int = Field(description="Pairs whose labels and DNA estimate disagree")
    pairs: list[LabelledPair]


class KinshipStart(BaseModel):
    """The body of a run."""

    force: bool = Field(False, description="Estimate again the pairs already stored for these files")


def vocabulary() -> KinshipVocabulary:
    return KinshipVocabulary(
        family_roles=[Choice(id=k, label=v) for k, v in FAMILY_ROLE_LABELS.items()],
        relations=[Choice(id=k, label=v) for k, v in RELATION_WORDS.items()],
        agreements=[Choice(id=k, label=v) for k, v in AGREEMENT_LABELS.items()],
    )


def family_labels(sample_ids: list[str]) -> dict[str, FamilyLabels]:
    """Each sample's family labels as last saved (one Dagster read for all of them)."""
    return {sample_id: details.family() for sample_id, details in samples.read_details_many(sample_ids).items()}


def cohort_kinship(user: str, cohort_id: str) -> CohortKinship:
    """What is stored for each pair of the cohort's members, beside what their labels imply. A pair nobody has
    estimated for these files, or with a member whose file has not been read, is ``not_computed``."""
    members = _stored_cohort(user, cohort_id).members
    stored = [stored_pair(cohort_prs.sample_dir(a), cohort_prs.sample_dir(b), a, b)
              for a, b in combinations(members, 2)]
    pairs = with_labels(stored, members, family_labels(members))
    return CohortKinship(cohort_id=cohort_id, members=members, pairs=pairs,
                         disagreements=sum(1 for p in pairs if p.agreement == "disagrees"))


def start_cohort_kinship(user: str, cohort_id: str, body: KinshipStart) -> JobRecord:
    """One job over every pair of the cohort's members; one whose file is not on this machine keeps its entry, skipped
    with the reason, and one whose file nothing has read yet is read first. `Invalid` for fewer than two members."""
    members = _stored_cohort(user, cohort_id).members
    skipped = {m: reason for m in members if (reason := cohort_prs.cannot_run_reason(m)) is not None}
    run = [m for m in members if m not in skipped]
    if len(run) < 2:
        raise Invalid("Relatedness needs two members on this machine; "
                      + ("; ".join(f"{m}: {r}" for m, r in skipped.items()) or "the cohort has fewer than two"))
    species = samples.member_species(run)
    return jobs.create_kinship_job(members, KinshipRequest(
        user=plain_component(user, "user"), cohort_id=cohort_id, force=body.force, sample_ids=run,
        sample_dirs=[str(cohort_prs.sample_dir(m)) for m in run], species=[species[m] for m in run],
    ), skipped)


class PedigreeImport(BaseModel):
    """What a pedigree file's people became: the samples labelled, and the people no sample was found for."""

    labelled: dict[str, str] = Field(default_factory=dict, description="Individual id -> the sample it is")
    unmatched: dict[str, str] = Field(default_factory=dict, description="Individual id -> why no sample was labelled")


def match_individuals(individuals: list[str], sample_names: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Which sample each individual id is. ``sample_names`` maps a sample's name to its saved subject id.

    A sample of exactly that name, else the one sample whose subject id is the individual, else the one sample
    whose name starts with the id and a dot (``HG002.novaseq...``). Two candidates are no match: a label put on
    the wrong one of two files is the mistake this feature exists to find.
    """
    matched: dict[str, str] = {}
    unmatched: dict[str, str] = {}
    for individual in individuals:
        if individual in sample_names:
            matched[individual] = individual
            continue
        by_subject = [name for name, subject in sample_names.items() if subject and subject == individual]
        by_prefix = [name for name in sample_names if name.startswith(individual + ".")]
        candidates = by_subject or by_prefix
        if len(candidates) == 1:
            matched[individual] = candidates[0]
        elif candidates:
            unmatched[individual] = "several samples could be it: " + ", ".join(sorted(candidates))
        else:
            unmatched[individual] = "no sample of that name or subject id"
    return matched, unmatched


def import_pedigree(user: str, rows: list[PedigreeRow]) -> PedigreeImport:
    """Label *user*'s samples from a pedigree file's rows (`family.parse_pedigree`): family id, role and the
    links to the father's and the mother's samples. What a sample's details hold otherwise stays."""
    user = plain_component(user, "user")
    listed = [s for s in catalog.list_samples(user).samples if s.user == user]
    details = samples.read_details_many([s.sample_id for s in listed])
    names = {s.sample: details[s.sample_id].subject_id for s in listed}
    matched, unmatched = match_individuals([r.individual for r in rows], names)
    sample_of = {individual: f"{user}/{sample}" for individual, sample in matched.items()}
    labels = pedigree_labels(rows, sample_of)
    labelled: dict[str, str] = {}
    for individual, sample_id in sample_of.items():
        # The file's own links may not be a pedigree (a person as their own grandparent): such a row is refused.
        problem = link_problem(sample_id, labels[sample_id], labels, set(labels))
        if problem:
            unmatched[individual] = problem
            continue
        label = labels[sample_id]
        samples.write_details(sample_id, samples.SampleDetailsChange(
            family_id=label.family_id, family_role=label.family_role, father=label.father, mother=label.mother))
        labelled[individual] = sample_id
    return PedigreeImport(labelled=labelled, unmatched=unmatched)
