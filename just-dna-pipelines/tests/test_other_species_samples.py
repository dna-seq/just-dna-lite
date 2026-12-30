"""A sample of another species, from its file to its report: normalized on its own assembly, annotated with a
module of its species, and every human-only step left out with its reason.

The files are synthetic (`species_fixtures`: real chromosome lengths, seeded calls; no animal's genome). No
species but human has modules today, so the engine and report tests turn the dog's `annotation_modules`
capability on for themselves (`dog_has_modules`); what they show is that turning it on in `species.SPECIES`
is then safe.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import shutil
from html import unescape
from pathlib import Path
from typing import NamedTuple

import just_vcf
import polars as pl
import pytest
from dagster import AssetKey, AssetMaterialization, DagsterInstance

from just_dna_pipelines.runtime import load_env

load_env()

from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import compare_report, configs, hf_logic, hf_modules, logic, report_check, report_logic, restoration
import typer
from typer.testing import CliRunner

from just_dna_pipelines.annotation import annotation_runner, cli_annotate
from just_dna_pipelines.annotation.annotation_runner import (
    AnnotationOutcome,
    AnnotationRequest,
    normalized_parquet_is_current,
)
from just_dna_pipelines.annotation import assets as normalization_assets
from just_dna_pipelines.annotation.normalization import MultiSampleVcfError
from just_dna_pipelines.lite_mcp import worker
from just_dna_pipelines.lite_mcp.jobs import JobRecord, JobRequest, SampleRun
from just_dna_pipelines.annotation.assets import NORMALIZATION_VERSION
from just_dna_pipelines.annotation.builds import ContigNamesError, ParquetBuild, UnsupportedBuildError, build_refusal
from just_dna_pipelines.annotation.configs import AnnotationConfig, HfModuleAnnotationConfig
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation.restoration import EVIDENCE_COLUMN, EVIDENCE_RESTORED, VCF_FACET_NAME, CallsetScope
from just_dna_pipelines.module_config import QualityFilters, _load_config
from just_dna_pipelines.annotation.species_assemblies import ASSEMBLY_LENGTHS
from species_fixtures import (
    CAT_CALL_CHROMS,
    DOG_CALL_CHROMS,
    Call,
    synthetic_calls,
    write_module,
    write_vcf,
)

DOG = "canis_lupus_familiaris"
# The files here are on each species' analysis build, the one a sample is analysed on (an older build is
# lifted or refused: `test_species_liftover.py`). Their lengths are the table's; that the table's lengths are
# the assemblies' own is held against UCSC's copy in `test_species_assemblies.py`.
DOG_BUILD, CAT_BUILD = "ROS_Cfam_1.0", "F.catus_Fca126_mat1.0"
ROS_CFAM_1_0 = {**ASSEMBLY_LENGTHS[DOG][DOG_BUILD], "MT": 16727}
FCA126 = {**ASSEMBLY_LENGTHS["felis_catus"][CAT_BUILD], "MT": 17009}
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
        calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS)
        write_vcf(path, ROS_CFAM_1_0, calls, naming)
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
    assert facet["assembly_label"] == DOG_BUILD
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
    The file is read again from a copy that names them apart (and 38 as the reference does), and the copy is gone afterwards."""
    sample = _normalize_through_the_job(roots, "ensembl_named", _dog_vcf("ensembl"), species=DOG_TEXT)
    rows = pl.read_parquet(sample.parquet)
    got = {(r["chrom"], r["start"], r["ref"], r["alt"], tuple(r["genotype"])) for r in rows.iter_rows(named=True)}
    assert got == {(c.chrom, c.pos, c.ref, c.alt, tuple(c.genotype)) for c in sample.calls}
    per_chrom = dict(rows.group_by("chrom").len().iter_rows())
    assert per_chrom == {chrom: sum(c.chrom == chrom for c in sample.calls) for chrom in DOG_CALL_CHROMS}
    facet = _facet(sample.parquet)
    assert facet["contigs_rewritten_before_reading"] == {n: f"chr{n}" for n in ("23", "24", "25", "26", "38")}
    assert (facet["assembly_label"], facet["assembly_known_from"]) == (DOG_BUILD, "contig_lengths")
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
    # ARS-UCD1.2's chromosomes are ARS-UCD2.0's, sequence for sequence: the file is on the analysis build's
    # coordinates, and the record keeps what was declared.
    assert (facet["assembly_label"], facet["assembly_as_file"], facet["assembly_known_from"]) == (
        "ARS-UCD2.0", "ARS-UCD1.2", "declared")
    assert "declared" in facet["assembly_known_from_words"] and "not detected" in facet["assembly_known_from_words"]
    assert set(pl.read_parquet(sample.parquet)["chrom"].unique()) == set(chroms)
    recorded = sample.instance.fetch_materializations(AssetKey("user_vcf_normalized"), limit=1).records[0].asset_materialization
    assert (recorded.metadata["assembly"].value, recorded.metadata["assembly_known_from"].value) == ("ARS-UCD2.0", "declared")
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
    assert DOG_BUILD in said and "dog (Canis lupus familiaris)" in said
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
    calls = synthetic_calls(FCA126, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FCA126, calls)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="cat")
    assert (result.facet["assembly_label"], result.facet["species"]) == (CAT_BUILD, "felis_catus")
    rows = pl.read_parquet(result.output_path)
    assert set(rows["chrom"].unique()) == set(CAT_CALL_CHROMS)
    assert rows.height == len(calls)


def _refseq(first: int, version: int, chroms: list[str]) -> dict[str, str]:
    """RefSeq accessions counted up from `first` over `chroms`, as NCBI numbers an assembly's chromosomes."""
    return {chrom: f"NC_{first + index:06d}.{version}" for index, chrom in enumerate(chroms)}


def test_contigs_named_by_accession_are_written_as_the_species_chromosomes(tmp_path: Path) -> None:
    """A file aligned to NCBI's FASTA: `NC_058368.1` is the cat's A1 on F.catus_Fca126_mat1.0. Read from NCBI's
    report (and met in a real cat file): A1 to F2 and X are NC_058368.1 to NC_058386.1."""
    chroms = [c for c in FCA126 if c != "MT"]
    names = _refseq(58368, 1, chroms)
    assert (names["A1"], names["X"]) == ("NC_058368.1", "NC_058386.1")
    calls = synthetic_calls(FCA126, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FCA126, calls, header_names=names, row_names=names)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="Felis catus")
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == (CAT_BUILD, "contig_lengths")
    rows = pl.read_parquet(result.output_path)
    assert {(r["chrom"], r["start"]) for r in rows.iter_rows(named=True)} == {(c.chrom, c.pos) for c in calls}
    assert result.facet["contigs_renamed"] == {names[c]: c for c in CAT_CALL_CHROMS}
    assert result.facet["contigs_unmapped"] == {"count": 0, "names": []}


def test_a_header_of_accessions_with_rows_named_chr_is_one_assembly(tmp_path: Path) -> None:
    """The real dog file's shape, a header of GenBank accessions and rows on `chr1`, on the analysis build:
    ROS_Cfam_1.0's chromosomes 1 to 38, X and Y are CM025100.1 to CM025139.1 (NCBI's report)."""
    chroms = [c for c in ROS_CFAM_1_0 if c != "MT"]
    genbank = {chrom: f"CM{25100 + index:06d}.1" for index, chrom in enumerate(chroms)}
    assert (genbank["1"], genbank["Y"]) == ("CM025100.1", "CM025139.1")
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "dog.vcf", ROS_CFAM_1_0, calls, header_names=genbank)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG_TEXT)
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == (DOG_BUILD, "contig_lengths")
    assert set(pl.read_parquet(result.output_path)["chrom"].unique()) == set(DOG_CALL_CHROMS)


def test_a_file_none_of_whose_contigs_can_be_read_is_refused_naming_them(tmp_path: Path) -> None:
    """Accessions of another version than the assembly's: no row would lie on a chromosome a module names."""
    chroms = [c for c in FCA126 if c != "MT"]
    other_version = _refseq(58368, 2, chroms)
    calls = synthetic_calls(FCA126, CAT_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "cat.vcf", FCA126, calls, row_names=other_version)
    with pytest.raises(ContigNamesError, match="none of this file's 5 contig") as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="cat")
    assert type(raised.value) is ContigNamesError and isinstance(raised.value, UnsupportedBuildError)
    assert all(other_version[c] in str(raised.value) for c in CAT_CALL_CHROMS)
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()
    # One readable chromosome among them is enough to read the file; the rest are counted and named.
    mixed = {c: other_version[c] for c in CAT_CALL_CHROMS if c != "X"}
    partly = normalize_vcf(write_vcf(tmp_path / "mixed.vcf", FCA126, calls, row_names=mixed), FILTERS,
                           tmp_path / "mixed", run_tag="t", species="cat")
    assert partly.facet["contigs_unmapped"] == {"count": 4, "names": sorted(mixed.values())}


def test_the_reference_file_the_header_names_gives_the_assembly_when_no_length_does(tmp_path: Path) -> None:
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS)
    said = '##GATKCommandLine=<ID=HaplotypeCaller,CommandLine="HaplotypeCaller --reference GCF_014441545.1_ROS_Cfam_1.0_genomic.fna">'
    vcf = write_vcf(tmp_path / "dog.vcf", ROS_CFAM_1_0, calls, contig_lengths=False, extra_header=(said,))
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG_TEXT)
    assert (result.facet["assembly_label"], result.facet["assembly_known_from"]) == (DOG_BUILD, "caller_reference")
    with pytest.raises(UnsupportedBuildError, match="details state CanFam3.1"):
        normalize_vcf(vcf, FILTERS, tmp_path / "clash", run_tag="t", species=DOG_TEXT, stated_build="CanFam3.1")


def test_a_file_of_several_samples_is_refused_with_their_names_unless_one_is_named(tmp_path: Path) -> None:
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS, per_chrom=5)
    vcf = write_vcf(tmp_path / "herd.vcf", ROS_CFAM_1_0, calls, samples=("mare_1", "mare_2", "foal"))
    with pytest.raises(ValueError, match="holds 3 samples") as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "none", run_tag="t", species=DOG_TEXT)
    assert "mare_1, mare_2, foal" in str(raised.value)
    assert not (tmp_path / "none" / "user_vcf_normalized.parquet").exists()
    with pytest.raises(ValueError, match="'stallion' is not one of them"):
        normalize_vcf(vcf, FILTERS, tmp_path / "wrong", run_tag="t", species=DOG_TEXT, vcf_sample="stallion")
    named = normalize_vcf(vcf, FILTERS, tmp_path / "named", run_tag="t", species=DOG_TEXT, vcf_sample="mare_2")
    assert named.row_count == len(calls)
    # The refusal names the ways a person can name the sample, each of which exists.
    for way in ("--vcf-sample", "vcf_samples", "start_annotation", "POST /api/annotations", "vcf_sample"):
        assert way in str(raised.value), way


def test_the_refusal_of_several_samples_survives_a_format_whose_samples_cannot_be_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """just-vcf's `vcf_samples` raises for a several-sample file that is not a VCF; that error replaced ours."""
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS, per_chrom=5)
    vcf = write_vcf(tmp_path / "herd.vcf", ROS_CFAM_1_0, calls, samples=("mare_1", "mare_2"))

    (tmp_path / "not_a_genome.txt").write_text("nothing a loader reads\n", encoding="utf-8")

    def cannot_list(path: Path) -> list[str]:
        raise just_vcf.UnsupportedFormatError(just_vcf.sniff(tmp_path / "not_a_genome.txt"))

    monkeypatch.setattr(just_vcf, "vcf_samples", cannot_list)
    with pytest.raises(MultiSampleVcfError, match="holds several samples") as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG_TEXT)
    assert "--vcf-sample" in str(raised.value)


def _herd(path: Path) -> list[Call]:
    """Three horses in one file; each column carries the calls' genotype."""
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS, per_chrom=5)
    write_vcf(path, ROS_CFAM_1_0, calls, samples=("mare_1", "mare_2", "foal"))
    return calls


def test_a_named_sample_column_is_saved_read_by_the_job_and_reused(roots: Path) -> None:
    """`AnnotationRequest.vcf_sample` (the CLI's `--vcf-sample`, the MCP's and the API's `vcf_samples`) is saved in
    the sample's details by `run_annotation`, which is where the normalization asset reads it: the run after
    needs no option, and the saved species is not lost by the save."""
    partition = f"{USER}/herd"
    vcf = roots / "input" / USER / "herd.vcf"
    calls = _herd(vcf)
    instance = DagsterInstance.ephemeral()
    _save_details(instance, partition, species=DOG_TEXT)
    request = AnnotationRequest(vcf_path=vcf, user_name=USER, modules=[], species=DOG_TEXT)
    normalize_only = {"ops": {"user_vcf_normalized": {"config": {"vcf_path": str(vcf)}}}}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(annotation_runner, "species_refusal", lambda species, modules: "")
        patch.setattr(annotation_runner, "select_job", lambda req, inst: ("normalize_vcf_job", False))
        patch.setattr(annotation_runner, "build_run_config", lambda req, job: normalize_only)
        refused = annotation_runner.run_annotation(request, instance, defs)
        assert not refused.success and "holds 3 samples (mare_1, mare_2, foal)" in refused.error
        assert "--vcf-sample" in refused.error
        named = annotation_runner.run_annotation(request.model_copy(update={"vcf_sample": "mare_2"}), instance, defs)
        assert named.success, named.error
        statement = normalization_assets.saved_sample_statement(instance, partition)
        assert (statement.vcf_sample, statement.species) == ("mare_2", DOG_TEXT)
        parquet = roots / "output" / partition / "user_vcf_normalized.parquet"
        assert pl.read_parquet(parquet).height == len(calls)
        assert normalized_parquet_is_current(instance, partition, parquet)
        # A later run without the option reads the saved column.
        again = annotation_runner.run_annotation(request, instance, defs)
        assert again.success, again.error
    # Another column makes the prepared copy stale; the same one does not.
    normalization_assets.save_vcf_sample(instance, partition, "foal")
    assert not normalized_parquet_is_current(instance, partition, parquet)
    normalization_assets.save_vcf_sample(instance, partition, "mare_2")
    assert normalized_parquet_is_current(instance, partition, parquet)


def test_the_worker_passes_each_samples_named_column_and_the_cli_has_the_option(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[AnnotationRequest] = []
    vcf = tmp_path / "herd.vcf"

    def run(request: AnnotationRequest, instance, definitions, run_id=None) -> AnnotationOutcome:
        seen.append(request)
        return AnnotationOutcome(run_id="r", success=True, job_name="j", partition_key=request.partition_key,
                                 normalized_reused=False, sample_output_dir=str(tmp_path), modules_dir=str(tmp_path),
                                 started_at="", finished_at="")

    monkeypatch.setattr(worker, "run_annotation", run)
    monkeypatch.setattr(worker, "resolve_sample", lambda requested, user: (vcf, USER, {}))
    monkeypatch.setattr(worker, "snapshot_results", lambda *args: None)
    monkeypatch.setattr(worker, "save_job", lambda record: None)
    record = JobRecord(
        job_id="j1", created_at="", log_path=str(tmp_path / "log"),
        request=JobRequest(samples=["kennel/herd", "kennel/solo"], modules=["m"], vcf_samples={"kennel/herd": "mare_2"}),
        samples=[SampleRun(requested="kennel/herd", run_id="a"), SampleRun(requested="kennel/solo", run_id="b")],
    )
    for sample in record.samples:
        worker.run_sample(record, sample, DagsterInstance.ephemeral())
    assert [r.vcf_sample for r in seen] == ["mare_2", None]
    # A job file written before the field existed still loads, with no column named.
    assert JobRequest.model_validate({"samples": ["a/b"], "modules": ["m"]}).vcf_samples == {}
    command = typer.Typer()
    command.command()(cli_annotate.annotate)
    shown = CliRunner().invoke(command, ["--help"], env={"COLUMNS": "200", "NO_COLOR": "1", "TERM": "dumb"})
    assert shown.exit_code == 0 and "--vcf-sample" in shown.output


def test_a_species_only_the_run_config_gives_is_not_read(roots: Path) -> None:
    """The asset read `saved or config.species` and its staleness test the saved one alone, so a species only
    the config carried was normalized as a dog's and then called stale after every run. Both read the saved
    details now: with none saved, the dog's file is refused as one of no stated species."""
    partition = f"{USER}/config_only"
    vcf = roots / "input" / USER / "config_only.vcf"
    write_vcf(vcf, ROS_CFAM_1_0, synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS, per_chrom=5))
    instance = DagsterInstance.ephemeral()
    job = defs.resolve_job_def("normalize_vcf_job")
    instance.add_dynamic_partitions(job.partitions_def.name, [partition])
    with pytest.raises(Exception) as raised:
        job.execute_in_process(
            run_config={"ops": {"user_vcf_normalized": {"config": {"vcf_path": str(vcf), "species": DOG_TEXT}}}},
            instance=instance, partition_key=partition,
        )
    assert "the sample's species is not given" in _reasons(raised.value)


def test_a_header_that_names_no_assembly_is_refused_unless_the_details_state_one_of_the_species(tmp_path: Path) -> None:
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "bare.vcf", ROS_CFAM_1_0, calls, contig_lengths=False)
    for stated in (None, "GRCh38", "Felis_catus_9.0"):
        with pytest.raises(UnsupportedBuildError, match="never as GRCh38"):
            normalize_vcf(vcf, FILTERS, tmp_path / f"out_{stated}", run_tag="t", species=DOG_TEXT, stated_build=stated)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "stated", run_tag="t", species=DOG_TEXT, stated_build=DOG_BUILD)
    assert (result.facet["assembly_label"], result.facet["assembly_label_basis"]) == (DOG_BUILD, "stated")
    assert result.facet["assembly_known_from"] == "declared"
    # A header whose lengths are another dog assembly's overrules what the details state.
    named = write_vcf(tmp_path / "named.vcf", ROS_CFAM_1_0, calls)
    overruled = normalize_vcf(named, FILTERS, tmp_path / "named", run_tag="t", species=DOG_TEXT, stated_build="UU_Cfam_GSD_1.0")
    assert (overruled.facet["assembly_label"], overruled.facet["assembly_label_basis"]) == (DOG_BUILD, "inferred")
    assert "UU_Cfam_GSD_1.0" in overruled.facet["assembly_label_reason"] and "overrule" in overruled.facet["assembly_label_reason"]


def test_a_human_file_given_as_a_dogs_is_refused(tmp_path: Path) -> None:
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    vcf = write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls)
    with pytest.raises(UnsupportedBuildError, match="human assembly GRCh38"):
        normalize_vcf(vcf, FILTERS, tmp_path / "as_dog", run_tag="t", species=DOG_TEXT)


#: What the facet record of a human file holds: just-vcf's fields as normalization has kept them since it read
#: files (RM15), the two counts it adds, and what the file is (`input_formats`: a VCF's format id and
#: `sequencing`). A key added for other species, or a chip's block, must not appear on a human VCF's record.
JUST_VCF_FACET_KEYS = {
    "assembly_label", "assembly_label_basis", "callset_type", "absence_means", "caller", "caller_version",
    "vcf_version", "dropped_fields",
}
# `build_from_rows`: what the file's rows hit on the build table (GitHub issue 57); a labelled file gains only that.
HUMAN_FACET_KEYS = JUST_VCF_FACET_KEYS | {
    "reference_blocks", "just_vcf_schema", "input_format", "input_kind", "build_from_rows",
}


@pytest.mark.parametrize("species", [None, "", "Homo sapiens", "N/A", "human"])
def test_a_human_file_is_written_from_just_vcfs_reading_alone(tmp_path: Path, species: str | None) -> None:
    """The human path held to what it does not depend on: the file's own calls, and just-vcf's facet read
    directly, with none of the species code between. A rename, a refusal or a key meant for another species
    reaching a human file fails here."""
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    vcf = write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=species, stated_build="GRCh38")
    # The rows are the file's calls, column by column, in the frame every consumer reads.
    rows = pl.read_parquet(result.output_path)
    assert rows.columns == ["chrom", "start", "end", "rsid", "ref", "alt", "qual", "filter", "GT", "GQ", "DP", "PS",
                            "AD", "genotype"]
    got = sorted((r["chrom"], r["start"], r["end"], r["rsid"], r["ref"], r["alt"], r["qual"], r["filter"], r["GT"],
                  r["GQ"], r["DP"], r["PS"], tuple(r["AD"]), tuple(r["genotype"])) for r in rows.iter_rows(named=True))
    want = sorted((c.chrom, c.pos, c.pos, "", c.ref, c.alt, 50.0, "PASS", c.gt, 99, 30, None,
                   (15, 15) if c.gt == "0/1" else (0, 30), tuple(c.genotype)) for c in calls)
    assert got == want
    # The facet record is just-vcf's own facet for the file, field for field, and holds nothing else.
    direct = just_vcf.load(vcf).facets.collect().row(0, named=True)
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert set(record) == HUMAN_FACET_KEYS
    assert {k: record[k] for k in JUST_VCF_FACET_KEYS} == {
        k: (list(direct[k]) if isinstance(direct[k], (list, tuple)) else direct[k]) for k in JUST_VCF_FACET_KEYS
    }
    assert (record["assembly_label"], record["reference_blocks"]) == ("GRCh38", 0)
    assert (record["input_format"], record["input_kind"]) == (direct["format_id"], "sequencing")
    # The sidecars: nothing was filtered out, and both say so with the parquet's own columns.
    assert pl.read_parquet(result.filtered_out_path).is_empty()
    dropped = pl.read_parquet(result.filtered_out_calls_path)
    assert dropped.is_empty() and dropped.columns == rows.columns
    assert (result.species_id, result.assembly_known_from, result.contigs_renamed, result.contigs_rewritten) == (
        None, None, {}, {})


def test_a_human_parquet_from_before_species_were_recorded_stays_current(tmp_path: Path) -> None:
    """Why `NORMALIZATION_VERSION` was not raised: a materialization that records neither the species it was read
    as nor a sample column is a human file of one sample, and is reused as it is. Its sample's details may say
    human in any spelling, or nothing."""
    parquet = tmp_path / "user_vcf_normalized.parquet"
    pl.DataFrame({"chrom": ["1"], "start": [1]}).write_parquet(parquet)
    instance = DagsterInstance.ephemeral()
    partition = f"{USER}/old_human"
    instance.report_runless_asset_event(AssetMaterialization(
        asset_key="user_vcf_normalized", partition=partition,
        metadata={"quality_filters_hash": _load_config().quality_filters.config_hash(),
                  "normalization_version": NORMALIZATION_VERSION},
    ))
    assert normalized_parquet_is_current(instance, partition, parquet)
    for saved in ({"species": "Homo sapiens", "reference_genome": "GRCh38"}, {"species": "human"}, {"sex": "Female"}):
        _save_details(instance, partition, **saved)
        assert normalized_parquet_is_current(instance, partition, parquet), saved
    # The control: the same record is stale once the sample is said to be a dog, or one column of several.
    _save_details(instance, partition, species="dog")
    assert not normalized_parquet_is_current(instance, partition, parquet)
    _save_details(instance, partition, species="human", vcf_sample="NA12878")
    assert not normalized_parquet_is_current(instance, partition, parquet)


# --- whether the sample can be analysed -------------------------------------------------------------------


def test_a_dog_is_still_refused_while_no_dog_module_exists() -> None:
    """Today's verdict, unchanged: the capability is off in `species.SPECIES`."""
    for parquet in (None, ParquetBuild(assembly_label=DOG_BUILD, species=DOG)):
        assert "No modules exist yet for dog" in build_refusal(DOG_TEXT, DOG_BUILD, parquet)


def test_with_modules_a_dog_is_analysable_only_on_a_dog_assembly_it_was_normalized_as(dog_has_modules: None, dog: Sample) -> None:
    recorded = ParquetBuild.model_validate(_facet(dog.parquet))
    assert build_refusal(DOG_TEXT, None, recorded) == ""
    assert build_refusal(DOG_TEXT, "GRCh38", recorded) == ""              # the form's default says nothing of a dog
    assert build_refusal(DOG_TEXT, None, None) == ""                      # not normalized yet: normalization decides
    # A parquet with no label, a human label, or another species' assembly is never analysed as a dog's.
    for label in (None, "GRCh38", "Felis_catus_9.0", "CanFam3.1"):
        refused = build_refusal(DOG_TEXT, None, recorded.model_copy(update={"assembly_label": label}))
        assert "switched off" in refused and f"the analysis build for dog is {DOG_BUILD}" in refused, label
    # Prepared while the sample was read as a person's (no species in the record): prepared again, not analysed.
    as_human = ParquetBuild(assembly_label=None, lifted_from=None)
    assert "prepared (normalized) again" in build_refusal(DOG_TEXT, None, as_human)
    # And the other way: a parquet read as a dog's is not a person's GRCh38.
    assert "prepared (normalized) again" in build_refusal("Homo sapiens", "GRCh38", recorded)


# --- the engine --------------------------------------------------------------------------------------------


def _annotate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample: Sample, assembly: str = DOG_BUILD,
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
    assert metadata["reference_genome"].value == DOG_BUILD
    assert (metadata["assembly_known_from"].value, manifest.assembly_known_from) == ("contig_lengths", "contig_lengths")
    assert (manifest.species_id, manifest.reference_genome) == (DOG, DOG_BUILD)
    # Each human-only step is named with its reason, in the manifest and in the run's metadata.
    assert set(manifest.steps_off) == {"restoration", "ancestry", "prs", "ensembl", "predictions"}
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
    manifest, _, out_dir, _, _ = _annotate(tmp_path, monkeypatch, dog, assembly="CanFam3.1")
    assert manifest.modules == []
    assert "CanFam3.1" in manifest.skipped_modules[MODULE] and DOG_BUILD in manifest.skipped_modules[MODULE]
    assert not (out_dir / f"{MODULE}_weights.parquet").exists()


def test_a_run_that_names_no_modules_leaves_out_the_ones_not_for_the_sample_and_runs_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    """`annotate` without `-m` takes every installed module. One for another species, or one whose manifest
    states no species, was refused with the whole run; each is now left out by itself with its reason, as a
    module on another build is. Named by the caller, it still refuses the run."""
    _annotate(tmp_path, monkeypatch, dog)                                   # registers the dog module
    dog_info = hf_modules.MODULE_INFOS[MODULE]
    others = {
        "human_panel": dog_info.model_copy(update={"name": "human_panel", "species": species_vocab.HUMAN_ID,
                                                   "assembly": "GRCh38", "species_source": "genome_build"}),
        "no_species": dog_info.model_copy(update={"name": "no_species", "species": "", "assembly": "made-up-build",
                                                  "species_source": "unknown"}),
    }
    infos = {MODULE: dog_info, **others}
    for holder in (hf_modules, hf_logic):
        monkeypatch.setattr(holder, "MODULE_INFOS", infos)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", list(infos))
    monkeypatch.setattr(configs, "DISCOVERED_MODULES", list(infos))

    def run(modules: list[str] | None, out: str):
        return hf_logic.annotate_vcf_with_all_modules(
            logging.getLogger(__name__), vcf_path=dog.parquet,
            config=HfModuleAnnotationConfig(modules=modules, output_dir=str(tmp_path / out), user_name=USER,
                                            species=DOG_TEXT),
            user_name=USER, sample_name="rex", normalized_parquet_path=dog.parquet)[0]

    manifest = run(None, "implicit")
    assert [m.module for m in manifest.modules] == [MODULE]
    assert set(manifest.skipped_modules) == set(others)
    assert "human_panel is for human" in manifest.skipped_modules["human_panel"]
    assert "a species its manifest does not state" in manifest.skipped_modules["no_species"]
    assert not (tmp_path / "implicit" / "human_panel_weights.parquet").exists()
    for named in others:
        with pytest.raises(hf_modules.SpeciesMismatchError, match=named):
            run([MODULE, named], f"explicit_{named}")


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
    assert "Look it up" not in html                                        # nor an empty row of links
    about = html.split("This is a dog (Canis lupus familiaris) genome", 1)[1].split("</section>", 1)[0]
    assert "polygenic scores" in about and "human" not in about and "dbSNP" not in about
    # How to read: nothing about inferred genotypes, which this report has none of; the buttons' letters are the dog's.
    assert "the report assumes so" not in html and "your DNA letters" not in html
    assert "contains the\ndog's DNA letters" in html or "contains the dog's DNA letters" in html
    assert "genome the report assumes nothing about a place the file leaves out" in " ".join(html.split())
    assert "Words on the coloured badges" not in html and "qualified veterinarian" in html
    assert "ancestry could not be inferred" not in html
    # No row carries an ancestry mark, not even "unknown": the question is not asked of a dog.
    built = report_logic.build_report_context(out_dir, [MODULE])
    marks = {v["ancestry_match"] for section in built["sections"] for v in section["variants"]}
    assert marks == {None} and len(built["sections"][0]["variants"]) == len(authored)
    # The owner reads it: the file is theirs, the letters and the DNA are the dog's, and it has offspring, not children.
    said = unescape(html)
    # check-report knows the animal's heading (it failed every table of a dog's page, 2026-12-30)
    columns = [f for f in report_check.check_report(report, layout=False) if f.check == "columns"]
    assert columns and all(f.outcome == "passed" for f in columns), columns
    assert "<th>The dog's genotype" in said and "compares the dog's DNA file" in said
    for words in ("Your genotype", "your genotype", "our two letters", "your DNA", "matters for children"):
        assert words not in said, words
    record = json.loads((tmp_path / "report.manifest.json").read_text(encoding="utf-8"))
    assert (record["species"], record["reference_genome"]) == (DOG, DOG_BUILD)
    assert {"restoration", "ancestry", "prs", "ensembl", "identifier_links"} <= set(record["steps_off"])
    # What the page once gave as reasons and was not so (Anton, 2026-12-27): the prediction model knows other species,
    # and an older dog file is lifted here.
    assert not {"liftover", "ai_prompts"} & set(record["steps_off"])
    assert "trained on the human genome" not in html and "GRCh37" not in html
    assert len(record["rows"]) == len(authored)


def _questions(html: str) -> list[str]:
    """Each row's question as the page sends it: the marks in `data-q` put back by the page's own list."""
    parts = json.loads(re.search(r"const SHARED_QUESTION_PARTS = (\[.*?\]);", html).group(1))
    return [urllib.parse.unquote(re.sub(r"!(\d)", lambda m: parts[int(m.group(1))], q))
            for q in re.findall(r'data-q="([^"]+)"', html)]


@pytest.mark.parametrize("with_rsid", [True, False])
def test_a_dogs_rows_ask_an_assistant_about_a_dog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample, with_rsid: bool
) -> None:
    """Anton, 2026-12-27: the buttons were left out because the question was a person's. It names the species, the
    dog's reference genome and the place, and no human database; a dog module's rows often carry no rsID."""
    _, _, out_dir, authored, _ = _annotate(tmp_path, monkeypatch, dog)
    if not with_rsid:
        built_variant = report_logic._build_variant
        monkeypatch.setattr(report_logic, "_build_variant", lambda *a, **k: built_variant(*a, **k) | {"rsid": ""})
    html = report_logic.generate_longevity_report(
        out_dir, tmp_path / "report.html", module_names=[MODULE]).read_text(encoding="utf-8")
    questions = _questions(html)
    assert len(questions) == len(authored)
    for call in authored:
        place = f"- Position: chromosome {call.chrom}, position {call.pos}\n"
        assert sum(place in q for q in questions) == 1, place
    for q in questions:
        assert "- Species: dog (Canis lupus familiaris)\n" in q and f"- Reference genome: {DOG_BUILD}\n" in q
        assert "The dog's genotype: " in q and "omia.org" in q
        for of_a_person in ("My genotype", "dbSNP", "ncbi.nlm.nih.gov/snp", "GRCh38", "I carry"):
            assert of_a_person not in q, of_a_person
    assert "containing this dog&#39;s DNA letters" in html


def test_a_dogs_gene_result_asks_about_the_dog_on_its_own_reference() -> None:
    animal = report_logic.AnimalGenome(label="dog (Canis lupus familiaris)", common_name="dog",
                                       reference_genome=DOG_BUILD)
    gene = {"gene": "MC1R", "status": "called", "phenotype": "Red coat", "readings": [],
            "sites": [{"rsid": "", "chrom": "5", "start": 100, "ref": "C", "observed": ["T", "T"], "evidence": "called"}],
            "ai_explain_links": [{"q": "a person's question"}]}
    unknown = gene | {"ai_explain_links": []}
    context = {"phenotype_modules": [{"display_name": "Dog coat", "genes": [gene, unknown]}]}
    report_logic._ask_about_animal(context, animal)
    question = urllib.parse.unquote(gene["ai_explain_links"][0]["q"])
    assert f"(chr5:100, {DOG_BUILD}, reference C)" in question and "Module: Dog coat" in question
    assert "Species: dog" in question and "the dog's DNA file" in question
    assert "GRCh38" not in question and "my DNA" not in question
    assert unknown["ai_explain_links"] == []                               # a result nobody read is not asked about


def test_a_comparison_of_animals_speaks_of_animals_and_names_the_assembly_they_were_lifted_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    """The first page of six dogs (the lead, 2026-12-27) spoke of persons, people and their ancestry, said each file
    was lifted "to GRCh38", explained badges it never shows and sent the reader to a healthcare professional."""
    unlisted = [{"module": MODULE, "rsid": None, "gene": "SLC2A9", "chrom": dog.calls[0].chrom,
                 "start": dog.calls[0].pos + 200, "ref": "A", "alts": ["G"], "genotype": ["A", "G"], "weight": 0.0,
                 "state": "neutral", "conclusion": "Synthetic."}]
    _, _, out_dir, authored, _ = _annotate(tmp_path, monkeypatch, dog, extra=unlisted)
    facet = {**json.loads((dog.parquet.parent / VCF_FACET_NAME).read_text(encoding="utf-8")), "lifted_from": "CanFam3.1"}
    dirs = []
    for name in ("rex", "fido"):
        folder = tmp_path / name
        shutil.copytree(out_dir, folder / "modules")
        shutil.copy(dog.parquet, folder / dog.parquet.name)
        (folder / VCF_FACET_NAME).write_text(json.dumps(facet), encoding="utf-8")
        dirs.append(folder)
    built = compare_report.build_comparison(dirs, ["Rex", "Fido"])
    environment = report_logic.report_environment(human_links=False)
    html = environment.get_template("longevity_report.html.j2").render(**built["context"])
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.DOTALL)
    # What a reader meets: the text and the hover texts, without class names and other attributes.
    hovers = " ".join(re.findall(r'(?:title|aria-label|data-facts-hover)="([^"]*)"', body))
    read = " ".join((re.sub(r"<[^>]+>", " ", body) + " " + hovers).split())
    # "Nothing is sent until you click" and "the assistant you pick" speak to whoever has the page open.
    read = re.sub(r"\b(until|assistant) you (click|pick)\b", " ", read)
    about_people = re.findall(r"\b(?:persons?|people|everyone|anyone|no one|your?|ancestry match|healthcare|doctor)\b", read, re.IGNORECASE)
    # "for people who check or reuse the module" is about the page's readers.
    assert [w.lower() for w in about_people] == ["people"] * len(re.findall("people who check or reuse", read))
    assert "sets the DNA files of 2 animals side by side" in read and "one column per animal" in read
    assert "Positions no animal's file gave a result for (1)" in read
    assert f"lifted from CanFam3.1 to {DOG_BUILD}: positions" in read.lower().replace(DOG_BUILD.lower(), DOG_BUILD).replace("canfam", "CanFam")
    assert "Converting between assemblies is not available" not in read      # these files were converted
    assert "Words on the coloured badges" not in read and "qualified veterinarian" in read
    assert "lists only" not in read


def _lookup_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gene: str) -> str:
    """A person's report on a synthetic GRCh38 file, from a module whose rows carry `gene` and no rsID."""
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    result = normalize_vcf(write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls), FILTERS, tmp_path / "out", run_tag="t")
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({
        "module": ["panel"] * len(calls), "gene": [gene] * len(calls), "chrom": [c.chrom for c in calls],
        "start": [c.pos for c in calls], "ref": [c.ref for c in calls], "alts": [[c.alt] for c in calls],
        "genotype": [c.genotype for c in calls], "weight": [1.0] * len(calls), "state": ["risk"] * len(calls),
        "conclusion": ["A synthetic row."] * len(calls),
    }, schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", ["panel"])
    monkeypatch.setattr(hf_modules, "MODULE_INFOS", {"panel": info})
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {"panel": info})
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {"panel": info})
    monkeypatch.setattr(report_logic, "sample_ancestry", lambda sample_dir: None)
    monkeypatch.setattr(report_logic, "apply_variant_biology", lambda rows: None)
    out_dir = tmp_path / "out" / "modules"
    hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger(__name__), result.output_path,
        HfModuleAnnotationConfig(modules=["panel"], output_dir=str(out_dir), user_name=USER), USER, "person",
        result.output_path)
    report = report_logic.generate_longevity_report(out_dir, tmp_path / "report.html", module_names=["panel"])
    return report.read_text(encoding="utf-8")


@pytest.mark.parametrize("named_build", [True, False], ids=["build-named", "build-unnamed"])
def test_a_report_on_a_file_naming_no_build_says_why_nothing_was_inferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named_build: bool
) -> None:
    """GitHub issues 54 and 57: a human file whose header names no chromosome lengths was read as GRCh38 without
    proof. Since normalization version 10 its rows must tell the build, and these fifteen do not, so the file is
    refused; a prepared copy from before, whose record names no build, is refused by the engine. With the build
    named, the report says why the place the module's reference genotype is authored at was not inferred."""
    calls = synthetic_calls(GRCH38_HEAD, ("1", "2", "3"), per_chrom=5)
    if not named_build:
        bare = write_vcf(tmp_path / "bare.vcf", GRCH38_HEAD, calls, contig_lengths=False)
        with pytest.raises(UnsupportedBuildError, match="do not settle it"):
            normalize_vcf(bare, FILTERS, tmp_path / "bare_out", run_tag="t")
    vcf = write_vcf(tmp_path / "person.vcf", GRCH38_HEAD, calls)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t")
    assert result.facet["assembly_label"] == "GRCh38"
    if not named_build:
        # The record normalization version 8 wrote for such a file.
        record = {**result.facet, "assembly_label": None}
        record.pop("build_from_rows")
        result.facet_path.write_text(json.dumps(record), encoding="utf-8")
    absent = calls[0]._replace(pos=calls[0].pos + 1)
    rows = [*calls, absent]
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({
        "module": ["panel"] * len(rows), "gene": ["GENE1"] * len(rows), "chrom": [c.chrom for c in rows],
        "start": [c.pos for c in rows], "ref": [c.ref for c in rows], "alts": [[c.alt] for c in rows],
        "genotype": [c.genotype for c in calls] + [[absent.ref, absent.ref]],
        "weight": [1.0] * len(rows), "state": ["risk"] * len(rows), "conclusion": ["A synthetic row."] * len(rows),
    }, schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", ["panel"])
    monkeypatch.setattr(hf_modules, "MODULE_INFOS", {"panel": info})
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {"panel": info})
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {"panel": info})
    monkeypatch.setattr(report_logic, "sample_ancestry", lambda sample_dir: None)
    monkeypatch.setattr(report_logic, "apply_variant_biology", lambda rows: None)
    out_dir = tmp_path / "out" / "modules"
    config = HfModuleAnnotationConfig(modules=["panel"], output_dir=str(out_dir), user_name=USER)
    if not named_build:
        with pytest.raises(UnsupportedBuildError, match="does not say which reference"):
            hf_logic.annotate_vcf_with_all_modules(
                logging.getLogger(__name__), result.output_path, config, USER, "person", result.output_path)
        return
    manifest, _ = hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger(__name__), result.output_path, config, USER, "person", result.output_path)
    assert manifest.modules[0].coverage["restoration_off"] == 1
    html = report_logic.generate_longevity_report(out_dir, tmp_path / "report.html", module_names=["panel"]).read_text(
        encoding="utf-8")
    text = " ".join(html.split())
    assert f"1: {report_logic.BUILD_UNKNOWN_REASON_TEXT}." not in text
    assert f"1: {report_logic.COVERAGE_REASON_TEXT['restoration_off']}." in text
    assert 'class="build-unknown-text"' not in html
    assert "dozens of disease-causing variants you do not have" not in text


def test_a_persons_row_has_a_look_it_up_line_only_where_a_link_can_be_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row whose gene is no HGNC symbol and that has no rsID had a "Look it up" line with nothing in it."""
    unlinkable = _lookup_rows(tmp_path / "a", monkeypatch, "an unnamed region")
    assert "an unnamed region" in unlinkable and "Look it up" not in unlinkable
    linked = _lookup_rows(tmp_path / "b", monkeypatch, "MC1R")
    assert "Look it up" in linked and "MC1R at HGNC" in linked


def test_a_place_the_dogs_file_does_not_list_is_said_so_place_by_place_never_as_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dog_has_modules: None, dog: Sample
) -> None:
    """A variant-only file with no row at a module's place: for another species nothing is inferred there, so
    the report says the place is not listed, for each place, and never that no variant was found."""
    near = dog.calls[0]
    elsewhere = [
        {"module": MODULE, "rsid": None, "gene": "SLC2A9", "chrom": near.chrom, "start": near.pos + offset,
         "ref": "A", "alts": ["G"], "genotype": genotype, "weight": 0.0, "state": "neutral", "conclusion": "Synthetic."}
        for offset in (200, 900) for genotype in (["A", "A"], ["A", "G"])
    ]
    lead = write_module(tmp_path / "weights.parquet", MODULE, [], elsewhere)
    info = ModuleInfo(name=MODULE, repo_id="org/repo", path=str(tmp_path), weights_url=str(lead),
                      species=DOG, assembly=DOG_BUILD, species_source="manifest")
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [MODULE])
    monkeypatch.setattr(hf_modules, "MODULE_INFOS", {MODULE: info})
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {MODULE: info})
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {MODULE: info})
    out_dir = tmp_path / "modules"
    manifest, _ = hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger(__name__), dog.parquet,
        HfModuleAnnotationConfig(modules=[MODULE], output_dir=str(out_dir), user_name=USER, species=DOG_TEXT),
        USER, "rex", dog.parquet)
    assert manifest.modules[0].coverage["restoration_off"] == 2 and manifest.total_variants_annotated == 0
    html = report_logic.generate_longevity_report(out_dir, tmp_path / "report.html", module_names=[MODULE]).read_text(encoding="utf-8")
    text = " ".join(html.split())
    assert "No annotated variants were found" not in text
    assert "None of this module's places was read from this file. That is not a result" in text
    # Every place is named, the reason once for all of them (it stood again beside each place until 2026-12-28).
    assert f"Chromosome {near.chrom}: {near.pos + 200:,}; {near.pos + 900:,}." in text
    assert text.count("For a dog (Canis lupus familiaris) genome nothing is inferred at a place the file leaves out, so this is not a result") == 1
    assert "says nothing about this animal" in text and "your test gave no result here" not in text


def test_a_report_renders_for_a_module_whose_manifest_this_format_cannot_validate(tmp_path: Path) -> None:
    """The preview dog module carried a warning code format 0.13 refuses; discovery and the engine went on
    without the validated manifest, and the report stopped in `module_display` with a validation error."""
    module_dir = tmp_path / "newer"
    module_dir.mkdir()
    (module_dir / "manifest.json").write_text(json.dumps({
        "manifest_version": "99.0", "identity": {"name": "newer"},
        "display": {"title": "Dog traits", "report_title": "Dog: coat and stones", "description": "What a dog's DNA says", "icon": 7},
        "compilation": {"warnings_summary": {"a_code_from_the_future": 1}},
    }), encoding="utf-8")
    lead = module_dir / "weights.parquet"
    pl.DataFrame({"module": ["newer"], "chrom": ["1"], "start": [1], "ref": ["A"], "genotype": [["A", "A"]]}).write_parquet(lead)
    info = ModuleInfo(name="newer", repo_id="org/repo", path=str(module_dir), weights_url=str(lead))
    assert hf_modules.check_module_files(info)[0] is None                 # the format refuses this manifest
    assert report_logic.module_display("newer", info) == ("Dog: coat and stones", "What a dog's DNA says")
    # Not JSON at all, or no display: the configured defaults, never an error.
    (module_dir / "manifest.json").write_text("{not json", encoding="utf-8")
    assert report_logic.module_display("newer", info)[0] == report_logic.get_module_display_name("newer")


def test_the_same_ids_are_linked_in_a_persons_report() -> None:
    """The control for the test above: the links are left out for the species, not lost for everyone."""
    template = '{{ "rs850000000" | dbsnp_url }} {{ "MC1R" | hgnc_url }} {{ "ENSG00000258839" | ensembl_gene_url }}'
    person = report_logic.report_environment().from_string(template).render()
    assert "ncbi.nlm.nih.gov/snp/rs850000000" in person and "genenames.org" in person and "ensembl.org/Homo_sapiens" in person


def test_an_animal_s_unread_places_speak_of_its_dna_and_count_chromosomes_in_order(tmp_path: Path) -> None:
    """A dog's page said "your DNA was read here" and listed chromosome 10 before 2 (2026-12-30)."""
    sites = [("10", 5, "quality_filtered"), ("2", 9, "quality_filtered"), ("X", 1, "quality_filtered"),
             ("2", 7, "quality_filtered"), ("3", 4, "restoration_off")]
    pl.DataFrame(sites, schema=["chrom", "start", "reason"], orient="row").write_parquet(
        report_logic.unread_sites_path(tmp_path, "coat"))
    notes = report_logic.module_coverage_notes([{"name": "coat", "coverage": {
        "sites": 6, "read": 1, "quality_filtered": 4, "restoration_off": 1}}])
    report_logic.say_unlisted_places(notes, tmp_path, {"label": "dog (Canis lupus familiaris)", "common_name": "dog"})
    page = " ".join(report_logic.report_environment().get_template("coverage_note.html.j2").render(
        coverage_module="coat", coverage_notes=notes).replace("&#39;", "'").split())
    assert "the dog's DNA was read here" in page and "your DNA" not in page
    assert "Chromosome 2: 7; 9. Chromosome 10: 5. Chromosome X: 1." in page
    assert "the file does not list this place" in page and "Chromosome 3: 4." in page
