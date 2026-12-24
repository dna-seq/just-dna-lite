"""What the sample form offers for species and assembly, from the one vocabulary (`just_dna_pipelines.species`).

**An assembly is declared only when a person chose it.** Picking a species used to fill in that species' first
assembly (dog: ROS_Cfam_1.0), and normalization takes the saved assembly as the person's word where the file
cannot tell (`species_assemblies.decide_build`, `declared`): a CanFam3.1 dog file without contig lengths was
normalized on ROS_Cfam_1.0 and recorded as declared. So for every species but human the form's assembly starts
at `NOT_STATED`, which is saved as nothing. Human keeps GRCh38, the upload's default, which normalization does
not read as a statement (a human file's build comes from the file).

No Reflex import here, so tests and compute workers load it cheaply.
"""

from __future__ import annotations

from just_dna_pipelines.species import DEFAULT_ASSEMBLY, HUMAN_ID, SPECIES, resolve_species

#: The form's last species choice (`species.resolve_species` reads it as `other`).
OTHER = "Other"

#: The assembly choice that states nothing; never saved (`stated_reference_genome`).
NOT_STATED = "Not stated (read from the file)"


def species_options() -> list[str]:
    """Every species of the vocabulary by its scientific name, human first, then the form's "Other"."""
    return [*(found.scientific_name for found in SPECIES), OTHER]


def reference_genome_options(species: str | None) -> list[str]:
    """The assemblies offered for a species: the vocabulary's own (for a species with an assembly table these
    are the table's, `species_assemblies.vocabulary_gaps` holds them equal), after `NOT_STATED` for every
    species but human. A species the vocabulary does not know is offered `NOT_STATED` alone."""
    found = resolve_species(species).species
    if found is None:
        return [NOT_STATED]
    if found.id == HUMAN_ID:
        return list(found.assemblies)
    return [NOT_STATED, *found.assemblies]


def default_reference_genome(species: str | None) -> str:
    """What the assembly becomes when the species is picked: GRCh38 for human, nothing (`""`) for any other."""
    found = resolve_species(species).species
    return DEFAULT_ASSEMBLY if found is not None and found.id == HUMAN_ID else ""


def stated_reference_genome(choice: str | None) -> str:
    """The assembly to save for a choice in the form: `""` for `NOT_STATED` (and for nothing)."""
    return "" if not choice or choice == NOT_STATED else choice


def shown_reference_genome(species: str | None, saved: str | None) -> str:
    """The option to show as chosen. A human sample shows its saved build as before (GRCh38 when none). Any
    other shows the saved assembly only when it is one offered for the species, else `NOT_STATED`: a dog saved
    with the upload form's GRCh38 states no dog assembly."""
    found = resolve_species(species).species
    if found is not None and found.id == HUMAN_ID:
        return saved or DEFAULT_ASSEMBLY
    return saved if saved and saved in reference_genome_options(species) else NOT_STATED
