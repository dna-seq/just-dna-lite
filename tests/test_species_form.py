"""The sample form's species and assembly: an assembly is declared only when a person chose it.

Picking a species used to fill in that species' first assembly (dog: ROS_Cfam_1.0). Normalization takes the
saved assembly as the person's word where the file cannot tell, so a CanFam3.1 dog file without contig lengths
was normalized on ROS_Cfam_1.0 and recorded "declared in the sample's details" (the review of the sample side,
2026-12-24). The lists the form offers come from the one vocabulary now, which the assembly table is held to.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from dagster import MetadataValue

from just_dna_pipelines.annotation import species_assemblies
from just_dna_pipelines.annotation.builds import UnsupportedBuildError
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters
from just_dna_pipelines.species import SPECIES
from webui.dagster_reads import file_info_from_metadata
from webui.state import UploadState

HUMAN = "Homo sapiens"
DOG = "Canis lupus familiaris"
NOT_HUMAN = [s.scientific_name for s in SPECIES if s.scientific_name != HUMAN]
FILE = "rex.vcf"


def _selected(species: str, reference_genome: str) -> UploadState:
    state = UploadState()
    state.files = [FILE]
    state.selected_file = FILE
    state.file_metadata = {FILE: {"filename": FILE, "species": species, "reference_genome": reference_genome}}
    return state


@pytest.mark.parametrize("species", [*NOT_HUMAN, "Other"])
def test_picking_a_species_other_than_human_states_no_assembly(species: str) -> None:
    state = _selected(HUMAN, "GRCh38")
    UploadState.event_handlers["update_file_species"].fn(state, species)
    assert state.file_metadata[FILE]["species"] == species
    assert state.file_metadata[FILE]["reference_genome"] == ""
    # What is saved for the sample carries no assembly at all.
    assert "reference_genome" not in state._build_dagster_metadata(state.file_metadata[FILE])
    # The new-sample form too.
    UploadState.event_handlers["set_new_sample_species"].fn(state, species)
    assert state.new_sample_reference_genome == ""


def test_picking_human_keeps_the_uploads_default_and_a_chosen_assembly_is_saved() -> None:
    state = _selected(DOG, "")
    UploadState.event_handlers["update_file_species"].fn(state, HUMAN)
    assert state.file_metadata[FILE]["reference_genome"] == "GRCh38"
    UploadState.event_handlers["update_file_species"].fn(state, DOG)
    UploadState.event_handlers["update_file_reference_genome"].fn(state, "CanFam3.1")
    assert state.file_metadata[FILE]["reference_genome"] == "CanFam3.1"
    assert state._build_dagster_metadata(state.file_metadata[FILE])["reference_genome"].value == "CanFam3.1"
    # Choosing "not stated" again takes the statement back.
    not_stated = state.available_reference_genomes[0]
    UploadState.event_handlers["update_file_reference_genome"].fn(state, not_stated)
    assert state.file_metadata[FILE]["reference_genome"] == ""
    assert state.current_reference_genome == not_stated


def test_the_form_offers_the_vocabularys_species_and_each_ones_own_assemblies() -> None:
    state = _selected(HUMAN, "GRCh38")
    assert state.species_options == [*(s.scientific_name for s in SPECIES), "Other"]
    assert {"Bos taurus", "Equus caballus"} <= set(state.species_options)
    assert state.available_reference_genomes[0] == "GRCh38"                  # human: no "not stated" choice
    for found in SPECIES:
        if found.scientific_name == HUMAN:
            continue
        state.file_metadata = {FILE: {"species": found.scientific_name, "reference_genome": ""}}
        offered = state.available_reference_genomes
        assert offered[1:] == found.assemblies and offered[0].startswith("Not stated")
        # For a species normalization names the build of, those are the table's assemblies, no more, no fewer.
        if species_assemblies.has_table(found.id):
            assert set(offered[1:]) == set(species_assemblies.known_builds(found.id))
    state.file_metadata = {FILE: {"species": "Felis catus", "reference_genome": ""}}
    assert "F.catus_Fca126_mat1.0" in state.available_reference_genomes
    assert "Felis_catus_8.0" not in state.available_reference_genomes
    state.file_metadata = {FILE: {"species": DOG, "reference_genome": "GRCh38"}}
    assert "UU_Cfam_GSD_1.0" in state.available_reference_genomes
    assert state.current_reference_genome.startswith("Not stated")          # GRCh38 is no dog assembly


def test_a_dog_file_that_cannot_tell_its_assembly_is_refused_after_the_species_is_picked(tmp_path: Path) -> None:
    """The fault end to end: pick dog in the form, save, normalize a CanFam3.1 file whose header has no lengths."""
    state = _selected(HUMAN, "GRCh38")
    UploadState.event_handlers["update_file_species"].fn(state, DOG)
    saved = state.file_metadata[FILE]
    vcf = tmp_path / FILE
    vcf.write_text(
        "##fileformat=VCFv4.2\n##contig=<ID=chr1>\n##contig=<ID=chr2>\n"
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tREX\n"
        "chr1\t1000\t.\tA\tG\t50\tPASS\t.\tGT\t0/1\n",
        encoding="utf-8",
    )
    with pytest.raises(UnsupportedBuildError, match="state the file's assembly"):
        normalize_vcf(vcf, QualityFilters(), tmp_path / "out", run_tag="t", species=saved["species"],
                      stated_build=saved["reference_genome"] or None)
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()


def test_a_save_of_the_form_keeps_the_family_labels_it_does_not_edit() -> None:
    """The review: the form built its record from the fields it knows, so a save erased the family labels set
    through the HTTP API (the newest record is the one every reader takes). They pass through, as `vcf_sample`
    does: read from the record into the file's info, written back from it."""
    family = {"family_id": "Smiths", "family_role": "child", "family_note": "the younger one",
              "father": "alice/dad", "mother": "alice/mum"}
    stored = {"filename": MetadataValue.text(FILE), "species": MetadataValue.text(HUMAN),
              **{key: MetadataValue.text(value) for key, value in family.items()}}
    file_info = file_info_from_metadata(stored)
    assert {key: file_info[key] for key in family} == family
    state = _selected(HUMAN, "GRCh38")
    state.file_metadata = {FILE: {**file_info, "tissue": "Saliva"}}                 # the form changes a field
    saved = state._build_dagster_metadata(state.file_metadata[FILE])
    assert {key: saved[key].value for key in family} == family and saved["tissue"].value == "Saliva"
    assert {key: file_info_from_metadata(saved)[key] for key in family} == family   # and the next load reads them
    # A sample never labelled gets no empty family keys written.
    assert not set(family) & set(state._build_dagster_metadata({"filename": FILE}))
