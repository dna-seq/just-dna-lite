"""Lifting a non-human sample from an older assembly of its species to the species' analysis build.

Each species is analysed on one build, its newest (Anton, 2026-12-24: "let's just use latest highest qualities
and recompute coordinates to them, too much headache to support old builds"): `species.Species.assemblies[0]`,
`species_assemblies.analysis_build`. A file on an older build is lifted at normalization, as a GRCh37 human
file is lifted to GRCh38, when a lift for that pair is listed here (`SPECIES_LIFTS`) and its inputs are in
place; otherwise the file is refused, never analysed on the old build.

**What a lift reads**, all under `<cache>/liftover/<species id>/`, put there by
`uv run pipelines prepare-liftover --species <species>` (`prepare_species_lift`) and never fetched by a run:

- the two assemblies in a just-vcf reference store of their own (`store/`), apart from the human store, so
  nothing here can change how a human file's reference is chosen;
- the chain, rewritten (`<source>_to_<target>.chain`).

**Why the inputs are rewritten.** just-vcf matches contigs by its own canonical names, which are the human
ones: `chr1` to `chr22`, `chrX`, `chrY` lose their prefix, every other name is kept as written. UCSC's chain
names its source side `chr1` and its target side by RefSeq accession (`NC_051805.1`), and NCBI's FASTA names
every sequence by accession, so as fetched nothing matches. Both FASTAs are therefore reduced to the
species' chromosomes and named as UCSC names them (`chr1` … `chr38`, `chrX`, `chrM`), and the chain's target
side is renamed the same way; a chain onto or from a scaffold is dropped, so a row on a scaffold is left
behind and counted. A file's rows are met under the same names: just-vcf reads `chr23` as `chr23` and a bare
`23` is rewritten to it before reading (`species_assemblies.rewrite_contigs`). **Rows named by accession are
not lifted** (just-vcf keeps the accession as the row's contig and finds no such contig): such a file on an
older build has every row left behind and is refused by `normalization`.

just-vcf reads a facet's REF only from a collection it can show to be the facet's assembly: by a stated contig
length under a name it knows, or by the facet's own assembly label. It gives a non-human file no label, so
the label this app decided (`species_assemblies.decide_build`) is written into the facet before the lift
(`lift`), which is the one place this app tells just-vcf what a file is.
"""

from __future__ import annotations

import gzip
from collections.abc import Callable
from pathlib import Path
from typing import Optional

import just_vcf
import polars as pl
from eliot import start_action
from just_vcf import schema as just_vcf_schema
from pydantic import BaseModel

from just_dna_pipelines.annotation.liftover import ChainSource, download, file_sha256
from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.annotation.species_assemblies import (
    ACCESSIONS,
    MITOCHONDRION,
    analysis_build,
    chromosome_of,
)
from just_dna_pipelines.species import SPECIES_BY_ID


class FastaSource(BaseModel):
    """An assembly's sequence as NCBI serves it: the gzipped FASTA's URL and SHA-256."""

    url: str
    sha256: str


class SpeciesLift(BaseModel):
    """One listed lift: a species' older assembly to its analysis build."""

    species_id: str
    source_build: str
    target_build: str
    chain: ChainSource
    source_fasta: FastaSource
    target_fasta: FastaSource

    @property
    def chain_name(self) -> str:
        return f"{self.source_build}_to_{self.target_build}.chain"


_NCBI = "https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF"

#: The lifts this app can make, by (species id, source build). One today: the dog's, run on a real genome
#: (docs/OTHER_SPECIES.md). A pair not listed is refused, whether or not a chain for it exists somewhere.
SPECIES_LIFTS: dict[tuple[str, str], SpeciesLift] = {
    ("canis_lupus_familiaris", "CanFam3.1"): SpeciesLift(
        species_id="canis_lupus_familiaris",
        source_build="CanFam3.1",
        target_build="ROS_Cfam_1.0",
        # UCSC's canFam3 to GCF_014441545.1 (ROS_Cfam_1.0) chain, 6,793,871 bytes, read 2026-12-24.
        chain=ChainSource(
            file_name="canFam3ToGCF_014441545.1.over.chain.gz",
            url="https://hgdownload.soe.ucsc.edu/goldenPath/canFam3/liftOver/canFam3ToGCF_014441545.1.over.chain.gz",
            sha256="0a0090d4d734bfeae5e62eec6c01b47115c16c4a9fb3f8a4032fb281ad4e785d",
        ),
        # NCBI RefSeq GCF_000002285.3 (752,878,152 bytes) and GCF_014441545.1 (755,524,012 bytes).
        source_fasta=FastaSource(
            url=f"{_NCBI}/000/002/285/GCF_000002285.3_CanFam3.1/GCF_000002285.3_CanFam3.1_genomic.fna.gz",
            sha256="00e17505ae2628261afe25b2df74c20d308e94cc4fd18024eae0de07dc303cca",
        ),
        target_fasta=FastaSource(
            url=f"{_NCBI}/014/441/545/GCF_014441545.1_ROS_Cfam_1.0/GCF_014441545.1_ROS_Cfam_1.0_genomic.fna.gz",
            sha256="9e1002308bae7e1d31a18baf00548d820cdf1cc87ba32e1a39f5bce1e3352fdd",
        ),
    ),
}


#: How much of one of just-vcf's lines about a lift the facet record keeps (a line can list thousands of contigs).
NOTE_CHARS = 240


def lift_for(species_id: Optional[str], source_build: Optional[str]) -> Optional[SpeciesLift]:
    """The listed lift from `source_build` to the species' analysis build, or None."""
    found = SPECIES_LIFTS.get((species_id or "", source_build or ""))
    return found if found is not None and found.target_build == analysis_build(species_id) else None


class SpeciesLiftInputs(BaseModel):
    """What one species' lift reads: the rewritten chain and the store holding both assemblies."""

    chain: Path
    reference: Path
    source_build: str
    target_build: str


def default_species_lift_inputs(lift: SpeciesLift) -> SpeciesLiftInputs:
    """Where `prepare_species_lift` puts a lift's inputs. Call `runtime.load_env()` first."""
    folder = get_cache_dir() / "liftover" / lift.species_id
    return SpeciesLiftInputs(
        chain=folder / lift.chain_name, reference=folder / "store",
        source_build=lift.source_build, target_build=lift.target_build,
    )


def _collections(reference: Path) -> dict[str, str]:
    """Assembly label → collection digest for the labels the store holds exactly once; {} for no store."""
    if not reference.is_dir():
        return {}
    store = just_vcf.ReferenceStore.open(reference)
    labels = [(store.assembly_label(digest), digest) for digest in store.collections()]
    names = [label for label, _ in labels]
    return {label: digest for label, digest in labels if label is not None and names.count(label) == 1}


def species_lift_problems(inputs: SpeciesLiftInputs) -> list[str]:
    """What keeps the lift from running on `inputs`; empty when it can run."""
    problems = [] if inputs.chain.is_file() else [f"the chain {inputs.chain} is missing"]
    held = _collections(inputs.reference)
    missing = [build for build in (inputs.source_build, inputs.target_build) if build not in held]
    if missing:
        problems.append(f"the reference store {inputs.reference} holds no single {' or '.join(missing)} collection")
    return problems


def ucsc_name(chrom: str) -> str:
    """A chromosome as the rewritten inputs name it: `chr23`, `chrX`, `chrM`."""
    return "chrM" if chrom == MITOCHONDRION else f"chr{chrom}"


def chromosomes_fasta(source: Path, destination: Path, species_id: str, build: str) -> int:
    """Write the assembly's chromosomes from NCBI's FASTA (plain or gzipped) to `destination`, each named as
    UCSC names it; every other sequence is left out. Returns how many were written."""
    names = ACCESSIONS[species_id][build]
    with source.open("rb") as probe:
        packed = probe.read(2) == b"\x1f\x8b"
    partial = destination.with_name(destination.name + ".writing")
    destination.parent.mkdir(parents=True, exist_ok=True)
    kept = 0
    keep = False
    with (gzip.open(source, "rb") if packed else source.open("rb")) as fasta, partial.open("wb") as out:
        for line in fasta:
            if line.startswith(b">"):
                accession = line[1:].split()[0].decode()
                keep = accession in names
                if keep:
                    kept += 1
                    line = f">{ucsc_name(names[accession])}\n".encode()
            if keep:
                out.write(line)
    partial.replace(destination)
    return kept


def named_chain(source: Path, destination: Path, species_id: str, target_build: str) -> tuple[int, int]:
    """Write UCSC's chain (plain or gzipped) with its target side named as `chromosomes_fasta` names it.

    A chain whose source is no chromosome of the species, or whose target is no chromosome of
    `target_build`, is left out. Returns `(chains kept, chains left out)`.
    """
    names = ACCESSIONS[species_id][target_build]
    with source.open("rb") as probe:
        packed = probe.read(2) == b"\x1f\x8b"
    partial = destination.with_name(destination.name + ".writing")
    destination.parent.mkdir(parents=True, exist_ok=True)
    kept = dropped = 0
    keep = False
    with (gzip.open(source, "rt") if packed else source.open("rt")) as chain, partial.open("w") as out:
        for line in chain:
            if line.startswith("chain"):
                parts = line.split()
                target = names.get(parts[7]) or chromosome_of(species_id, parts[7], target_build)
                keep = chromosome_of(species_id, parts[2]) is not None and target is not None
                if keep:
                    parts[7] = ucsc_name(target)
                    line = " ".join(parts) + "\n"
                    kept += 1
                else:
                    dropped += 1
            if keep:
                out.write(line)
    partial.replace(destination)
    return kept, dropped


class PreparedSpeciesLift(BaseModel):
    """What `prepare_species_lift` did."""

    inputs: SpeciesLiftInputs
    chain_written: bool
    builds_added: list[str]


def fetched(lift: SpeciesLift, local: dict[str, Path], on_bytes: Callable[[int], None] | None = None) -> Callable[[str], tuple[Path, bool]]:
    """`prepare_species_lift`'s `file_for`: a file given in `local` (by build, or `"chain"`) is used as it
    is; otherwise it is fetched into the species' liftover folder, checked against its pinned SHA-256, and
    deleted once used."""
    folder = get_cache_dir() / "liftover" / lift.species_id

    def file_for(what: str) -> tuple[Path, bool]:
        if what in local:
            return local[what], False
        if what == "chain":
            return download(lift.chain.url, folder / lift.chain.file_name, sha256=lift.chain.sha256), True
        source = lift.source_fasta if what == lift.source_build else lift.target_fasta
        return download(source.url, folder / source.url.rsplit("/", 1)[1], sha256=source.sha256, on_progress=on_bytes), True

    return file_for


def prepare_species_lift(
    lift: SpeciesLift,
    inputs: SpeciesLiftInputs,
    file_for: Callable[[str], tuple[Path, bool]],
    on_progress: Callable[[str], None] | None = None,
) -> PreparedSpeciesLift:
    """Put in place what `species_lift_problems(inputs)` lists, and nothing else: a second run does nothing.

    `file_for("chain")` and `file_for(<build>)` return the chain and each assembly's FASTA as fetched (plain
    or gzipped), with whether it is a temporary copy to delete once used.
    """
    say = on_progress or (lambda text: None)
    chain_written = False
    if not inputs.chain.is_file():
        chain, temporary = file_for("chain")
        kept, dropped = named_chain(chain, inputs.chain, lift.species_id, lift.target_build)
        say(f"chain {inputs.chain.name}: {kept} chains between chromosomes kept, {dropped} on a scaffold left out")
        if temporary:
            chain.unlink(missing_ok=True)
        chain_written = True
    added: list[str] = []
    for build in (lift.source_build, lift.target_build):
        if build in _collections(inputs.reference):
            continue
        fasta, temporary = file_for(build)
        reduced = inputs.reference.parent / f"{build}.chromosomes.fa"
        say(f"adding {build} to the reference store {inputs.reference} from {fasta.name}")
        with start_action(action_type="species_liftover_store_add", build=build, fasta=str(fasta)):
            written = chromosomes_fasta(fasta, reduced, lift.species_id, build)
            if not written:
                reduced.unlink(missing_ok=True)
                raise ValueError(f"{fasta.name} holds no chromosome of {build} by its accession; it is not that assembly's FASTA")
            just_vcf.ReferenceStore.open(inputs.reference).add_fasta(reduced, assembly_label=build)
        reduced.unlink(missing_ok=True)
        if temporary:
            fasta.unlink(missing_ok=True)
        added.append(build)
    left = species_lift_problems(inputs)
    if left:
        raise ValueError("; ".join(left))
    return PreparedSpeciesLift(inputs=inputs, chain_written=chain_written, builds_added=added)


def lift(loaded: "just_vcf.Loaded", inputs: SpeciesLiftInputs) -> tuple["just_vcf.Loaded", dict]:
    """`loaded` (a file this app decided is on `inputs.source_build`) lifted to `inputs.target_build`, and
    the record of what the lift did, for the facet record.

    The facet is given the source build as its stated label first, so just-vcf reads REF from that
    collection; a row whose REF disagrees with it is left behind (`source_ref_mismatch`), never lifted on
    the file's word. The lifted REF is the target sequence's own.
    """
    held = _collections(inputs.reference)
    store = just_vcf.ReferenceStore.open(inputs.reference)
    labelled = loaded.model_copy(update={"facets": loaded.facets.with_columns(
        pl.lit(inputs.source_build).alias("assembly_label"),
        pl.lit("stated").cast(just_vcf_schema.FACETS["assembly_label_basis"]).alias("assembly_label_basis"),
    )})
    chain = just_vcf.read_chain(inputs.chain)
    resolved = just_vcf.resolve_ref(labelled, store, collection=held[inputs.source_build])
    lifted = just_vcf.liftover(resolved, chain, store, target=held[inputs.target_build])
    rows_in = loaded.calls.select(pl.len()).collect().item()
    rows_lifted = lifted.loaded.calls.select(pl.len()).collect().item()
    source_checks = dict(resolved.calls.group_by("ref_check").len().collect().iter_rows())
    record = {
        "chain": inputs.chain.name,
        "chain_sha256": file_sha256(inputs.chain),
        "rows_in": rows_in,
        "rows_lifted": rows_lifted,
        "unlifted_reasons": dict(lifted.reasons),
        # The file's REF against the source assembly, by just-vcf's check (`not_run`: a contig the store
        # does not hold, a scaffold). On the target, a lifted row's REF is the target sequence's own; a row
        # whose alleles hold no such base is left behind (`ref_mismatch_after_lift`).
        "source_ref_check": {str(check): count for check, count in source_checks.items()},
        # just-vcf's own account of the lift (rows swapped onto the target's REF, complemented, re-anchored,
        # moved to another chromosome), each line cut to a length a record can carry.
        "notes": [note[:NOTE_CHARS] for note in lifted.loaded.warnings],
    }
    return lifted.loaded, record


def unsupported_build_reason(species_id: str, build: str) -> str:
    """Why a file on `build` is not analysed, said for the person: which build the species is analysed on,
    and whether a conversion exists and only its inputs are missing."""
    found = SPECIES_BY_ID[species_id]
    target = analysis_build(species_id)
    listed = lift_for(species_id, build)
    if listed is None:
        return (
            f"this file is on {build}, which is not supported: the analysis build for {found.common_name} is "
            f"{target}, and there is no conversion from {build} to it here. It is never read on {build}"
        )
    return (
        f"this file is on {build} and must be converted to {target}, the analysis build for "
        f"{found.common_name}"
    )
