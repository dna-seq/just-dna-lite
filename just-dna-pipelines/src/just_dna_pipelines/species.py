"""The species the app knows, what each can be analysed with, and whether a module fits a sample (RM22).

One checked vocabulary (`SPECIES`): an id, the names, the NCBI taxon id, the assemblies known for it and its
capabilities. Only human has any capability today: the modules, the PGS Catalog, the ancestry panels, the GIAB mask
restoration reads, the prediction models, the liftover chain and the Ensembl snapshot are all human. What a species
lacks is off for its samples, each step saying so (`steps_off`), never run with the human data.

A sample's species is free text (the sample form's `species`, stored on its `user_vcf_source` materialization as the
Reflex UI writes it, e.g. "Homo sapiens"). `resolve_species` maps that text to the vocabulary tolerantly, label
forms included ("Human (Homo sapiens)", "NCBITaxon:9606"). Text that names no known species stays as it is and is
`unrecognised`, never read as human; the form's own "Other" is `other`, a choice made on purpose and refused in its
own words; no text at all (or "N/A", "unknown") is `not_given` and read as human, the upload form's default.

A module states the species and assembly it is for (`ModuleInfo.species`, `ModuleInfo.assembly`, filled by
`module_requirement`): from its manifest through the format's own `module_species`
(0.14), else from the manifest's raw keys, else from `modules.yaml`'s `module_metadata`, else human on GRCh38,
which every module compiled before 0.14 is. `annotation_refusal` is the one verdict on whether a set of modules may
run on a sample of a species (a module on another assembly is `annotation.builds.module_assembly_refusal`'s); `capability_refusal` the one on a single capability.

Besides pydantic this module imports only the format's manifest models and its assembly table, so the web UI, the API and the workers all
load it cheaply.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Mapping, Optional

from just_dna_format.manifest import ModuleManifest, module_species
from just_dna_format.spelling import ASSEMBLIES
from pydantic import BaseModel, Field

HUMAN_ID = "homo_sapiens"
DEFAULT_ASSEMBLY = "GRCh38"

Capability = Literal["annotation_modules", "prs", "ancestry", "restoration", "predictions", "liftover", "ensembl"]
SpeciesStatus = Literal["recognised", "not_given", "other", "unrecognised"]
#: Where a module's species was stated. `stated`, `pre_0_14_default`, `genome_build` and `unknown` are the
#: format's own (`just_dna_format.manifest.module_species`, 0.14), kept as it gives them; `manifest` is a manifest's
#: raw keys (a store card or a mapping), `config` is `modules.yaml`, `default` is
#: nothing stated anywhere.
RequirementSource = Literal["manifest", "config", "default", "stated", "pre_0_14_default", "genome_build", "unknown"]
#: The species of a module whose manifest does not say and whose build tells nothing: no species, never human.
UNKNOWN_SPECIES = ""


class SpeciesCapabilities(BaseModel):
    """What the app can do for a species today; the UI shows a tab only where its capability is true."""

    annotation_modules: bool = Field(False, description="Annotation modules exist for the species")
    prs: bool = Field(False, description="Polygenic scores can be computed")
    ancestry: bool = Field(False, description="Ancestry can be inferred")
    restoration: bool = Field(False, description="Reference genotypes can be restored from a variant-only file")
    predictions: bool = Field(False, description="A prediction model can score the sample's variants")
    liftover: bool = Field(False, description="A file on an older assembly can be converted")
    ensembl: bool = Field(False, description="Ensembl's variation data can be joined: the Ensembl annotation and "
                          "what kind of variant a report row is")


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
                                         predictions=True, liftover=True, ensembl=True),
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
    # The two below have no capability and no plan yet; they are here because the sample form offers them, and a
    # choice from our own list must not be answered with "not a species the app knows".
    Species(
        id="rattus_norvegicus", common_name="rat", scientific_name="Rattus norvegicus", taxon_id=10116,
        assemblies=["GRCr8", "mRatBN7.2", "Rnor_6.0"],
        aliases=["brown rat", "norway rat"],
    ),
    Species(
        id="danio_rerio", common_name="zebrafish", scientific_name="Danio rerio", taxon_id=7955,
        assemblies=["GRCz11", "GRCz10"],
        aliases=["zebra fish"],
    ),
)

SPECIES_BY_ID: dict[str, Species] = {s.id: s for s in SPECIES}


def _key(text: str) -> str:
    return re.sub(r"[\s_\-.]+", " ", text.strip().lower()).strip()


#: What a form or a pipeline writes for "no species stated"; read as not given, like an empty field.
_NOT_GIVEN = frozenset({"", "n/a", "na", "none", "unknown", "not given", "not specified", "unspecified"})
#: The sample form's last choice: a species on purpose, and not one of ours.
_OTHER = frozenset({"other", "other species"})
_TAXON_PREFIX = re.compile(r"^(?:ncbi\s*taxon|ncbi\s*txid|taxonomy|taxon|taxid|txid)\s*(?:id)?\s*[:=]?\s*(?=\d)", re.IGNORECASE)
_LABEL = re.compile(r"^(?P<outside>[^()]+)\((?P<inside>[^()]+)\)$")


_BY_NAME: dict[str, Species] = {
    _key(name): s
    for s in SPECIES
    for name in (s.id, s.common_name, s.scientific_name, str(s.taxon_id), f"taxon {s.taxon_id}", *s.aliases)
}


class SpeciesMatch(BaseModel):
    """A species text set against the vocabulary."""

    text: str = Field(description="The text as given, trimmed; empty when none was given")
    species_id: Optional[str] = Field(description="The vocabulary id; null when the text names no known species")
    status: SpeciesStatus = Field(description="recognised, not_given (read as human), other (the form's own "
                                              "choice for a species not listed) or unrecognised")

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
    if given.lower() in _NOT_GIVEN:
        return SpeciesMatch(text=given, species_id=HUMAN_ID, status="not_given")
    if given.lower() in _OTHER:
        return SpeciesMatch(text=given, species_id=None, status="other")
    found = _named(given)
    if found is None:
        return SpeciesMatch(text=given, species_id=None, status="unrecognised")
    return SpeciesMatch(text=given, species_id=found.id, status="recognised")


def _named(given: str) -> Optional[Species]:
    """The species a text names: as a whole, as a taxon id with its prefix ("NCBITaxon:9606"), or as a label of
    two names ("Human (Homo sapiens)", "Homo sapiens (human)"), where a part that names another species, or one
    that names nothing, makes the whole unknown."""
    plain = _TAXON_PREFIX.sub("", given)
    found = _BY_NAME.get(_key(plain))
    if found is not None:
        return found
    label = _LABEL.match(given)
    if label is None:
        return None
    parts = [_BY_NAME.get(_key(_TAXON_PREFIX.sub("", label[part].strip()))) for part in ("outside", "inside")]
    if parts[0] is None or parts[1] is None or parts[0].id != parts[1].id:
        return None
    return parts[0]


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

    species: str = Field(HUMAN_ID, description="A vocabulary id, or the stated text when it names no known "
                         "species; empty when the species is unknown (source `unknown`), which fits no sample")
    assembly: str = Field(DEFAULT_ASSEMBLY, description="The assembly the module's positions are on, in this "
                          "vocabulary's spelling. Checked: a module runs only on a sample analysed on it "
                          "(`annotation_refusal`); empty when none is stated, which fits no sample")
    source: RequirementSource = Field("default", description="Where the species, or failing that the assembly, "
                                      "was stated")

    @property
    def label(self) -> str:
        # Never through `resolve_species` for an unknown one: no text reads as human there.
        if self.source == "unknown" or not self.species.strip():
            return "a species its manifest does not state"
        return resolve_species(self.species).label


def _stated(holder: Any, name: str) -> Optional[str]:
    """A value a manifest or a config entry states, as text. A whole number is kept (format 0.14 writes a
    module's species as its NCBI taxon id, 9615 for dog): read as text only, it was dropped and a dog module
    read as human on GRCh38, silently (the compiler team's trial, 2026-12-23). A bool is no number here."""
    value = holder.get(name) if isinstance(holder, Mapping) else getattr(holder, name, None)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value.strip() if isinstance(value, str) and value.strip() else None


# The names a manifest may give its assembly under: ours, and the format's own (`genome_build`, format 0.14).
_ASSEMBLY_KEYS: tuple[str, ...] = ("assembly", "genome_build")


def _assembly_spellings() -> dict[str, str]:
    """Each spelling the format gives one assembly (`just_dna_format.spelling.ASSEMBLIES`, its `same_as`, RM679),
    mapped to the one this vocabulary lists: the format's `T2T-CHM13` and `T2T-CHM13v2.0` are one build, ours is
    `T2T-CHM13v2.0`. A pair this vocabulary lists neither or both of is left as written."""
    ours = {name for species in SPECIES for name in species.assemblies}
    spellings: dict[str, str] = {}
    for name, assembly in ASSEMBLIES.items():
        if assembly.same_as is None:
            continue
        pair = {name, assembly.same_as}
        listed = pair & ours
        if len(listed) == 1:
            spellings.update(dict.fromkeys(pair, next(iter(listed))))
    return spellings


# The one mapping of spellings, read through `our_assembly` only.
_ASSEMBLY_SPELLINGS: dict[str, str] = _assembly_spellings()


def our_assembly(text: Optional[str]) -> str:
    """An assembly label in this vocabulary's spelling (the format's `T2T-CHM13` is `T2T-CHM13v2.0` here, by the
    format's own `same_as`); `""` for none. Every comparison of two assemblies goes through it."""
    given = (text or "").strip()
    return _ASSEMBLY_SPELLINGS.get(given, given)


def _stated_assembly(holder: Any) -> Optional[str]:
    for name in _ASSEMBLY_KEYS:
        if (found := _stated(holder, name)) is not None:
            return our_assembly(found)
    return None


def _species_of_taxon(taxon: int) -> str:
    """A taxon id as a vocabulary id, or as its own digits when the vocabulary does not know it."""
    match = resolve_species(str(taxon))
    return match.species_id or match.text


def _format_requirement(manifest: ModuleManifest, config: Any) -> Optional[ModuleRequirement]:
    """A validated manifest read through the format's `module_species` (0.14). `None` leaves the reading to the
    raw keys: the module is from before 0.14 and `modules.yaml`
    states a species for it (the only way to say one then).

    The assembly is the manifest's own `genome_build`. `unknown` (compiled by 0.14, no species, a build the
    format does not know) is no species at all: `modules.yaml` cannot make it one, and it fits no sample.
    """
    assembly = our_assembly(manifest.genome_build)
    try:
        read = module_species(manifest)
    except ValueError:
        # No species stated, and a compiler stamp the format cannot parse (`0.14.0+local`, someone's own build;
        # a stated species never reaches the stamp). Whether the module is from before 0.14 cannot be told, so
        # its species is unknown, never a default, and the discovery probe goes on instead of stopping here.
        return ModuleRequirement(species=UNKNOWN_SPECIES, assembly=assembly, source="unknown")
    if read.source == "pre_0_14_default":
        if config is not None and _stated(config, "species") is not None:
            return None
        return ModuleRequirement(species=HUMAN_ID, assembly=assembly or DEFAULT_ASSEMBLY, source="pre_0_14_default")
    if read.species is None:
        return ModuleRequirement(species=UNKNOWN_SPECIES, assembly=assembly, source="unknown")
    return ModuleRequirement(species=_species_of_taxon(read.species), assembly=assembly, source=read.source)


# The format's words for where a module's species was read (`module_species`), which a store card repeats.
_FORMAT_SOURCES: tuple[RequirementSource, ...] = ("stated", "genome_build", "pre_0_14_default", "unknown")


def _card_requirement(card: Mapping[str, Any], config: Any) -> Optional[ModuleRequirement]:
    """A store card's requirement, where the card carries the format's reading of the species as an object
    (`{"species": 9615, "name": null, "source": "stated"}`, registry 0.44). `None` where it does not, or where
    the module is from before 0.14 and `modules.yaml` states its species, as for a manifest
    (`_format_requirement`).

    Only numbers and text were read, so the object was dropped and a dog module on the store read as human
    (issue 65). No taxon in the object is no species at all: it fits no sample, and `modules.yaml` cannot make
    it one. A source word this app does not know is read as `stated`: the taxon is there, only its origin is new.
    """
    read = card.get("species")
    if not isinstance(read, Mapping):
        return None
    assembly = _stated_assembly(card) or ""
    taxon = read.get("species")
    if not isinstance(taxon, int) or isinstance(taxon, bool):
        return ModuleRequirement(species=UNKNOWN_SPECIES, assembly=assembly, source="unknown")
    source = read.get("source")
    if source == "pre_0_14_default":
        if config is not None and _stated(config, "species") is not None:
            return None
        return ModuleRequirement(species=HUMAN_ID, assembly=assembly or DEFAULT_ASSEMBLY, source="pre_0_14_default")
    if source == "unknown" or source not in _FORMAT_SOURCES:
        source = "stated"
    return ModuleRequirement(species=_species_of_taxon(taxon), assembly=assembly, source=source)


def module_requirement(manifest: Any = None, config: Any = None) -> ModuleRequirement:
    """A module's requirement from its *manifest* (a model or a mapping; `species`, as a name or an NCBI taxon id,
    and `assembly` or `genome_build`, at its top level or under `identity`), else from its `modules.yaml` entry
    (*config*), else human on GRCh38. The first holder that states a species gives the assembly too.

    A store card whose `species` is the format's reading, an object, is read by `_card_requirement`.

    A validated manifest (`ModuleManifest`) is read through the format's own `module_species`, and the result's `source` is the format's word for it (`_format_requirement`)."""
    if isinstance(manifest, ModuleManifest) and (read := _format_requirement(manifest, config)) is not None:
        return read
    if isinstance(manifest, Mapping) and (read := _card_requirement(manifest, config)) is not None:
        return read
    holders: list[tuple[RequirementSource, Any]] = []
    if manifest is not None:
        # The manifest is one holder, its top level before its `identity`: a species stated under `identity`
        # takes the `genome_build` the top level states (where format 0.13 already puts it), never the species'
        # default assembly (the review, 2026-12-24: a dog module read as ROS_Cfam_1.0 beside its own CanFam3.1).
        identity = manifest.get("identity") if isinstance(manifest, Mapping) else getattr(manifest, "identity", None)
        stated = {
            name: next((found for part in (manifest, identity) if part is not None
                        and (found := _stated(part, name)) is not None), None)
            for name in ("species", *_ASSEMBLY_KEYS)
        }
        holders.append(("manifest", stated))
    if config is not None:
        holders.append(("config", config))
    # The species and its assembly are one statement: where a holder states the species, the assembly is that
    # holder's own, else the species' first known one, never another holder's. Today's manifests all state
    # `genome_build: GRCh38` and no species, so a `modules.yaml` entry saying "cat" must not inherit GRCh38.
    for where, holder in holders:
        if holder is None or (species := _stated(holder, "species")) is None:
            continue
        match = resolve_species(species)
        known = match.species
        return ModuleRequirement(
            species=match.species_id or match.text,
            assembly=_stated_assembly(holder) or (known.assemblies[0] if known is not None else ""),
            source=where,
        )
    # No species anywhere: human, on the assembly the first holder states, which is then the source.
    for where, holder in holders:
        if holder is not None and (assembly := _stated_assembly(holder)) is not None:
            return ModuleRequirement(assembly=assembly, source=where)
    return ModuleRequirement(assembly=DEFAULT_ASSEMBLY, source="default")


_CAPABILITY_WORDS: dict[str, tuple[str, str]] = {
    "annotation_modules": ("Annotation is", "every module here is for human"),
    "prs": ("Polygenic scores are", "the PGS Catalog's scores are human"),
    "ancestry": ("Ancestry inference is", "the reference panels are human"),
    "restoration": ("Restoring reference genotypes is", "the mask it reads is human"),
    "predictions": ("Prediction models are", "the models here were trained on the human genome"),
    "liftover": ("Converting between assemblies is", "the only chain here is human GRCh37 to GRCh38"),
    "ensembl": ("Ensembl's variant annotation is", "the Ensembl snapshot here is the human one"),
}

_OTHER_REFUSAL = (
    'The species of this genome is given as "Other". No analysis exists for other species yet: everything here '
    "(modules, polygenic scores, ancestry, prediction models) is for human."
)


def _unrecognised(match: SpeciesMatch) -> str:
    known = ", ".join(s.common_name for s in SPECIES)
    return (
        f"The species of this genome is given as {match.label}, which is not a species the app knows ({known}), "
        f"so nothing can be matched to it. Set the species in the sample's details."
    )


def capability_refusal(sample_species: Optional[str], capability: Capability) -> str:
    """Why *capability* is not available for a sample of this species, or `""` when it is."""
    match = resolve_species(sample_species)
    if match.status == "other":
        return _OTHER_REFUSAL
    if match.species is None:
        return _unrecognised(match)
    if getattr(match.capabilities, capability):
        return ""
    what, why = _CAPABILITY_WORDS[capability]
    return f"{what} not available for {match.label} genomes yet: {why}."


#: The steps of an annotation run and its report that a capability stands for, in the order a report names them.
RUN_STEPS: tuple[Capability, ...] = ("restoration", "ancestry", "prs", "ensembl", "predictions", "liftover")


def steps_off(sample_species: Optional[str]) -> dict[str, str]:
    """The steps not run for a sample of this species, each with its reason (`capability_refusal`'s words);
    empty for a human sample. A run's manifest and its report carry it, so a step left out is said, not missed."""
    return {step: refused for step in RUN_STEPS if (refused := capability_refusal(sample_species, step))}


def no_modules_refusal(sample_species: Optional[str]) -> str:
    """Why a sample of this species cannot be annotated at all, or `""` when modules exist for it."""
    match = resolve_species(sample_species)
    found = match.species
    if match.status == "other":
        return _OTHER_REFUSAL + " Analysis of this file is switched off."
    if found is None:
        return _unrecognised(match) + " Analysis of this file is switched off."
    if found.capabilities.annotation_modules:
        return ""
    return (
        f"This is a {found.label} genome. No modules exist yet for {found.common_name}: every module here is for "
        f"human, so analysis of this file is switched off."
    )


def requirement_fits(requirement: ModuleRequirement, species_id: Optional[str], assembly: str) -> bool:
    """Whether a module fits a sample of this species analysed on this assembly: both must agree, and a module
    whose species is unknown, or a side that states no assembly, fits nothing."""
    if requirement.source == "unknown" or not requirement.species or requirement.species != species_id:
        return False
    return bool(assembly) and our_assembly(requirement.assembly) == our_assembly(assembly)


def annotation_refusal(sample_species: Optional[str], modules: Mapping[str, ModuleRequirement]) -> str:
    """Why *modules* (name to requirement) may not run on a sample of this species, or `""` when they may.

    A species with no modules at all is refused first, then each module that is for another species or whose
    species is unknown (a 0.14 module stating none on a build the format does not know fits no sample); the
    message names the sample's species and the modules' species both. **Species only.** A module of the sample's
    species on another assembly is not refused here: the engine leaves that one module out of the run with the
    reason and runs the rest (`annotation.builds.module_assembly_refusal`), the one rule for assemblies.
    """
    match = resolve_species(sample_species)
    other = {name: req for name, req in modules.items()
             if req.source == "unknown" or not req.species or req.species != match.species_id}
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


def comparison_refusal(members: Mapping[str, Optional[str]]) -> str:
    """Why these samples (id to species text) may not be compared in one report, or `""` when they may.

    A comparison sets one set of modules' results side by side, so every sample must be of a species that has
    modules, and all of one species. Each sample that is not is named with its own reason.
    """
    refused = {m: r for m, text in members.items() if (r := capability_refusal(text, "annotation_modules"))}
    if refused:
        return "These samples cannot be compared. " + "; ".join(f"{m}: {r}" for m, r in refused.items())
    by_species: dict[str, list[str]] = {}
    for member, text in members.items():
        by_species.setdefault(resolve_species(text).label, []).append(member)
    if len(by_species) < 2:
        return ""
    said = "; ".join(f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} {label}"
                     for label, names in by_species.items())
    return f"These samples are not of one species: {said}. A comparison reads the same modules for everyone in it."
