"""Which reference genome a sample is analysed on, and why a sample cannot be.

A sample of a species without modules is refused first (`species.no_modules_refusal`). A sample of another
species that has modules is analysed on its own assembly, the one normalization named for it from the species'
table (`species_assemblies`), never lifted and never read as GRCh38 (`_species_refusal`); a module on another
assembly of that species is left out of its run (`module_assembly_refusal`). What follows is about human samples.

Every annotation path reads GRCh38 positions (`TARGET_BUILD`): module coordinates, the Ensembl snapshot,
the GIAB mask, the polygenic scores the web UI computes. Normalization (`normalization.normalize_vcf`)
decides a file's build from just-vcf's facet and from the file's own rows (`build_from_rows`): a GRCh38
file is read as written, a `LIFTABLE_BUILDS` file is lifted to GRCh38, any other build is refused, and so
is a file whose build neither its header nor its rows tell. What it decided is kept beside the normalized
parquet in `restoration.VCF_FACET_NAME` (`assembly_label` after the lift, `lifted_from` when it lifted).

So the build a sample is analysed on is **the parquet's**, read from that record (`read_parquet_build`),
not the build the upload form or the VCF header declared. The declared build speaks only before the sample
is normalized. **A record that names no build is never read as GRCh38** (GitHub issue 57): only
normalization before the row check wrote one for a person's file, and `build_refusal` refuses it until the
sample is normalized again. `build_refusal` is the one verdict the web UI, the PRS set-up and the
predictions tab ask.

This module imports neither just-vcf nor Dagster, so the web UI and its compute workers load it cheaply.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.annotation.species_assemblies import analysis_build, known_builds
from just_dna_pipelines.predictions.runtime import runtime_refusal
from just_dna_pipelines.species import (
    HUMAN_ID,
    Species,
    capability_refusal,
    no_modules_refusal,
    our_assembly,
    resolve_species,
)

#: The build every annotation path reads.
TARGET_BUILD = "GRCh38"

#: The build normalization lifts to `TARGET_BUILD` (the chain and the reference store: `annotation.liftover`).
LIFT_SOURCE_BUILD = "GRCh37"

#: Builds normalization lifts to `TARGET_BUILD`.
LIFTABLE_BUILDS: frozenset[str] = frozenset({LIFT_SOURCE_BUILD})

HUMAN = "Homo sapiens"


#: `assembly_label_by` in the facet record when the label is ours (`species_assemblies`), not just-vcf's.
LABELLED_BY_US = "just-dna-lite"

#: What `analysed_build` answers for a prepared copy whose record names no build and whose file declares none.
UNKNOWN_BUILD = "unknown"


class UnsupportedBuildError(ValueError):
    """The sample's build is neither `TARGET_BUILD` nor one normalization lifts to it; for a sample of
    another species, no assembly of that species could be named for its file."""


class ContigNamesError(UnsupportedBuildError):
    """The file's chromosome names could not be kept apart when it was read
    (`species_assemblies.conflated_contigs`)."""


class ParquetBuild(BaseModel):
    """The build recorded beside a sample's normalized parquet.

    `assembly_label` is the build of the parquet's positions: just-vcf's label, or the one normalization told
    from the rows; null only in a record written before the rows were asked (normalization version 8 or older);
    `lifted_from` names the build the file was lifted from, when it was. `species` is the vocabulary id the
    file was normalized as when that was a species with its own assemblies (dog, cat, cow, horse, mouse);
    null for a file normalized as a person's, which is every record written before other species were read.
    """

    assembly_label: str | None = None
    lifted_from: str | None = None
    species: str | None = None
    # For such a species, how the assembly is known: `contig_lengths` (detected), `caller_reference` (the
    # reference file the header names) or `declared` (the sample's details alone).
    known_from: str | None = None


def read_parquet_build(sample_dir: Path) -> ParquetBuild | None:
    """The build recorded beside the normalized parquet in `sample_dir`, or None when there is no record.

    No record means the sample is not normalized yet, or was normalized before just-vcf read files
    (normalization version 3 or older, which the next normalization replaces).
    """
    facet_path = sample_dir / VCF_FACET_NAME
    if not facet_path.is_file():
        return None
    record = json.loads(facet_path.read_text(encoding="utf-8"))
    return ParquetBuild(
        assembly_label=record.get("assembly_label"),
        lifted_from=record.get("lifted_from"),
        species=record.get("species"),
        known_from=record.get("assembly_known_from"),
    )


def analysed_build(declared: str | None, parquet: ParquetBuild | None) -> str:
    """The build the sample's positions are on for analysis: the parquet's label, else the declared one.

    Before the sample is prepared a missing declaration reads as `TARGET_BUILD`, the upload's default, which
    normalization then checks. A prepared copy whose record names no build is on the declared one at best,
    and on `UNKNOWN_BUILD` when none is declared: it is never taken for `TARGET_BUILD` (`build_refusal`
    refuses it either way).
    """
    if parquet is not None and parquet.assembly_label:
        return parquet.assembly_label
    if parquet is not None:
        return declared or UNKNOWN_BUILD
    return declared or TARGET_BUILD


def build_refusal(species: str | None, declared: str | None, parquet: ParquetBuild | None) -> str:
    """Why the sample cannot be analysed on its build, or `""` when it can.

    `declared` is the build the VCF header or the upload form names; `parquet` what normalization recorded
    (None before it ran; then the declared build is only what normalization will check, never proof). A sample of a species no module exists for, or of one the app does not know, is
    refused whatever its build (`species.no_modules_refusal`, RM22): read with the human modules it gave
    results about another animal's genome. The build rules below are the human ones; a species that gains
    modules brings its own.
    """
    refused = no_modules_refusal(species)
    if refused:
        return refused
    found = resolve_species(species).species
    if found is not None and found.id != HUMAN_ID:
        return _species_refusal(found, parquet)
    if parquet is not None and parquet.species:
        return _prepared_as_another_species(HUMAN, parquet.species)
    if parquet is not None and parquet.assembly_label == TARGET_BUILD:
        # Read as GRCh38, or lifted to it: the parquet is on GRCh38 whatever the form says.
        return ""
    if parquet is not None and parquet.assembly_label in LIFTABLE_BUILDS:
        # Only normalization before the lift wrote such a record; the next one lifts it.
        return (
            f"This genome is on the {parquet.assembly_label} reference, and its prepared copy was made before "
            f"the app converted {parquet.assembly_label} files to {TARGET_BUILD}. It is prepared again, and "
            f"converted, when the sample is selected; analysis opens once that is done."
        )
    if parquet is not None and parquet.assembly_label:
        return _not_convertible(parquet.assembly_label)
    if parquet is not None:
        # Only normalization before the row check wrote a record without a build: the file was read as
        # GRCh38 on trust then. The next normalization tells its build from its rows, or refuses the file.
        return (
            f"This genome's file does not say which reference it is on, and its prepared copy was made before "
            f"the app told that from the file's own rows, so it was read as {TARGET_BUILD} without proof. "
            f"A {LIFT_SOURCE_BUILD} file read so shows false findings. It is prepared (normalized) again when "
            f"the sample is selected; analysis opens once that is done."
        )
    build = declared or TARGET_BUILD
    if build == TARGET_BUILD:
        return ""
    if build in LIFTABLE_BUILDS:
        return (
            f"This genome is on the {build} reference. It is converted to {TARGET_BUILD} when the file is "
            f"prepared (normalized), which starts when the sample is selected; analysis opens once that is done."
        )
    return _not_convertible(build)


def _prepared_as_another_species(now: str, then: str | None) -> str:
    was = resolve_species(then).label if then else "human (or none was given)"
    return (
        f"This genome's prepared copy was made while its species was {was}; it is now given as {now}, and a "
        f"file is read by its species' own chromosomes and assemblies. It is prepared (normalized) again when "
        f"the sample is selected; analysis opens once that is done."
    )


def _species_refusal(found: Species, parquet: ParquetBuild | None) -> str:
    """Why a sample of a non-human species that has modules cannot be analysed, or `""`.

    Its assembly is the one normalization recorded: one of the species' own (`species_assemblies`), named
    from the file's header or from the sample's details. Before normalization nothing is refused here:
    normalization names the assembly or refuses the file. A record written while the sample was read as
    another species' (a dog's file first saved without a species) is not this species' reading of it.
    """
    builds = known_builds(found.id)
    if not builds:
        return (
            f"This is a {found.label} genome, and the app cannot yet tell which {found.common_name} assembly a "
            f"file is on, so its positions cannot be matched to a module's. Analysis of this file is switched off."
        )
    if parquet is None:
        return ""
    if parquet.species != found.id:
        return _prepared_as_another_species(found.label, parquet.species)
    # One analysis build per species (Anton, 2026-12-24): normalization converts a file on an older build to
    # it or refuses the file, so a record on any other build is from before that, or not this species' at all.
    target = analysis_build(found.id)
    if parquet.assembly_label == target:
        return ""
    return (
        f"This {found.common_name} genome is on {parquet.assembly_label or 'an assembly the file does not name'}; "
        f"the analysis build for {found.common_name} is {target}, and modules are written on it. A file on an "
        f"older build ({', '.join(b for b in builds if b != target)}) is converted when it is prepared, where a "
        f"conversion exists; it is not read on another build, so analysis of this file is switched off."
    )


def module_assembly_refusal(species: str | None, parquet: ParquetBuild | None, module_assembly: str) -> str:
    """Why a module on `module_assembly` cannot be matched to this sample's positions, or `""`.

    The one rule for a module on another assembly than the sample is analysed on (format 0.14: match only the
    same species and build): that module is left out of the run with this reason, and the others run. There
    is no conversion between a species' assemblies here, so a module on CanFam3.1 and a sample on ROS_Cfam_1.0
    share no coordinate. A human sample is always on `TARGET_BUILD` after normalization (a GRCh37 file is
    lifted), so a human module is compared with that, never with the build the file declared: a module written
    on GRCh37 or T2T would be joined by position on the wrong reference. The two labels meet in
    `species.our_assembly` (the format's `T2T-CHM13` is our `T2T-CHM13v2.0`).
    """
    found = resolve_species(species).species
    if found is not None and found.id != HUMAN_ID:
        if parquet is None or not parquet.assembly_label:
            return ""
        on = parquet.assembly_label
    else:
        on = TARGET_BUILD
    stated = our_assembly(module_assembly)
    if stated == our_assembly(on):
        return ""
    if found is None or found.id == HUMAN_ID:
        return (
            f"the module's positions are on {stated or 'an assembly it does not state'} and a human genome is "
            f"analysed on {on} here (a GRCh37 file is converted to it); the module was not matched to this file"
        )
    return (
        f"the module's positions are on {stated or 'an assembly it does not state'} and this "
        f"{found.common_name} genome is on {on}; there is no conversion between "
        f"{found.common_name} assemblies here, so the module was not matched to this file"
    )


def prediction_refusal(species: str | None, declared: str | None, parquet: ParquetBuild | None) -> str:
    """Why a prediction model cannot score the sample, or `""` when it can: its species first, in words about
    prediction models (`build_refusal` speaks of modules, which a prediction does not run), then its build, then
    whether this machine can run a model at all (no ONNX Runtime on an Intel Mac)."""
    return (
        capability_refusal(species, "predictions")
        or build_refusal(species, declared, parquet)
        or runtime_refusal()
    )


def require_analysable(species: str | None, declared: str | None, sample_dir: Path) -> ParquetBuild | None:
    """The build recorded for the normalized parquet in `sample_dir`; raises `UnsupportedBuildError` with
    `build_refusal`'s reason when the sample cannot be analysed on it.

    Every annotation engine calls this before reading the parquet, so the CLI, the MCP worker and the web
    UI refuse the same samples for the same reason.
    """
    parquet = read_parquet_build(sample_dir)
    refused = build_refusal(species, declared, parquet)
    if refused:
        raise UnsupportedBuildError(refused)
    return parquet


def build_metadata(declared: str | None, parquet: ParquetBuild | None) -> dict[str, str]:
    """What a run records about the build: the one it analysed, and the one lifted from, when lifted."""
    metadata = {"reference_genome": analysed_build(declared, parquet)}
    if parquet is not None and parquet.lifted_from:
        metadata["lifted_from"] = parquet.lifted_from
    if parquet is not None and parquet.species:
        metadata["normalized_as_species"] = parquet.species
    if parquet is not None and parquet.known_from:
        metadata["assembly_known_from"] = parquet.known_from
    return metadata


def _not_convertible(build: str) -> str:
    liftable = ", ".join(sorted(LIFTABLE_BUILDS))
    return (
        f"This genome is on the {build} reference. The app reads {TARGET_BUILD} files, and converts "
        f"{liftable} files to {TARGET_BUILD}; there is no conversion from {build}, and a {build} file read "
        f"as {TARGET_BUILD} would give wrong or empty results, so analysis of this file is switched off."
    )
