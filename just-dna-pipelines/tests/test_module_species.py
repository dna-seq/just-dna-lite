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
from just_dna_format.manifest import ModuleManifest
from just_dna_format.spelling import ASSEMBLIES
from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import hf_modules
from just_dna_pipelines.annotation.hf_modules import ModuleInfo

SPECS = Path(__file__).parent / "fixtures"
DOG_SPEC = SPECS / "species" / "canine_coat"
HUMAN_SPEC = SPECS / "meta" / "pleiotropy_tradeoff"
DOG = "canis_lupus_familiaris"
HUMAN = species_vocab.HUMAN_ID
A_0_14_COMPILER = "just-dna-compiler 0.14.0"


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
    refusals = {text: hf_modules.species_refusal(text, names, build) for text in samples}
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


def test_a_0_14_module_that_states_no_species_takes_the_species_of_its_build(dog_dir: Path, tmp_path: Path) -> None:
    info = restated(dog_dir, tmp_path / "by_build", species=None, genome_build="CanFam3.1",
                    compiler_version=A_0_14_COMPILER)
    assert stated(info) == (DOG, "CanFam3.1", "genome_build")


def test_an_unstated_dog_module_from_before_0_14_reads_as_human_and_its_build_still_keeps_it_off_a_person(
        dog_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The preview's own warning: its compiler stamps itself 0.13.0, so a dog module that leaves the species out
    reads as `pre_0_14_default`, human. The species check alone would run it on a person's file."""
    info = restated(dog_dir, tmp_path / "unstated", species=None, genome_build="ROS_Cfam_1.0")
    assert stated(info) == (HUMAN, "ROS_Cfam_1.0", "pre_0_14_default")
    refused = hf_modules.species_refusal("Homo sapiens", known(monkeypatch, info))
    assert "analysed on the GRCh38 reference" in refused and f"{info.name} is on ROS_Cfam_1.0" in refused
    # `modules.yaml` may still state the species of a module from before 0.14, with its own assembly.
    manifest = ModuleManifest.model_validate_json((tmp_path / "unstated" / "manifest.json").read_text(encoding="utf-8"))
    configured = species_vocab.module_requirement(manifest, {"species": "dog", "assembly": "ROS_Cfam_1.0"})
    assert configured.model_dump() == {"species": DOG, "assembly": "ROS_Cfam_1.0", "source": "config"}


@pytest.mark.parametrize(("build", "ours", "fits_a_person"), [
    ("GRCh38", "GRCh38", True),
    ("GRCh37", "GRCh37", False),
    ("T2T-CHM13", "T2T-CHM13v2.0", False),
])
def test_a_human_module_runs_on_a_person_only_when_its_positions_are_on_grch38(
        human_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build: str, ours: str,
        fits_a_person: bool) -> None:
    """A person's sample is always analysed on GRCh38 (a GRCh37 file is lifted at normalization), so a module
    written on GRCh37 or T2T would be joined by position on the wrong reference."""
    as_compiled = probe_local(human_dir)
    # The fixture states `genome_build: GRCh38` and no species, as the production modules do.
    assert stated(as_compiled) == (HUMAN, "GRCh38", "pre_0_14_default")
    info = restated(human_dir, tmp_path / "rebuilt", species=9606, genome_build=build)
    assert stated(info) == (HUMAN, ours, "stated")
    names = known(monkeypatch, info)
    for sample in ("Homo sapiens", None):
        refused = hf_modules.species_refusal(sample, names)
        assert (refused == "") is fits_a_person, refused
        if not fits_a_person:
            assert "GRCh38" in refused and f"is on {ours}" in refused
    assert (hf_modules.species_refusal("Homo sapiens", [*names, *known(monkeypatch, as_compiled)]) == "") is fits_a_person
    # The same module on a sample said to be analysed on the module's own build: the two agree, in either spelling.
    for spelling in (build, ours):
        assert hf_modules.species_refusal("Homo sapiens", names, spelling) == ""
    # A dog's file is refused for the species, whatever the build.
    assert "is for human" in hf_modules.species_refusal("Canis lupus familiaris", names, ours)


def test_a_dog_module_fits_a_dog_only_on_its_own_build(dog_dir: Path) -> None:
    requirement = probe_local(dog_dir).requirement
    fits = species_vocab.requirement_fits
    assert fits(requirement, DOG, "ROS_Cfam_1.0")
    assert not fits(requirement, DOG, "CanFam3.1") and not fits(requirement, DOG, "")
    assert not fits(requirement, HUMAN, "ROS_Cfam_1.0") and not fits(requirement, None, "ROS_Cfam_1.0")
    # No dog sample is analysed yet, so the app names no assembly for one, and the run is refused before the match.
    assert species_vocab.analysis_assembly("dog") == "" and species_vocab.analysis_assembly(None) == "GRCh38"
    assert "No modules exist yet for dog" in species_vocab.annotation_refusal("dog", {"canine_coat": requirement})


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
    assert "T2T-CHM13" in ASSEMBLIES and "T2T-CHM13v2.0" not in ASSEMBLIES
    # What we list and the format does not (the preview's item 5): a module there can state its species, never a build.
    assert {by_taxon[t].common_name for t in set(by_taxon) - set(theirs)} == {"rat", "zebrafish"}
