"""The species the app knows, what each can be analysed with, and whether a module fits a sample (RM22).

One checked vocabulary (`SPECIES`): an id, the names, the NCBI taxon id, the assemblies known for it and its
capabilities. Only human has any capability today: the modules, the PGS Catalog, the ancestry panels, the GIAB mask
restoration reads, the prediction models and the liftover chain are all human.

A sample's species is free text (the sample form's `species`, stored on its `user_vcf_source` materialization as the
Reflex UI writes it, e.g. "Homo sapiens"). `resolve_species` maps that text to the vocabulary tolerantly. Text that
names no known species stays as it is and is `unrecognised`, never read as human; no text at all is `not_given` and
read as human, the upload form's default.

A module states the species and assembly it is for (`ModuleInfo.species`, `ModuleInfo.assembly`, filled by
`module_requirement`): from its manifest once the format has such a field, else from `modules.yaml`'s
`module_metadata`, else human on GRCh38, which every module compiled so far is. `annotation_refusal` is the one
verdict on whether a set of modules may run on a sample; `capability_refusal` the one on a single capability.

This module imports nothing heavy, so the web UI, the API and the workers all load it cheaply.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Mapping, Optional

from pydantic import BaseModel, Field

HUMAN_ID = "homo_sapiens"
DEFAULT_ASSEMBLY = "GRCh38"

Capability = Literal["annotation_modules", "prs", "ancestry", "restoration", "predictions", "liftover"]
SpeciesStatus = Literal["recognised", "not_given", "unrecognised"]
RequirementSource = Literal["manifest", "config", "default"]


class SpeciesCapabilities(BaseModel):
    """What the app can do for a species today; the UI shows a tab only where its capability is true."""

    annotation_modules: bool = Field(False, description="Annotation modules exist for the species")
    prs: bool = Field(False, description="Polygenic scores can be computed")
    ancestry: bool = Field(False, description="Ancestry can be inferred")
    restoration: bool = Field(False, description="Reference genotypes can be restored from a variant-only file")
    predictions: bool = Field(False, description="A prediction model can score the sample's variants")
    liftover: bool = Field(False, description="A file on an older assembly can be converted")


class Species(BaseModel):
    """One species of the vocabulary."""

    id: str = Field(description="The checked id, the scientific name in lower case with underscores")
    common_name: str
    scientific_name: str
    taxon_id: int = Field(description="NCBI Taxonomy id")
    assemblies: list[str] = Field(description="Known reference assemblies, the current one first")
    capabilities: SpeciesCapabilities = Field(default_factory=SpeciesCapabilities)
    aliases: list[str] = Field(default_factory=list, exclude=True)

    @property
    def label(self) -> str:
        return f"{self.common_name} ({self.scientific_name})"


SPECIES: tuple[Species, ...] = (
    Species(
        id=HUMAN_ID, common_name="human", scientific_name="Homo sapiens", taxon_id=9606,
        assemblies=["GRCh38", "GRCh37", "T2T-CHM13v2.0"],
        capabilities=SpeciesCapabilities(annotation_modules=True, prs=True, ancestry=True, restoration=True,
                                         predictions=True, liftover=True),
        aliases=["homo sapiens sapiens", "h sapiens", "hs"],
    ),
    Species(
        id="canis_lupus_familiaris", common_name="dog", scientific_name="Canis lupus familiaris", taxon_id=9615,
        assemblies=["ROS_Cfam_1.0", "UU_Cfam_GSD_1.0", "CanFam3.1"],
        aliases=["canis familiaris", "canis lupus", "domestic dog"],
    ),
    Species(
        id="felis_catus", common_name="cat", scientific_name="Felis catus", taxon_id=9685,
        assemblies=["F.catus_Fca126_mat1.0", "Felis_catus_9.0"],
        aliases=["felis silvestris catus", "domestic cat"],
    ),
    Species(
        id="bos_taurus", common_name="cow", scientific_name="Bos taurus", taxon_id=9913,
        assemblies=["ARS-UCD2.0", "ARS-UCD1.2", "UMD3.1"],
        aliases=["cattle", "bovine"],
    ),
    Species(
        id="equus_caballus", common_name="horse", scientific_name="Equus caballus", taxon_id=9796,
        assemblies=["EquCab3.0", "EquCab2.0"],
        aliases=["equus ferus caballus"],
    ),
    Species(
        id="mus_musculus", common_name="mouse", scientific_name="Mus musculus", taxon_id=10090,
        assemblies=["GRCm39", "GRCm38"],
        aliases=["house mouse"],
    ),
)

SPECIES_BY_ID: dict[str, Species] = {s.id: s for s in SPECIES}


def _key(text: str) -> str:
    return re.sub(r"[\s_\-.]+", " ", text.strip().lower()).strip()


_BY_NAME: dict[str, Species] = {
    _key(name): s
    for s in SPECIES
    for name in (s.id, s.common_name, s.scientific_name, str(s.taxon_id), f"taxon {s.taxon_id}", *s.aliases)
}


class SpeciesMatch(BaseModel):
    """A species text set against the vocabulary."""

    text: str = Field(description="The text as given, trimmed; empty when none was given")
    species_id: Optional[str] = Field(description="The vocabulary id; null when the text names no known species")
    status: SpeciesStatus = Field(description="recognised, not_given (read as human) or unrecognised")

    @property
    def species(self) -> Optional[Species]:
        return SPECIES_BY_ID.get(self.species_id) if self.species_id else None

    @property
    def label(self) -> str:
        """What to call the species in a sentence: the vocabulary's names, else the text in quotes."""
        found = self.species
        return found.label if found is not None else f'"{self.text}"'

    @property
    def capabilities(self) -> SpeciesCapabilities:
        found = self.species
        return found.capabilities if found is not None else SpeciesCapabilities()


def resolve_species(text: Optional[str]) -> SpeciesMatch:
    """*text* against the vocabulary: by id, scientific or common name, taxon id or a known synonym, whatever
    the case, underscores or spacing. No text is human, said as `not_given`; unknown text is `unrecognised`."""
    given = (text or "").strip()
    if not given:
        return SpeciesMatch(text="", species_id=HUMAN_ID, status="not_given")
    found = _BY_NAME.get(_key(given))
    if found is None:
        return SpeciesMatch(text=given, species_id=None, status="unrecognised")
    return SpeciesMatch(text=given, species_id=found.id, status="recognised")


class UnknownSpecies(ValueError):
    """A species filter that names no species of the vocabulary."""


def species_filter(text: str) -> str:
    """The vocabulary id a `?species=` filter names; `UnknownSpecies` otherwise, listing the ids."""
    match = resolve_species(text)
    if match.status != "recognised" or match.species_id is None:
        raise UnknownSpecies(f"Unknown species {text!r}. Known: {', '.join(SPECIES_BY_ID)}")
    return match.species_id


class ModuleRequirement(BaseModel):
    """The species and assembly a module is for, and where that was stated."""

    species: str = Field(HUMAN_ID, description="A vocabulary id, or the stated text when it names no known species")
    assembly: str = DEFAULT_ASSEMBLY
    source: RequirementSource = "default"

    @property
    def label(self) -> str:
        return resolve_species(self.species).label


def _stated(holder: Any, name: str) -> Optional[str]:
    value = holder.get(name) if isinstance(holder, Mapping) else getattr(holder, name, None)
    return value.strip() if isinstance(value, str) and value.strip() else None


def module_requirement(manifest: Any = None, config: Any = None) -> ModuleRequirement:
    """A module's requirement from its *manifest* (a model or a mapping; `species` / `assembly` at its top level
    or under `identity`, wherever the format puts them once it has them), else from its `modules.yaml` entry
    (*config*), else human on GRCh38. Each of the two values falls through on its own."""
    holders: list[tuple[RequirementSource, Any]] = []
    if manifest is not None:
        identity = manifest.get("identity") if isinstance(manifest, Mapping) else getattr(manifest, "identity", None)
        holders += [("manifest", manifest), ("manifest", identity)]
    if config is not None:
        holders.append(("config", config))
    species: Optional[str] = None
    assembly: Optional[str] = None
    source: RequirementSource = "default"
    for where, holder in holders:
        if holder is None:
            continue
        if species is None and (found := _stated(holder, "species")) is not None:
            species, source = found, where
        if assembly is None and (found := _stated(holder, "assembly")) is not None:
            assembly = found
    if species is None:
        return ModuleRequirement(assembly=assembly or DEFAULT_ASSEMBLY, source="default" if assembly is None else source)
    match = resolve_species(species)
    known = match.species
    return ModuleRequirement(
        species=match.species_id or match.text,
        assembly=assembly or (known.assemblies[0] if known is not None else ""),
        source=source,
    )


_CAPABILITY_WORDS: dict[str, tuple[str, str]] = {
    "annotation_modules": ("Annotation", "every module here is for human"),
    "prs": ("Polygenic scores", "the PGS Catalog's scores are human"),
    "ancestry": ("Ancestry inference", "the reference panels are human"),
    "restoration": ("Restoring reference genotypes", "the mask it reads is human"),
    "predictions": ("Prediction models", "the models were trained on the human genome"),
    "liftover": ("Converting between assemblies", "the only chain here is human GRCh37 to GRCh38"),
}


def _unrecognised(match: SpeciesMatch) -> str:
    known = ", ".join(s.common_name for s in SPECIES)
    return (
        f"The species of this genome is given as {match.label}, which is not a species the app knows ({known}), "
        f"so nothing can be matched to it. Set the species in the sample's details."
    )


def capability_refusal(sample_species: Optional[str], capability: Capability) -> str:
    """Why *capability* is not available for a sample of this species, or `""` when it is."""
    match = resolve_species(sample_species)
    if match.species is None:
        return _unrecognised(match)
    if getattr(match.capabilities, capability):
        return ""
    what, why = _CAPABILITY_WORDS[capability]
    return f"{what} is not available for {match.label} genomes yet: {why}."


def no_modules_refusal(sample_species: Optional[str]) -> str:
    """Why a sample of this species cannot be annotated at all, or `""` when modules exist for it."""
    match = resolve_species(sample_species)
    found = match.species
    if found is None:
        return _unrecognised(match) + " Analysis of this file is switched off."
    if found.capabilities.annotation_modules:
        return ""
    return (
        f"This is a {found.label} genome. No modules exist yet for {found.common_name}: every module here is for "
        f"human, so analysis of this file is switched off."
    )


def annotation_refusal(sample_species: Optional[str], modules: Mapping[str, ModuleRequirement]) -> str:
    """Why *modules* (name to requirement) may not run on a sample of this species, or `""` when they may.

    A species with no modules at all is refused first, then each module that is for another species; the
    message names the sample's species and the modules' species both.
    """
    match = resolve_species(sample_species)
    other = {name: req for name, req in modules.items() if req.species != match.species_id}
    by_species: dict[str, list[str]] = {}
    for name, req in sorted(other.items()):
        by_species.setdefault(req.label, []).append(name)
    asked = "; ".join(f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} for {label}"
                      for label, names in by_species.items())
    refused = no_modules_refusal(sample_species)
    if refused:
        return f"{refused} Of the modules asked for, {asked}." if asked else refused
    if not other:
        return ""
    return f"This is a {match.label} genome, and of the modules asked for, {asked}. A module runs only on its own species."
