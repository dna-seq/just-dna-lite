"""A sample of another species, from its file to its report: normalized on its own assembly, annotated with a
module of its species, and every human-only step left out with its reason.

The files are synthetic (`species_fixtures`: real chromosome lengths, seeded calls; no animal's genome). No
species but human has modules today, so the engine and report tests turn the dog's `annotation_modules`
capability on for themselves (`dog_has_modules`); what they show is that turning it on in `species.SPECIES`
is then safe. This file imports nothing the change added, so each test runs against the code before it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import NamedTuple

import polars as pl
import pytest
from dagster import AssetKey, AssetMaterialization, DagsterInstance

from just_dna_pipelines.runtime import load_env

load_env()

from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import hf_logic, hf_modules, logic, report_logic, restoration
from just_dna_pipelines.annotation.annotation_runner import normalized_parquet_is_current
from just_dna_pipelines.annotation.builds import ParquetBuild, UnsupportedBuildError, build_refusal
from just_dna_pipelines.annotation.configs import AnnotationConfig, HfModuleAnnotationConfig
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation.restoration import EVIDENCE_COLUMN, EVIDENCE_RESTORED, VCF_FACET_NAME, CallsetScope
from just_dna_pipelines.module_config import QualityFilters
from species_fixtures import (
    CANFAM3_1,
    CAT_CALL_CHROMS,
    DOG_CALL_CHROMS,
    FELIS_CATUS_9_0,
    Call,
    synthetic_calls,
    write_module,
    write_vcf,
)

DOG = "canis_lupus_familiaris"
DOG_TEXT = "Canis lupus familiaris"
USER = "kennel"
MODULE = "dog_coat"
FILTERS = QualityFilters(pass_filters=["PASS", "."], min_depth=10)

# GRCh38's first three chromosomes (just-vcf's own table has them; three are enough for it to name the build).
GRCH38_HEAD = {"1": 248956422, "2": 242193529, "3": 198295559}


class Sample(NamedTuple):
    instance: DagsterInstance
    partition: str
    parquet: Path
    calls: list[Call]


def _save_details(instance: DagsterInstance, partition: str, **details: str) -> None:
    """Save a sample's details as both UIs do: a `user_vcf_source` materialization carrying them."""
    instance.report_runless_asset_event(
        AssetMaterialization(asset_key="user_vcf_source", partition=partition, metadata=details)
    )


def _normalize_through_the_job(root: Path, sample: str, vcf_writer, **details: str) -> Sample:
    """Run `normalize_vcf_job` on a VCF `vcf_writer(path)` writes, for a sample whose saved details are `details`.

    The run config gives the VCF's path alone, as every caller's does: what the asset knows of the species it
    reads from the sample's saved details.
    """
    partition = f"{USER}/{sample}"
    vcf = root / "input" / USER / f"{sample}.vcf"
    calls = vcf_writer(vcf)
    instance = DagsterInstance.ephemeral()
    job = defs.resolve_job_def("normalize_vcf_job")
    instance.add_dynamic_partitions(job.partitions_def.name, [partition])
    if details:
        _save_details(instance, partition, **details)
    job.execute_in_process(
        run_config={"ops": {"user_vcf_normalized": {"config": {"vcf_path": str(vcf), "user_name": USER, "sample_name": sample}}}},
        instance=instance,
        partition_key=partition,
    )
    return Sample(instance, partition, root / "output" / partition / "user_vcf_normalized.parquet", calls)


def _dog_vcf(naming: str):
    def write(path: Path) -> list[Call]:
        calls = synthetic_calls(CANFAM3_1, DOG_CALL_CHROMS)
        write_vcf(path, CANFAM3_1, calls, naming)
        return calls
    return write


def _reasons(raised: BaseException) -> str:
    """Every message down an exception's cause chain: Dagster wraps what the asset raised."""
    said, seen = [], raised
    while seen is not None:
        said.append(str(seen))
        seen = seen.__cause__
    return " | ".join(said)


@pytest.fixture(scope="module")
def roots(tmp_path_factory: pytest.TempPathFactory):
    """One output tree for the module's samples, with the environment pointing at it for its whole run."""
    root = tmp_path_factory.mktemp("other_species")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("JUST_DNA_PIPELINES_OUTPUT_DIR", str(root / "output"))
        patch.setenv("JUST_DNA_PIPELINES_INPUT_DIR", str(root / "input"))
        yield root


@pytest.fixture(scope="module")
def dog(roots: Path) -> Sample:
    """A dog's file with UCSC's chromosome names, saved as a dog, normalized by the job."""
    return _normalize_through_the_job(roots, "rex", _dog_vcf("ucsc"), species=DOG_TEXT)


@pytest.fixture
def dog_has_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dog with `annotation_modules` on and nothing else: what one line in `species.SPECIES` would do."""
    found = species_vocab.SPECIES_BY_ID[DOG]
    turned_on = found.model_copy(update={"capabilities": species_vocab.SpeciesCapabilities(annotation_modules=True)})
    monkeypatch.setitem(species_vocab.SPECIES_BY_ID, DOG, turned_on)


def _facet(parquet: Path) -> dict:
    return json.loads(parquet.with_name(VCF_FACET_NAME).read_text(encoding="utf-8"))


# --- the file to the normalized parquet -------------------------------------------------------------------


def test_a_dogs_file_is_normalized_on_its_own_assembly_with_every_chromosome_named_bare(dog: Sample) -> None:
    facet = _facet(dog.parquet)
    assert facet["assembly_label"] == "CanFam3.1"
    assert (facet["species"], facet["assembly_label_basis"], facet["assembly_label_by"]) == (DOG, "inferred", "just-dna-lite")
    assert "lifted_from" not in facet
    rows = pl.read_parquet(dog.parquet)
    # Every call arrives, on the chromosome it was written on: `chr23` to `chr26` and `chr38` beside `1` and `5`.
    got = {(r["chrom"], r["start"], r["ref"], r["alt"], tuple(r["genotype"])) for r in rows.iter_rows(named=True)}
    assert got == {(c.chrom, c.pos, c.ref, c.alt, tuple(c.genotype)) for c in dog.calls}
    assert set(rows["chrom"].unique()) == set(DOG_CALL_CHROMS)
    assert facet["contigs_renamed"] == {f"chr{n}": n for n in ("23", "24", "25", "26", "38")}


def test_a_dogs_file_named_by_bare_numbers_keeps_chromosomes_23_to_26_apart_from_x_and_the_mitochondrion(roots: Path) -> None:
    """just-vcf reads a bare `23` as PLINK's X: the file's chromosome 23 and its X came out as one chromosome.
    The file is read again from a copy that names the four apart, and the copy is gone afterwards."""
    sample = _normalize_through_the_job(roots, "ensembl_named", _dog_vcf("ensembl"), species=DOG_TEXT)
    rows = pl.read_parquet(sample.parquet)
    got = {(r["chrom"], r["start"], r["ref"], r["alt"], tuple(r["genotype"])) for r in rows.iter_rows(named=True)}
    assert got == {(c.chrom, c.pos, c.ref, c.alt, tuple(c.genotype)) for c in sample.calls}
    per_chrom = dict(rows.group_by("chrom").len().iter_rows())
    assert per_chrom == {chrom: sum(c.chrom == chrom for c in sample.calls) for chrom in DOG_CALL_CHROMS}
    facet = _facet(sample.parquet)
    assert facet["contigs_rewritten_before_reading"] == {n: f"chr{n}" for n in ("23", "24", "25", "26")}
    assert (facet["assembly_label"], facet["assembly_known_from"]) == ("CanFam3.1", "contig_lengths")
    assert [f.name for f in sample.parquet.parent.iterdir() if f.name.startswith(".contigs")] == []


def test_a_file_with_no_lengths_and_bare_names_is_read_on_the_declared_assembly_and_says_declared(roots: Path) -> None:
    """The shape of the one real cow file at hand: contigs `1` to `29` and `X`, no length in the header, a
    reference called `genome.fa`. Only the sample's details can name its assembly."""
    cow = {**{str(n): 60_000_000 for n in range(1, 30)}, "X": 60_000_000}
    chroms = ("1", "23", "26", "29", "X")

    def write(path: Path) -> list[Call]:
        calls = synthetic_calls(cow, chroms, per_chrom=20)
        write_vcf(path, cow, calls, "ensembl", contig_lengths=False,
                  extra_header=("##reference=file:///run/inputs/genome.fa",))
        return calls

    sample = _normalize_through_the_job(roots, "declared_cow", write, species="Bos taurus", reference_genome="ARS-UCD1.2")
    facet = _facet(sample.parquet)
    assert (facet["assembly_label"], facet["assembly_known_from"]) == ("ARS-UCD1.2", "declared")
    assert "declared" in facet["assembly_known_from_words"] and "not detected" in facet["assembly_known_from_words"]
    assert set(pl.read_parquet(sample.parquet)["chrom"].unique()) == set(chroms)
    recorded = sample.instance.fetch_materializations(AssetKey("user_vcf_normalized"), limit=1).records[0].asset_materialization
    assert (recorded.metadata["assembly"].value, recorded.metadata["assembly_known_from"].value) == ("ARS-UCD1.2", "declared")
    # The same file with no assembly declared, or the upload form's default, is refused.
    for stated in (None, "GRCh38"):
        with pytest.raises(UnsupportedBuildError, match="state the file's assembly"):
            normalize_vcf(roots / "input" / USER / "declared_cow.vcf", FILTERS, roots / "refused" / str(stated),
                          run_tag="t", species="cow", stated_build=stated)


@pytest.mark.parametrize("details", [{}, {"species": "Homo sapiens"}], ids=["no-species", "saved-as-human"])
def test_a_dogs_file_saved_without_a_species_is_refused_not_read_as_grch38(roots: Path, details: dict) -> None:
    sample = f"unlabelled_{len(details)}"
    with pytest.raises(Exception) as raised:
        _normalize_through_the_job(roots, sample, _dog_vcf("ucsc"), **details)
    said = _reasons(raised.value)
    assert "CanFam3.1" in said and "dog (Canis lupus familiaris)" in said
    assert not (roots / "output" / USER / sample / "user_vcf_normalized.parquet").exists()


def test_a_parquet_read_as_one_species_is_stale_once_the_sample_is_another(dog: Sample) -> None:
    assert normalized_parquet_is_current(dog.instance, dog.partition, dog.parquet)
    _save_details(dog.instance, dog.partition, species="Felis catus")
    assert not normalized_parquet_is_current(dog.instance, dog.partition, dog.parquet)
    _save_details(dog.instance, dog.partition, species="Homo sapiens")
    assert not normalized_parquet_is_current(dog.instance, dog.partition, dog.parquet)
    _save_details(dog.instance, dog.partition, species="dog")            # another spelling of the same species
    assert normalized_parquet_is_current(dog.instance, dog.partition, dog.parquet)


def test_a_cats_lettered_chromosomes_are_kept_and_named_bare(tmp_path: Path) -> None:
    calls = synthetic_calls(FELIS_CATUS_9_0, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FELIS_CATUS_9_0, calls)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="cat")
    assert (result.facet["assembly_label"], result.facet["species"]) == ("Felis_catus_9.0", "felis_catus")
    rows = pl.read_parquet(result.output_path)
    assert set(rows["chrom"].unique()) == set(CAT_CALL_CHROMS)
    assert rows.height == len(calls)


def _refseq(first: int, version: int, chroms: list[str]) -> dict[str, str]:
    """RefSeq accessions counted up from `first` over `chroms`, as NCBI numbers an assembly's chromosomes."""
    return {chrom: f"NC_{first + index:06d}.{version}" for index, chrom in enumerate(chroms)}


def test_contigs_named_by_accession_are_written_as_the_species_chromosomes(tmp_path: Path) -> None:
    """A file aligned to NCBI's FASTA: `NC_018723.3` is the cat's A1 on Felis_catus_9.0. Read from NCBI's
    report: A1 to F2 and X are NC_018723.3 to NC_018741.3."""
    chroms = [c for c in FELIS_CATUS_9_0 if c != "MT"]
    names = _refseq(18723, 3, chroms)
    assert (names["A1"], names["X"]) == ("NC_018723.3", "NC_018741.3")
    calls = synthetic_calls(FELIS_CATUS_9_0, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FELIS_CATUS_9_0, calls, header_names=names, row_names=names)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="Felis catus")
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == ("Felis_catus_9.0", "contig_lengths")
    rows = pl.read_parquet(result.output_path)
    assert {(r["chrom"], r["start"]) for r in rows.iter_rows(named=True)} == {(c.chrom, c.pos) for c in calls}
    assert result.facet["contigs_renamed"] == {names[c]: c for c in CAT_CALL_CHROMS}
    assert result.facet["contigs_unmapped"] == {"count": 0, "names": []}


def test_a_header_of_accessions_with_rows_named_chr_is_one_assembly(tmp_path: Path) -> None:
    """The real dog file's shape: `##contig=<ID=CM000001.3,…>` (GenBank, 1 to 38 then X) and rows on `chr1`."""
    chroms = [c for c in CANFAM3_1 if c != "MT"]
    genbank = {chrom: f"CM{index + 1:06d}.3" for index, chrom in enumerate(chroms)}
    calls = synthetic_calls(CANFAM3_1, DOG_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "dog.vcf", CANFAM3_1, calls, header_names=genbank)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG_TEXT)
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == ("CanFam3.1", "contig_lengths")
    assert set(pl.read_parquet(result.output_path)["chrom"].unique()) == set(DOG_CALL_CHROMS)


def test_a_file_none_of_whose_contigs_can_be_read_is_refused_naming_them(tmp_path: Path) -> None:
    """Accessions of another version than the assembly's: no row would lie on a chromosome a module names."""
    chroms = [c for c in FELIS_CATUS_9_0 if c != "MT"]
    other_version = _refseq(18723, 2, chroms)
    calls = synthetic_calls(FELIS_CATUS_9_0, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FELIS_CATUS_9_0, calls, row_names=other_version)
    with pytest.raises(UnsupportedBuildError, match="none of this file's 5 contig") as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="cat")
    assert all(other_version[c] in str(raised.value) for c in CAT_CALL_CHROMS)
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()
    # One readable chromosome among them is enough to read the file; the rest are counted and named.
    mixed = {c: other_version[c] for c in CAT_CALL_CHROMS if c != "X"}
    partly = normalize_vcf(write_vcf(tmp_path / "mixed.vcf", FELIS_CATUS_9_0, calls, row_names=mixed), FILTERS,
                           tmp_path / "mixed", run_tag="t", species="cat")
    assert partly.facet["contigs_unmapped"] == {"count": 4, "names": sorted(mixed.values())}


def test_the_reference_file_the_header_names_gives_the_assembly_when_no_length_does(tmp_path: Path) -> None:
    calls = synthetic_calls(CANFAM3_1, DOG_CALL_CHROMS)
    said = '##GATKCommandLine=<ID=HaplotypeCaller,CommandLine="HaplotypeCaller --reference GCA_000002285.2_CanFam3.1_genomic.fna">'
    vcf = write_vcf(tmp_path / "dog.vcf", CANFAM3_1, calls, contig_lengths=False, extra_header=(said,))
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG_TEXT)
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == ("CanFam3.1", "caller_reference")
    with pytest.raises(UnsupportedBuildError, match="ROS_Cfam_1.0"):
        normalize_vcf(vcf, FILTERS, tmp_path / "clash", run_tag="t", species=DOG_TEXT, stated_build="ROS_Cfam_1.0")


def test_a_file_of_several_samples_is_refused_with_their_names_unless_one_is_named(tmp_path: Path) -> None:
    calls = synthetic_calls(CANFAM3_1, DOG_CALL_CHROMS, per_chrom=5)
    vcf = write_vcf(tmp_path / "herd.vcf", CANFAM3_1, calls, samples=("mare_1", "mare_2", "foal"))
    with pytest.raises(ValueError, match="holds 3 samples") as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "none", run_tag="t", species=DOG_TEXT)
    assert "mare_1, mare_2, foal" in str(raised.value)
    assert not (tmp_path / "none" / "user_vcf_normalized.parquet").exists()
    with pytest.raises(ValueError, match="'stallion' is not one of them"):
        normalize_vcf(vcf, FILTERS, tmp_path / "wrong", run_tag="t", species=DOG_TEXT, vcf_sample="stallion")
    named = normalize_vcf(vcf, FILTERS, tmp_path / "named", run_tag="t", species=DOG_TEXT, vcf_sample="mare_2")
    assert named.row_count == len(calls)


def test_a_header_that_names_no_assembly_is_refused_unless_the_details_state_one_of_the_species(tmp_path: Path) -> None:
    calls = synthetic_calls(CANFAM3_1, DOG_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "bare.vcf", CANFAM3_1, calls, contig_lengths=False)
    for stated in (None, "GRCh38", "Felis_catus_9.0"):
        with pytest.raises(UnsupportedBuildError, match="never as GRCh38"):
            normalize_vcf(vcf, FILTERS, tmp_path / f"out_{stated}", run_tag="t", species=DOG_TEXT, stated_build=stated)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "stated", run_tag="t", species=DOG_TEXT, stated_build="UU_Cfam_GSD_1.0")
    assert (result.facet["assembly_label"], result.facet["assembly_label_basis"]) == ("UU_Cfam_GSD_1.0", "stated")
    assert result.facet["assembly_known_from"] == "declared"
    # A header whose lengths are another dog assembly's overrules what the details state.
    named = write_vcf(tmp_path / "named.vcf", CANFAM3_1, calls)
    overruled = normalize_vcf(named, FILTERS, tmp_path / "named", run_tag="t", species=DOG_TEXT, stated_build="UU_Cfam_GSD_1.0")
    assert (overruled.facet["assembly_label"], overruled.facet["assembly_label_basis"]) == ("CanFam3.1", "inferred")


def test_a_human_file_given_as_a_dogs_is_refused(tmp_path: Path) -> None:
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    vcf = write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls)
    with pytest.raises(UnsupportedBuildError, match="human assembly GRCh38"):
        normalize_vcf(vcf, FILTERS, tmp_path / "as_dog", run_tag="t", species=DOG_TEXT)


@pytest.mark.parametrize("species", [None, "", "Homo sapiens", "N/A"])
def test_a_human_file_is_written_as_before_whatever_spelling_says_human(tmp_path: Path, species: str | None) -> None:
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    vcf = write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls)
    plain = normalize_vcf(vcf, FILTERS, tmp_path / "plain", run_tag="t")
    told = normalize_vcf(vcf, FILTERS, tmp_path / "told", run_tag="t", species=species, stated_build="GRCh38")
    assert told.facet == plain.facet
    assert plain.facet["assembly_label"] == "GRCh38"
    assert "species" not in plain.facet and "contigs_renamed" not in plain.facet
    assert pl.read_parquet(told.output_path).equals(pl.read_parquet(plain.output_path))


# --- whether the sample can be analysed -------------------------------------------------------------------


def test_a_dog_is_still_refused_while_no_dog_module_exists() -> None:
    """Today's verdict, unchanged: the capability is off in `species.SPECIES`."""
    for parquet in (None, ParquetBuild(assembly_label="CanFam3.1")):
        assert "No modules exist yet for dog" in build_refusal(DOG_TEXT, "CanFam3.1", parquet)


def test_with_modules_a_dog_is_analysable_only_on_a_dog_assembly_it_was_normalized_as(dog_has_modules: None, dog: Sample) -> None:
    recorded = ParquetBuild.model_validate(_facet(dog.parquet))
    assert build_refusal(DOG_TEXT, None, recorded) == ""
    assert build_refusal(DOG_TEXT, "GRCh38", recorded) == ""              # the form's default says nothing of a dog
    assert build_refusal(DOG_TEXT, None, None) == ""                      # not normalized yet: normalization decides
    # A parquet with no label, a human label, or another species' assembly is never analysed as a dog's.
    for label in (None, "GRCh38", "Felis_catus_9.0"):
        refused = build_refusal(DOG_TEXT, None, recorded.model_copy(update={"assembly_label": label}))
        assert "switched off" in refused and "CanFam3.1" in refused, label
    # Prepared while the sample was read as a person's (no species in the record): prepared again, not analysed.
    as_human = ParquetBuild(assembly_label=None, lifted_from=None)
    assert "prepared (normalized) again" in build_refusal(DOG_TEXT, None, as_human)
    # And the other way: a parquet read as a dog's is not a person's GRCh38.
    assert "prepared (normalized) again" in build_refusal("Homo sapiens", "GRCh38", recorded)


# --- the engine --------------------------------------------------------------------------------------------


def _annotate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample: Sample, assembly: str = "CanFam3.1",
              extra: list[dict] | None = None, wgs: bool = False):
    """Run the engine on the dog's parquet with a dog module on `assembly` authoring every fifth call."""
    authored = sample.calls[::5]
    lead = write_module(tmp_path / "weights.parquet", MODULE, authored, extra)
    info = ModuleInfo(name=MODULE, repo_id="org/repo", path=str(tmp_path), weights_url=str(lead),
                      species=DOG, assembly=assembly, species_source="manifest")
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [MODULE])
    monkeypatch.setattr(hf_modules, "MODULE_INFOS", {MODULE: info})
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {MODULE: info})
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {MODULE: info})
    mask_loads: list[int] = []

    def human_mask() -> tuple[None, str]:
        mask_loads.append(1)
        return None, "the human mask was asked for"

    monkeypatch.setattr(restoration, "load_hard_regions", human_mask)
    if wgs:
        monkeypatch.setattr(restoration, "detect_callset_scope", lambda sites, flank: (CallsetScope.WGS, "forced"))
    out_dir = tmp_path / "modules"
    manifest, metadata = hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger(__name__),
        vcf_path=sample.parquet,
        config=HfModuleAnnotationConfig(modules=[MODULE], output_dir=str(out_dir), user_name=USER, species=DOG_TEXT),
        user_name=USER,
        sample_name="rex",
        normalized_parquet_path=sample.parquet,
    )
    return manifest, metadata, out_dir, authored, mask_loads


def test_a_dog_module_matches_its_rows_on_every_chromosome_and_the_run_names_its_assembly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    manifest, metadata, out_dir, authored, _ = _annotate(tmp_path, monkeypatch, dog)
    rows = pl.read_parquet(out_dir / f"{MODULE}_weights.parquet").filter(pl.col("module").is_not_null())
    assert {(r["chrom"], r["start"]) for r in rows.iter_rows(named=True)} == {(c.chrom, c.pos) for c in authored}
    assert {c.chrom for c in authored} == set(DOG_CALL_CHROMS)             # 23 to 26 and X among them
    assert manifest.total_variants_annotated == len(authored)
    assert metadata["reference_genome"].value == "CanFam3.1"
    assert (metadata["assembly_known_from"].value, manifest.assembly_known_from) == ("contig_lengths", "contig_lengths")
    assert (manifest.species_id, manifest.reference_genome) == (DOG, "CanFam3.1")
    # Each human-only step is named with its reason, in the manifest and in the run's metadata.
    assert set(manifest.steps_off) == {"restoration", "ancestry", "prs", "ensembl", "predictions", "liftover"}
    assert all("dog (Canis lupus familiaris)" in why for why in manifest.steps_off.values())
    assert metadata["steps_off"].value == manifest.steps_off


def test_nothing_is_restored_for_a_dog_and_the_human_mask_is_never_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    """A hom-ref row 200 bp from a call, on a callset forced to whole-genome: restorable by every human rule."""
    near = dog.calls[0]
    absent = {"module": MODULE, "rsid": "rs859999999", "gene": "MC1R", "chrom": near.chrom, "start": near.pos + 200,
              "ref": "A", "alts": ["G"], "genotype": ["A", "A"], "weight": 0.0, "state": "neutral",
              "conclusion": "A synthetic reference row."}
    manifest, _, out_dir, _, mask_loads = _annotate(tmp_path, monkeypatch, dog, extra=[absent], wgs=True)
    rows = pl.read_parquet(out_dir / f"{MODULE}_weights.parquet")
    assert EVIDENCE_COLUMN not in rows.columns or rows.filter(pl.col(EVIDENCE_COLUMN) == EVIDENCE_RESTORED).is_empty()
    assert manifest.total_variants_restored == 0
    assert mask_loads == []
    assert manifest.modules[0].coverage["restoration_off"] == 1
    assert "mask it reads is human" in manifest.steps_off["restoration"]


def test_a_module_on_another_assembly_of_the_species_is_left_out_with_both_assemblies_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    manifest, _, out_dir, _, _ = _annotate(tmp_path, monkeypatch, dog, assembly="ROS_Cfam_1.0")
    assert manifest.modules == []
    assert "ROS_Cfam_1.0" in manifest.skipped_modules[MODULE] and "CanFam3.1" in manifest.skipped_modules[MODULE]
    assert not (out_dir / f"{MODULE}_weights.parquet").exists()


def test_the_human_ensembl_snapshot_is_never_joined_to_a_dogs_file(
    tmp_path: Path, dog_has_modules: None, dog: Sample
) -> None:
    config = AnnotationConfig(vcf_path=str(dog.parquet), user_name=USER, species=DOG_TEXT,
                              output_path=str(tmp_path / "annotated.parquet"))
    with pytest.raises(UnsupportedBuildError, match="Ensembl snapshot here is the human one"):
        logic.annotate_vcf_with_ensembl(
            logging.getLogger(__name__), dog.parquet, tmp_path / "no_cache", config, USER, "rex", dog.parquet)
    assert not (tmp_path / "annotated.parquet").exists()


# --- the report --------------------------------------------------------------------------------------------


def test_a_dogs_report_links_no_human_record_runs_no_human_step_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    _, _, out_dir, authored, _ = _annotate(tmp_path, monkeypatch, dog)
    asked: list[str] = []
    monkeypatch.setattr(report_logic, "sample_ancestry", lambda sample_dir: asked.append("ancestry"))
    monkeypatch.setattr(report_logic, "apply_variant_biology", lambda rows: asked.append("ensembl"))
    monkeypatch.setattr(report_logic, "load_prs_results", lambda sample_dir: asked.append("prs") or [])
    report = report_logic.generate_longevity_report(out_dir, tmp_path / "report.html", module_names=[MODULE])
    html = report.read_text(encoding="utf-8")
    assert asked == []
    # The rows are there, with their rsID-shaped ids and gene as plain text.
    assert "rs850000000" in html and "MC1R" in html
    for human_record in ("ncbi.nlm.nih.gov/snp", "genenames.org", "ensembl.org/Homo_sapiens"):
        assert human_record not in html, human_record
    assert 'data-q="' not in html                                          # no row carries an AI question
    assert "Look it up" not in html                                        # nor an empty row of links
    assert "This is a dog (Canis lupus familiaris) genome" in html
    assert "ancestry could not be inferred" not in html
    record = json.loads((tmp_path / "report.manifest.json").read_text(encoding="utf-8"))
    assert (record["species"], record["reference_genome"]) == (DOG, "CanFam3.1")
    assert {"restoration", "ancestry", "prs", "ensembl", "identifier_links", "ai_prompts"} <= set(record["steps_off"])
    assert len(record["rows"]) == len(authored)


def test_the_same_ids_are_linked_in_a_persons_report() -> None:
    """The control for the test above: the links are left out for the species, not lost for everyone."""
    template = '{{ "rs850000000" | dbsnp_url }} {{ "MC1R" | hgnc_url }} {{ "ENSG00000258839" | ensembl_gene_url }}'
    person = report_logic.report_environment().from_string(template).render()
    assert "ncbi.nlm.nih.gov/snp/rs850000000" in person and "genenames.org" in person and "ensembl.org/Homo_sapiens" in person
