"""A module's species and build, read through the format's own `module_species` (format 0.14), and the match
of a module to a sample by species **and** assembly.

The dog module under ``fixtures/species/canine_coat`` is a spec directory compiled at test time by the installed
compiler, so discovery reads the bytes a store would serve. FGF5 C95F (rs851828354, long hair) is real; the rows
on chromosome 38 and X are invented. A manifest the 0.14 preview compiler cannot write yet (it stamps itself
0.13.0) is made by editing the compiled one: its `compiler_version`, its `species`, its `genome_build`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

import polars as pl
import pytest

from phenotype_fixtures import probe_local

from just_dna_compiler.compiler import compile_module
from just_dna_format.manifest import ModuleManifest, species_from_fields
from just_dna_format.spelling import ASSEMBLIES
from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import hf_modules
from just_dna_pipelines.annotation.builds import ParquetBuild, module_assembly_refusal
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.species_assemblies import analysis_build

SPECS = Path(__file__).parent / "fixtures"
DOG_SPEC = SPECS / "species" / "canine_coat"
HUMAN_SPEC = SPECS / "meta" / "pleiotropy_tradeoff"
DOG = "canis_lupus_familiaris"
HUMAN = species_vocab.HUMAN_ID
A_0_14_COMPILER = "just-dna-compiler 0.14.0"
A_0_13_COMPILER = "just-dna-compiler 0.13.1"


def _compiled(spec: Path, out: Path) -> Path:
    out.mkdir(parents=True)
    result = compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)
    assert result.success, result.errors
    return out


@pytest.fixture(scope="module")
def dog_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _compiled(DOG_SPEC, tmp_path_factory.mktemp("dog") / "canine_coat")


@pytest.fixture(scope="module")
def human_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _compiled(HUMAN_SPEC, tmp_path_factory.mktemp("human") / "pleiotropy_tradeoff")


def restated(compiled: Path, into: Path, *, species: Optional[int], genome_build: str,
             compiler_version: Optional[str] = None) -> ModuleInfo:
    """Discovery's reading of *compiled* with its manifest's species, build and compiler stamp rewritten."""
    shutil.copytree(compiled, into)
    manifest = json.loads((into / "manifest.json").read_text(encoding="utf-8"))
    manifest.pop("species", None)
    manifest.pop("species_name", None)
    if species is not None:
        manifest["species"] = species
    manifest["genome_build"] = genome_build
    if compiler_version is not None:
        manifest["compilation"]["compiler_version"] = compiler_version
    (into / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    ModuleManifest.model_validate(manifest)  # still a manifest the format reads, or the probe would fall back
    return probe_local(into)


def stated(info: ModuleInfo) -> tuple[str, str, str]:
    return info.species, info.assembly, info.species_source


def known(monkeypatch: pytest.MonkeyPatch, *infos: ModuleInfo) -> list[str]:
    for info in infos:
        monkeypatch.setitem(hf_modules.MODULE_INFOS, info.name, info)
    return [info.name for info in infos]


def test_discovery_reads_a_dog_module_s_species_and_build_as_stated_and_a_person_s_file_is_refused(
        dog_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = json.loads((dog_dir / "manifest.json").read_text(encoding="utf-8"))
    assert (manifest["species"], manifest["genome_build"]) == (9615, "ROS_Cfam_1.0")
    info = probe_local(dog_dir)
    assert stated(info) == (DOG, "ROS_Cfam_1.0", "stated")
    # Its chromosomes are the build's: 38 is a dog chromosome no human build has.
    chroms = set(pl.read_parquet(dog_dir / "weights.parquet")["chrom"].unique())
    assert chroms == {"32", "38", "X"} and chroms <= ASSEMBLIES["ROS_Cfam_1.0"].contigs
    assert "38" not in ASSEMBLIES["GRCh38"].contigs

    names = known(monkeypatch, info)
    refused = hf_modules.species_refusal("Homo sapiens", names)
    assert "human (Homo sapiens)" in refused and "canine_coat is for dog (Canis lupus familiaris)" in refused
    assert hf_modules.species_refusal(None, names) == refused    # no species given reads as human
    with pytest.raises(hf_modules.SpeciesMismatchError, match="is for dog"):
        hf_modules.require_modules_fit("human", names)


@pytest.mark.parametrize("build", ["mRatBN7.2", "GRCz11", "made-up-build"])
def test_a_0_14_module_that_states_no_species_on_a_build_the_format_does_not_know_fits_no_sample(
        dog_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build: str) -> None:
    assert build not in ASSEMBLIES
    info = restated(dog_dir, tmp_path / "unknown", species=None, genome_build=build,
                    compiler_version=A_0_14_COMPILER)
    assert stated(info) == ("", build, "unknown")
    names = known(monkeypatch, info)
    samples = [None, "", "Other", "unicorn", *(s.scientific_name for s in species_vocab.SPECIES)]
    refusals = {text: hf_modules.species_refusal(text, names) for text in samples}
    assert all(refusals.values()), refusals
    # Never said to be human, and named as unknown where the sample's own species can be analysed.
    assert "a species its manifest does not state" in refusals["Homo sapiens"]
    assert f"{info.name} is for human" not in "".join(refusals.values())
    for found in species_vocab.SPECIES:
        for assembly in (build, *found.assemblies):
            assert not species_vocab.requirement_fits(info.requirement, found.id, assembly)
    # `modules.yaml` cannot make it a species: the manifest is from 0.14 and says nothing.
    again = species_vocab.module_requirement(
        ModuleManifest.model_validate_json((tmp_path / "unknown" / "manifest.json").read_text(encoding="utf-8")),
        {"species": "rat", "assembly": build})
    assert (again.species, again.source) == ("", "unknown")


@pytest.mark.parametrize("stamp", ["0.14.0+local", "just-dna-compiler 0.14.0+local", "a build of my own"])
def test_a_compiler_stamp_the_format_cannot_parse_reads_by_the_build_and_discovery_goes_on(
        dog_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stamp: str) -> None:
    """Format 0.14 raised on such a stamp when no species is stated; since 0.15 the species is the build's
    (upstream RM696), and a build the format does not know stays unknown, never human."""
    assert species_from_fields(species=None, genome_build="ROS_Cfam_1.0", compiler_version=stamp).species == 9615
    info = restated(dog_dir, tmp_path / "own_build", species=None, genome_build="ROS_Cfam_1.0",
                    compiler_version=stamp)
    assert stated(info) == (DOG, "ROS_Cfam_1.0", "genome_build")
    names = known(monkeypatch, info)
    assert "own_build is for dog" in hf_modules.species_refusal("Homo sapiens", names)
    person = restated(dog_dir, tmp_path / "own_build_person", species=None, genome_build="GRCh38",
                      compiler_version=stamp)
    assert stated(person) == (HUMAN, "GRCh38", "genome_build")
    other = restated(dog_dir, tmp_path / "own_build_other", species=None, genome_build="NoSuchBuild_1",
                     compiler_version=stamp)
    assert stated(other) == ("", "NoSuchBuild_1", "unknown")
    names = known(monkeypatch, other)
    assert all(hf_modules.species_refusal(text, names) for text in (None, "Homo sapiens", "Canis lupus familiaris"))
    # A stated species never depends on the stamp.
    told = restated(dog_dir, tmp_path / "own_build_stated", species=9615, genome_build="ROS_Cfam_1.0",
                    compiler_version=stamp)
    assert stated(told) == (DOG, "ROS_Cfam_1.0", "stated")


def test_a_0_14_module_that_states_no_species_takes_the_species_of_its_build(dog_dir: Path, tmp_path: Path) -> None:
    info = restated(dog_dir, tmp_path / "by_build", species=None, genome_build="CanFam3.1",
                    compiler_version=A_0_14_COMPILER)
    assert stated(info) == (DOG, "CanFam3.1", "genome_build")


def test_an_unstated_dog_module_from_before_0_14_reads_as_human_and_its_build_still_keeps_it_off_a_person(
        dog_dir: Path, tmp_path: Path) -> None:
    """A module a compiler before 0.14 stamped, leaving the species out, reads as `pre_0_14_default`, human: the
    species check alone would run it on a person's file. Its build leaves it out of that run."""
    info = restated(dog_dir, tmp_path / "unstated", species=None, genome_build="ROS_Cfam_1.0",
                    compiler_version=A_0_13_COMPILER)
    assert stated(info) == (HUMAN, "ROS_Cfam_1.0", "pre_0_14_default")
    left_out = module_assembly_refusal("Homo sapiens", None, info.requirement.assembly)
    assert "positions are on ROS_Cfam_1.0" in left_out and "analysed on GRCh38" in left_out
    # The same module as the 0.14 release compiles it: the species of its build, with no word from the author.
    as_released = restated(dog_dir, tmp_path / "released", species=None, genome_build="ROS_Cfam_1.0")
    assert stated(as_released) == (DOG, "ROS_Cfam_1.0", "genome_build")
    # `modules.yaml` may still state the species of a module from before 0.14, with its own assembly.
    manifest = ModuleManifest.model_validate_json((tmp_path / "unstated" / "manifest.json").read_text(encoding="utf-8"))
    configured = species_vocab.module_requirement(manifest, {"species": "dog", "assembly": "ROS_Cfam_1.0"})
    assert configured.model_dump() == {"species": DOG, "assembly": "ROS_Cfam_1.0", "source": "config"}


@pytest.mark.parametrize(("build", "ours", "fits_a_person"), [
    ("GRCh38", "GRCh38", True),
    ("GRCh37", "GRCh37", False),
    ("T2T-CHM13", "T2T-CHM13v2.0", False),
    ("T2T-CHM13v2.0", "T2T-CHM13v2.0", False),
])
def test_a_human_module_is_matched_to_a_person_only_when_its_positions_are_on_grch38(
        human_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build: str, ours: str,
        fits_a_person: bool) -> None:
    """A person's sample is always analysed on GRCh38 (a GRCh37 file is lifted at normalization), so a module
    written on GRCh37 or T2T would be joined by position on the wrong reference. It is left out of the run, one
    module at a time (`builds.module_assembly_refusal`); the run itself is refused for species only."""
    as_compiled = probe_local(human_dir)
    # The fixture states `genome_build: GRCh38` and no species, and the 0.14 compiler stamps it: human by its build.
    assert stated(as_compiled) == (HUMAN, "GRCh38", "genome_build")
    info = restated(human_dir, tmp_path / "rebuilt", species=9606, genome_build=build)
    assert stated(info) == (HUMAN, ours, "stated")
    names = known(monkeypatch, info)
    lifted = ParquetBuild(assembly_label="GRCh38", lifted_from="GRCh37")
    for sample in ("Homo sapiens", None):
        assert hf_modules.species_refusal(sample, names) == ""            # the species fits; the run starts
        for parquet in (None, ParquetBuild(assembly_label="GRCh38"), lifted):
            left_out = module_assembly_refusal(sample, parquet, info.requirement.assembly)
            assert (left_out == "") is fits_a_person, left_out
            if not fits_a_person:
                assert f"positions are on {ours}" in left_out and "analysed on GRCh38" in left_out
    # A dog's file is refused for the species, whatever the build.
    assert "is for human" in hf_modules.species_refusal("Canis lupus familiaris", names)


def test_a_dog_module_fits_a_dog_only_on_the_build_its_file_is_analysed_on(dog_dir: Path) -> None:
    requirement = probe_local(dog_dir).requirement
    fits = species_vocab.requirement_fits
    assert fits(requirement, DOG, "ROS_Cfam_1.0")
    assert not fits(requirement, DOG, "CanFam3.1") and not fits(requirement, DOG, "")
    assert not fits(requirement, HUMAN, "ROS_Cfam_1.0") and not fits(requirement, None, "ROS_Cfam_1.0")
    # The one build a dog is analysed on is the module's own, and the engine's rule agrees on it.
    assert analysis_build(DOG) == "ROS_Cfam_1.0"
    on_its_build = ParquetBuild(assembly_label=analysis_build(DOG), species=DOG)
    assert module_assembly_refusal("Canis lupus familiaris", on_its_build, requirement.assembly) == ""
    other = module_assembly_refusal("Canis lupus familiaris", ParquetBuild(assembly_label="CanFam3.1", species=DOG),
                                    requirement.assembly)
    assert "ROS_Cfam_1.0" in other and "CanFam3.1" in other
    # The species check alone never refuses a dog module on a dog for its build.
    assert species_vocab.annotation_refusal("dog", {"canine_coat": requirement}) in (
        "", species_vocab.no_modules_refusal("dog"))


def test_every_build_the_format_knows_is_one_of_ours_under_one_spelling() -> None:
    """The format's table and this vocabulary name the same assemblies for the species both know; the one
    spelling that differs (T2T) goes through `our_assembly`."""
    by_taxon = {s.taxon_id: s for s in species_vocab.SPECIES}
    theirs: dict[int, set[str]] = {}
    for name, assembly in ASSEMBLIES.items():
        theirs.setdefault(assembly.taxon, set()).add(species_vocab.our_assembly(name))
    assert set(theirs) <= set(by_taxon)
    assert {taxon: set(by_taxon[taxon].assemblies) for taxon in theirs} == theirs
    assert species_vocab.our_assembly("T2T-CHM13") == species_vocab.our_assembly("T2T-CHM13v2.0") == "T2T-CHM13v2.0"
    assert {"T2T-CHM13", "T2T-CHM13v2.0"} <= set(ASSEMBLIES)           # the release knows both spellings (RM679)
    # What we list and the format does not (the preview's item 5): a module there can state its species, never a build.
    assert {by_taxon[t].common_name for t in set(by_taxon) - set(theirs)} == {"rat", "zebrafish"}


def test_the_spellings_of_one_build_come_from_the_format_s_same_as() -> None:
    """Format 0.14 row 14 (RM679): the pairs `our_assembly` folds are the format's `same_as` pairs, none written here
    by hand; each folds to the spelling this vocabulary lists."""
    ours = {name for s in species_vocab.SPECIES for name in s.assemblies}
    pairs = [{name, a.same_as} for name, a in ASSEMBLIES.items() if a.same_as is not None]
    assert pairs, "the format names no assembly as the same as another"
    folded = {name for pair in pairs for name in pair}
    assert set(species_vocab._ASSEMBLY_SPELLINGS) <= folded
    for pair in pairs:
        listed = pair & ours
        assert len(listed) == 1
        assert {species_vocab.our_assembly(name) for name in pair} == listed
