"""Which reference genome a sample is analysed on, and why a sample cannot be.

A sample of a species without modules is refused first (`species.no_modules_refusal`); what follows is about
human samples.

Every annotation path reads GRCh38 positions (`TARGET_BUILD`): module coordinates, the Ensembl snapshot,
the GIAB mask, the polygenic scores the web UI computes. Normalization (`normalization.normalize_vcf`)
decides a file's build from just-vcf's facet: a GRCh38 file is read as written, a `LIFTABLE_BUILDS` file
is lifted to GRCh38, any other build is refused. What it decided is kept beside the normalized parquet in
`restoration.VCF_FACET_NAME` (`assembly_label` after the lift, `lifted_from` when it lifted).

So the build a sample is analysed on is **the parquet's**, read from that record (`read_parquet_build`),
not the build the upload form or the VCF header declared. The declared build still decides where the
record cannot: before the sample is normalized, and when just-vcf could not tell the build (a null
`assembly_label`, which normalization reads as GRCh38). `build_refusal` is the one verdict the web UI,
the PRS set-up and the predictions tab ask.

This module imports neither just-vcf nor Dagster, so the web UI and its compute workers load it cheaply.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.species import HUMAN_ID, capability_refusal, no_modules_refusal, resolve_species

#: The build every annotation path reads.
TARGET_BUILD = "GRCh38"

#: The build normalization lifts to `TARGET_BUILD` (the chain and the reference store: `annotation.liftover`).
LIFT_SOURCE_BUILD = "GRCh37"

#: Builds normalization lifts to `TARGET_BUILD`.
LIFTABLE_BUILDS: frozenset[str] = frozenset({LIFT_SOURCE_BUILD})

HUMAN = "Homo sapiens"


class UnsupportedBuildError(ValueError):
    """The sample's build is neither `TARGET_BUILD` nor one normalization lifts to it."""


class ParquetBuild(BaseModel):
    """The build recorded beside a sample's normalized parquet.

    `assembly_label` is just-vcf's label for the parquet's positions (null when it could not tell);
    `lifted_from` names the build the file was lifted from, when it was.
    """

    assembly_label: str | None = None
    lifted_from: str | None = None


def read_parquet_build(sample_dir: Path) -> ParquetBuild | None:
    """The build recorded beside the normalized parquet in `sample_dir`, or None when there is no record.

    No record means the sample is not normalized yet, or was normalized before just-vcf read files
    (normalization version 3 or older, which the next normalization replaces).
    """
    facet_path = sample_dir / VCF_FACET_NAME
    if not facet_path.is_file():
        return None
    record = json.loads(facet_path.read_text(encoding="utf-8"))
    return ParquetBuild(assembly_label=record.get("assembly_label"), lifted_from=record.get("lifted_from"))


def analysed_build(declared: str | None, parquet: ParquetBuild | None) -> str:
    """The build the sample's positions are on for analysis: the parquet's label, else the declared one.

    A missing declaration reads as `TARGET_BUILD`, the upload's default.
    """
    if parquet is not None and parquet.assembly_label:
        return parquet.assembly_label
    return declared or TARGET_BUILD


def build_refusal(species: str | None, declared: str | None, parquet: ParquetBuild | None) -> str:
    """Why the sample cannot be analysed on its build, or `""` when it can.

    `declared` is the build the VCF header or the upload form names; `parquet` what normalization recorded
    (None before it ran). A sample of a species no module exists for, or of one the app does not know, is
    refused whatever its build (`species.no_modules_refusal`, RM22): read with the human modules it gave
    results about another animal's genome. The build rules below are the human ones; a species that gains
    modules brings its own.
    """
    refused = no_modules_refusal(species)
    if refused:
        return refused
    if resolve_species(species).species_id != HUMAN_ID:
        return ""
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
    build = declared or TARGET_BUILD
    if build == TARGET_BUILD:
        return ""
    if build in LIFTABLE_BUILDS and parquet is None:
        return (
            f"This genome is on the {build} reference. It is converted to {TARGET_BUILD} when the file is "
            f"prepared (normalized), which starts when the sample is selected; analysis opens once that is done."
        )
    if build in LIFTABLE_BUILDS:
        # Prepared, yet the file itself did not say its build, so it was read as GRCh38 and not converted.
        return (
            f"This genome is marked as {build}, but the file itself does not say which reference it is on, "
            f"so it could not be converted to {TARGET_BUILD}. Reading it as {TARGET_BUILD} would give wrong "
            f"or empty results, so analysis of this file is switched off."
        )
    return _not_convertible(build)


def prediction_refusal(species: str | None, declared: str | None, parquet: ParquetBuild | None) -> str:
    """Why a prediction model cannot score the sample, or `""` when it can: its species first, in words about
    prediction models (`build_refusal` speaks of modules, which a prediction does not run), then its build."""
    return capability_refusal(species, "predictions") or build_refusal(species, declared, parquet)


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
    return metadata


def _not_convertible(build: str) -> str:
    liftable = ", ".join(sorted(LIFTABLE_BUILDS))
    return (
        f"This genome is on the {build} reference. The app reads {TARGET_BUILD} files, and converts "
        f"{liftable} files to {TARGET_BUILD}; there is no conversion from {build}, and a {build} file read "
        f"as {TARGET_BUILD} would give wrong or empty results, so analysis of this file is switched off."
    )
