"""A genotype file read, quality-filtered and written as the normalized parquet every annotation path reads.

`normalize_vcf` is the whole of `user_vcf_normalized`'s work, without Dagster, so tests and scripts run
the same code the asset runs. The file is read by just-vcf (`just_vcf.load`), which spills its rows under
`JUST_VCF_CACHE_DIR` (set to `<cache>/just-vcf` here when unset). Four files are written into the output
directory, each through a temp name replaced at the end:

- the normalized parquet (`NORMALIZED_PARQUET_NAME`), in the frame every consumer reads (below);
- `restoration.FILTERED_OUT_SITES_NAME`, the positions of the records the quality filter dropped
  (restoration must not read them as absent);
- `restoration.FILTERED_OUT_CALLS_NAME`, those dropped records themselves with the caller's numbers (QUAL,
  FILTER, GT, GQ, DP, AD), for a page to say what was set aside; never read as calls;
- `restoration.VCF_FACET_NAME`, what just-vcf says about the file (build, callset type, what an absent
  position means, the fields it dropped), which the engine reads before restoring anything.

The build is decided here and nowhere else (`build_action`), from just-vcf's facet: a GRCh38 file is read
as it is, a GRCh37 file is lifted to GRCh38 (`just_vcf.resolve_ref`, then `just_vcf.liftover` through
`LiftoverInputs`), and any other build is refused with its reason (`UnsupportedBuildError`). **Nothing is
read as GRCh38 on trust** (GitHub issue 57): a human file's rows are counted against a shipped table of
common variants with their place on both builds (`build_from_rows`), and the record keeps the counts
(`build_from_rows`). A file whose header names no build takes the build its rows tell (GRCh38 read as it
is, with `assembly_label_by: "just-dna-lite"`; GRCh37 lifted like a labelled one) and is refused when they
do not settle it; a file whose header and rows name different builds is refused, naming both. A chip
export's own table and a file of another species do not take this check: the first is placed by
`just_vcf.resolve_ref`, the second by its species' assemblies or, for a species without a table, kept as
written and never analysed. A lifted sample's facet record
says so (`lifted_from`), and restoration stays off for it: a row the chain could not carry leaves a hole
that restoration would read as a reference call. The lift path does not run `just_vcf.normalize`, which
splits multi-allelic sites: the frame's `genotype` is the site's called alleles, and a split site reads
its `0` as REF where it is the other ALT (the fault `rejoin_split` undoes).

**A sample of another species** (`species`, one `species_assemblies` has a table for: dog, cat, cow, horse,
mouse) takes none of that path. just-vcf names human assemblies only, so its label is null for such a file,
and a null label read as GRCh38 is what this must never be: the assembly is named from the header's chromosome
lengths against the species' own assemblies, else from the reference file the header itself names, else from
the assembly the sample's details state (`species_assemblies.decide_build`), and a file whose assembly cannot
be named is refused. It is never lifted. A file whose chromosomes just-vcf renamed to another's (bare `23`
read as PLINK's X) is read again from a copy that names them apart (`rewrite_contigs`, removed afterwards);
a chromosome it left its `chr` on, or one named by its sequence accession (`NC_058368.1`), is written by the
species' own name; a file none of whose contigs is a chromosome of the species is refused, naming them. The
facet record then carries `species`, our `assembly_label` with `assembly_label_by: "just-dna-lite"`,
`assembly_known_from` (`contig_lengths`, `caller_reference` or `declared`), `contigs_renamed`,
`contigs_rewritten_before_reading` and `contigs_unmapped`. The other way round, a human sample (or one of no
stated species) whose header names a dog's assembly is refused, not read as GRCh38.

**A genotyping-chip export** (23andMe, AncestryDNA: `input_formats.TESTED_CHIP_FORMATS`; just-vcf's facet says
`callset_type: array`) is read by the same `just_vcf.load` and ends as the same frame, with three differences
(`_chip_calls`). It states no REF, so `just_vcf.resolve_ref` reads each position's from the reference store
(the lift's own, so `prepare-liftover` must have run even for a GRCh38 export) and names the alternate alleles
from the letters; a GRCh37 export is then lifted like any GRCh37 file. **A genotype equal to the reference is
kept as a row** (`alt` is `""`, `GT` is `0/0`, `genotype` the reference letter twice): on a chip it is a
result the chip read, and the engine matches a module's reference row against it as `called`. Rows the chip
gave no result at (`--`, `0 0`), rows just-vcf could not read (an `I`/`D` indel code without the chip's
manifest, a contig the build's label cannot vouch for) and rows a mixed-strand export withholds are left out
and counted; several probes at one position are one row when they agree and no row when they do not (those
go to the dropped records as `CONFLICTING_PROBES_FILTER`). A chip states no FILTER, depth or quality: the
FILTER list is not applied to it, and the thresholds judge only what a record states (`unstated_metrics`).
The facet record says `input_kind: "chip"` and carries the counts under `chip`; restoration reads the kind
(`restoration.chip_refusal`) and is off: a position the file does not list was not tested.

**A file of several samples** is refused with their names (`MultiSampleVcfError`) unless `vcf_sample` names
the one to read; none is taken silently.

The frame: `chrom` canonical (`MT` for the mitochondrion, `chr` gone from the primary contigs), `start`
and `end` UInt32 and 1-based, `rsid` the IDs joined with `;`, `ref` as the file wrote it, `alt` the ALTs
joined with `|` (a gVCF's `<NON_REF>` is `<*>`), `qual` Float64, `filter` joined with `;` (`""` for
`.`), `GT` as the file wrote it (rebuilt from the call where VCF 4.4+ withholds it), `GQ`, `DP` (FORMAT
only), `PS`, `AD`, and `genotype`, the called alleles sorted.
"""
import gzip
import json
import tempfile
from pathlib import Path
from typing import Callable

import just_vcf
import polars as pl
from just_vcf import schema as just_vcf_schema
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.build_from_rows import BuildFromRows, count_hits, read_build_sites, settle_build
from just_dna_pipelines.annotation.builds import (
    LABELLED_BY_US,
    LIFTABLE_BUILDS,
    TARGET_BUILD,
    ContigNamesError,
    UnsupportedBuildError,
)
from just_dna_pipelines.annotation.liftover import (
    STORE_BUILDS,
    LiftoverInputs,
    ensure_just_vcf_cache_dir,
    liftover_problems,
)
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_CALLS_NAME,
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
)
from just_dna_pipelines.annotation.run_progress import report_progress
from just_dna_pipelines.annotation.species_liftover import (
    SpeciesLiftInputs,
    default_species_lift_inputs,
    lift as lift_species,
    lift_for,
    species_lift_problems,
    unsupported_build_reason,
)
from just_dna_pipelines.annotation.species_assemblies import (
    KNOWN_FROM_WORDS,
    analysis_build,
    same_sequences,
    PLINK_CODES,
    NotATextVcf,
    chrom_renames,
    conflated_contigs,
    contigs_to_rewrite,
    decide_build,
    has_table,
    known_builds,
    reference_statements,
    rewrite_contigs,
    species_of_header,
    unmapped_contigs,
)
from just_dna_pipelines.input_formats import (
    ARRAY_CALLSET,
    CHIP_ABSENCE_WORDS,
    INPUT_FORMAT_KEY,
    INPUT_KIND_KEY,
    TESTED_CHIP_FORMATS,
    InputKind,
    UnsupportedInputError,
    describe_unreadable,
)
from just_dna_pipelines.module_config import QualityFilters, build_quality_filter_expr
from just_dna_pipelines.species import HUMAN_ID, SPECIES_BY_ID, SpeciesMatch, resolve_species

NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"

#: The command that puts the lift's inputs in place (`just_dna_lite.cli`).
PREPARE_LIFTOVER_COMMAND = "uv run pipelines prepare-liftover"


def waits_for_conversion_data(reason: str | None) -> bool:
    """Whether a reading failed only because the human conversion data is not here, by the command its refusal names
    (the refusals of 0.3.30 and older name it too). Another species' command ends in `--species`: the app's button does
    not fetch that."""
    return PREPARE_LIFTOVER_COMMAND in (reason or "") and f"{PREPARE_LIFTOVER_COMMAND} --species" not in (reason or "")

#: Of a lift's rows, the share that must arrive: under it the file is refused, because a lift that carries
#: next to nothing (rows named by accession, which just-vcf cannot place on the source assembly) would leave
#: a sample that looks analysed and holds almost none of its calls.
MIN_LIFTED_SHARE = 0.5


#: The letters a chip export writes for an insertion or a deletion in place of bases.
CHIP_INDEL_CODES = ("D", "I")

#: The `filter` text of a chip position whose probes disagree, in the dropped records (`FILTERED_OUT_CALLS_NAME`).
CONFLICTING_PROBES_FILTER = "conflicting_chip_probes"

#: just-vcf's family of a table of genotypes at fixed sites (`just_vcf.formats.spec.Family.GENOTYPE_TABLE`).
GENOTYPE_TABLE_FAMILY = "genotype_table"


class MultiSampleVcfError(ValueError):
    """The file holds several samples and none was named to read (`normalize_vcf`'s `vcf_sample`)."""


class SeveralPeopleError(MultiSampleVcfError):
    """The file's columns are several callers' by its header, and they are not shown to be one person's."""


class EmptyCallsetError(ValueError):
    """Nothing of the file could be read as a call: a failure, never an empty genome."""


#: A file of two callers' columns is read as one person's only when the columns agree like one person's.
#: Measured as the share of positions both columns hold where they state the same record and genotype
#: (2026-12-25, through this code): the five Harvard Personal Genome Project files with both columns filled
#: (freeBayes and VarScan2 on one person's reads) 0.921 to 0.926, over 4.45 to 4.62 million shared positions each;
#: files made of two Genome in a Bottle people under the same header (chromosome 20), a son and his father 0.723
#: over 66,031 positions, two unrelated spouses 0.626 over 54,440. A parent and child, the closest pair that is not
#: one person, sits 0.2 under one person; the floor is between them.
ONE_PERSON_MIN_CONCORDANCE = 0.85
#: Fewer shared positions than this show nothing either way, and the file is refused.
ONE_PERSON_MIN_SHARED = 1000
#: Column names that say a pair is a tumour and its normal: one person, and never one genome.
_TUMOUR_NORMAL = ("tumor", "tumour", "normal", "somatic", "germline")
#: FILTER of a record set aside because the file's two callers state another record or genotype at its position.
CALLER_CONFLICT_FILTER = "CallerConflict"


#: Where a person names the sample column of a several-sample file; every one saves it in the sample's details.
HOW_TO_NAME_A_SAMPLE = (
    "Name the one to read: `pipelines annotate FILE --vcf-sample NAME`, `vcf_samples` (sample to name) in the "
    "MCP's start_annotation or in POST /api/annotations, or `vcf_sample` in the sample's details "
    "(PATCH /api/samples/USER/SAMPLE/details). Or add a file that holds that one sample."
)


#: What a person following a normalization sees go by: reading, the build, the quality filter, and the counting of what
#: is there, which the worker does right after (``lite_mcp.normalize_worker``).
PROGRESS_STEPS = 4


def sample_names(vcf_path: Path) -> list[str]:
    """The sample columns of a several-sample file, or [] where just-vcf cannot list them (a format other
    than VCF): the refusal is then made without the names, never replaced by this lookup's own error."""
    try:
        return list(just_vcf.vcf_samples(vcf_path))
    except just_vcf.UnsupportedFormatError:
        return []


#: How many unmapped contig names a facet record and a refusal list by name; the count is always whole.
UNMAPPED_NAMES_SHOWN = 12


def build_action(assembly_label: str) -> str:
    """`"read"` for a file on `TARGET_BUILD`, `"lift"` for one lifted to it; raises for any other build.

    The label is a build that is known: just-vcf's from the header, or the one the rows told
    (`_human_build`). A file whose build is not known has no action here; it is never read as `TARGET_BUILD`.
    """
    if assembly_label == TARGET_BUILD:
        return "read"
    if assembly_label in LIFTABLE_BUILDS:
        return "lift"
    raise UnsupportedBuildError(
        f"the file is on {assembly_label} (just-vcf, from its contig lengths), and only {TARGET_BUILD} "
        f"is annotated; {', '.join(sorted(LIFTABLE_BUILDS))} is lifted to it, {assembly_label} is not"
    )

# The facet fields kept beside the parquet. `absence_means` gates restoration (hf_logic); the rest is
# provenance for the run's metadata and the liftover that will read `assembly_label`.
_FACET_FIELDS = (
    "assembly_label",
    "assembly_label_basis",
    "callset_type",
    "absence_means",
    "caller",
    "caller_version",
    "vcf_version",
    "dropped_fields",
)


class NormalizationResult(BaseModel):
    """What `normalize_vcf` wrote and counted."""

    input_format: str | None = None
    input_kind: InputKind = "sequencing"
    chip: dict = Field(default_factory=dict)

    output_path: Path
    filtered_out_path: Path
    filtered_out_calls_path: Path
    facet_path: Path
    row_count: int
    rows_before_filter: int | None = None
    filtered_out_sites: int = 0
    split_rows_flagged: int = 0
    split_rows_left_as_written: int = 0
    reference_rows_folded: int = 0
    reference_blocks: int = 0
    lifted_from: str | None = None
    species_id: str | None = None
    assembly_known_from: str | None = None
    contigs_renamed: dict[str, str] = Field(default_factory=dict)
    contigs_rewritten: dict[str, str] = Field(default_factory=dict)
    contigs_unmapped: int = 0
    caller_conflict_sites: int = 0
    rows_lifted: int | None = None
    unlifted_reasons: dict[str, int] = Field(default_factory=dict)
    facet: dict = Field(default_factory=dict)
    # What the rows said of the build (`build_from_rows.BuildFromRows`); empty where the check does not run.
    build_from_rows: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def _gt_text() -> pl.Expr:
    """GT as the file wrote it, else rebuilt from the call (VCF 4.4+, and rows rejoined from a split).

    The separator is the second slot's phase; a haploid call has none. A missing allele is `.`.
    """
    alleles = pl.col("gt").list.eval(pl.element().cast(pl.String).fill_null("."))
    separator = (
        pl.when(pl.col("phased").list.get(1, null_on_oob=True).fill_null(False))
        .then(pl.lit("|"))
        .otherwise(pl.lit("/"))
    )
    return pl.coalesce(pl.col("source_gt"), alleles.list.join(separator))


def _frame(calls: pl.LazyFrame) -> pl.LazyFrame:
    """just-vcf's `calls` in the frame every consumer of the normalized parquet reads."""
    return calls.select(
        pl.col("chrom"),
        pl.col("pos").alias("start"),
        pl.col("end_pos").alias("end"),
        pl.col("ids").list.join(";").fill_null("").alias("rsid"),
        # A lifted row has no `source_ref` (just-vcf nulls it): its REF is the target's, read by the lift.
        pl.coalesce(pl.col("source_ref"), pl.col("ref")).alias("ref"),
        pl.col("alts").list.join("|").alias("alt"),
        pl.col("qual").cast(pl.Float64),
        pl.col("filters").list.join(";").fill_null("").alias("filter"),
        _gt_text().alias("GT"),
        pl.col("gq").cast(pl.Int32).alias("GQ"),
        pl.col("dp").cast(pl.Int32).alias("DP"),
        # One phase set per record: the phased slots share it (VCF's PS is per sample, not per slot).
        pl.col("phase_sets").list.drop_nulls().list.first().cast(pl.Int64, strict=False).alias("PS"),
        pl.col("ad").cast(pl.List(pl.Int32)).alias("AD"),
        pl.col("gt_alleles").list.drop_nulls().list.sort().alias("genotype"),
    )


_SITE = ["chrom", "start", "ref"]


def _fold_reference_rows(path: Path, compression: str) -> int:
    """One row for a site a split file states as reference once per ALT, and how many rows went.

    `A>G,T 0/0` split one row per ALT is two `0/0` rows. No ALT is called, so just-vcf flags neither as split and
    `rejoin_split` leaves both, and each then matched a module's row: one result shown and counted twice (the
    model reviewer, 2026-12-29). Only rows whose every called letter is their own REF are folded, never a row that
    calls an ALT. The site keeps its place in the file, its ALTs joined, and the lowest quality, GQ and depth any of
    its rows states; the read counts per allele are dropped, since each row counts another pair.
    """
    schema = pl.scan_parquet(path).collect_schema()
    genotype = pl.col("genotype")
    reference = (genotype.list.n_unique() == 1) & (genotype.list.first() == pl.col("ref"))
    rows = pl.scan_parquet(path).with_columns(_copies=genotype.list.len())
    site = [*_SITE, "_copies"]
    repeated = rows.filter(reference).group_by(site).len().filter(pl.col("len") > 1).collect()
    if repeated.is_empty():
        return 0
    marked = rows.with_row_index("_row").join(repeated.lazy().select(*site, _repeated=pl.lit(True)), on=site, how="left")
    fold = reference & pl.col("_repeated").is_not_null()
    joined, lowest = {"alt": "|", "rsid": ";"}, ["_row", "qual", "GQ", "DP"]
    folded = (
        marked.filter(fold).sort("_row").group_by(site, maintain_order=True)
        .agg(*(pl.col(c).filter(pl.col(c) != "").unique(maintain_order=True).str.join(sep) for c, sep in joined.items()),
             pl.col(lowest).min(),
             pl.col([c for c in schema if c not in {*site, "AD", *joined, *lowest}]).first())
        .with_columns(AD=pl.lit(None, dtype=schema["AD"]))
    )
    temp = path.with_name(f"{path.name}.folded")
    kept = marked.filter(~fold).select("_row", *schema)
    pl.concat([kept, folded.select("_row", *schema)]).sort("_row").drop("_row").sink_parquet(temp, compression=compression)
    temp.replace(path)
    return int(repeated["len"].sum()) - repeated.height


def normalize_vcf(
    vcf_path: Path,
    filters: QualityFilters,
    output_dir: Path,
    run_tag: str,
    compression: str = "zstd",
    liftover: LiftoverInputs | None = None,
    species: str | None = None,
    stated_build: str | None = None,
    vcf_sample: str | None = None,
    species_liftover: SpeciesLiftInputs | None = None,
    build_sites: Path | None = None,
) -> NormalizationResult:
    """Read `vcf_path`, filter it by `filters`, and write the normalized parquet into `output_dir`.

    A file written one row per ALT (`bcftools norm -m-`) is rejoined into its sites first
    (`just_vcf.rejoin_split`): in a split row a `0` can mean another ALT, so its genotype is read only
    from the site. `run_tag` names the temp files (two runs of one sample can overlap, and a shared temp
    name made one read the other's half-written file). The last replace wins. A GRCh37 file is lifted
    through `liftover`, and refused without it (`build_action`).

    `species` is the sample's species as its details give it (free text, `species.resolve_species`; none is
    human) and `stated_build` the assembly they state. For a species with an assembly table the build is
    `_species_build`'s, never `build_action`'s; see the module's docstring. `vcf_sample` names the sample
    column to read in a file of several. `species_liftover` are the inputs of the species' own lift to its
    analysis build (default: where `prepare-liftover --species` puts them). `build_sites` is the table a human
    file's build is told from (default: the shipped one, `build_from_rows.BUILD_SITES_PATH`).
    """
    report_progress(0, PROGRESS_STEPS, "steps", "Reading the file")
    ensure_just_vcf_cache_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    sample = resolve_species(species)
    loaded, flagged, left_as_written, one_person = _load(vcf_path, vcf_sample)
    rewritten: dict[str, str] = {}
    renamed = _to_rewrite(sample, loaded)
    if not renamed:
        return _write(vcf_path, loaded, flagged, left_as_written, sample, rewritten, filters, output_dir, run_tag,
                      compression, liftover, stated_build, species_liftover, build_sites, one_person)
    # just-vcf merged some of the file's chromosomes into others (bare `23` read as X), or keeps a bare `27` apart from
    # the reference's `chr27`: read it again from a copy that writes those names with a prefix. The copy lies beside the output and is removed whatever happens.
    copy_path = output_dir / f".contigs.{run_tag}.vcf"
    try:
        _rewrite(vcf_path, copy_path, renamed)
        rewritten = {name: f"chr{name}" for name in renamed}
        loaded, flagged, left_as_written, one_person = _load(copy_path, vcf_sample)
        return _write(vcf_path, loaded, flagged, left_as_written, sample, rewritten, filters, output_dir, run_tag,
                      compression, liftover, stated_build, species_liftover, build_sites, one_person)
    finally:
        copy_path.unlink(missing_ok=True)


def _rewrite(vcf_path: Path, copy_path: Path, names: list[str]) -> None:
    """`rewrite_contigs`, with a BCF's refusal said as what it is for the sample: chromosomes not kept apart."""
    try:
        rewrite_contigs(vcf_path, copy_path, names)
    except NotATextVcf as binary:
        raise ContigNamesError(
            f"just-vcf does not read this file's chromosomes {', '.join(names)} as this species' own, and they "
            f"could not be renamed to keep them apart: {binary}"
        ) from binary


def _load(vcf_path: Path, vcf_sample: str | None) -> tuple["just_vcf.Loaded", int, int, dict | None]:
    """The file as just-vcf reads it, its split rows rejoined: `(loaded, rows flagged, rows left as written,
    what showed several callers' columns to be one person's)`.

    A file just-vcf reads as several callers' facets is one genome only as `_callers_of_one_person` allows.
    """
    try:
        loaded = just_vcf.load(vcf_path, sample=vcf_sample)
    except just_vcf.UnsupportedFormatError as unknown:
        # Not a genotype file just-vcf reads: the sentence a person is shown, never the library's own error.
        raise UnsupportedInputError(describe_unreadable(vcf_path)) from unknown
    except just_vcf.MultiSampleError as refused:
        names = sample_names(vcf_path)
        held = f"{len(names)} samples ({', '.join(names)})" if names else "several samples"
        raise MultiSampleVcfError(
            f"{vcf_path.name} holds {held}"
            + (f", and {vcf_sample!r} is not one of them" if vcf_sample else "")
            + f". One genome is read at a time, and none is taken by its position in the file. {HOW_TO_NAME_A_SAMPLE}"
        ) from refused
    loaded, one_person = _callers_of_one_person(loaded, vcf_path, vcf_sample)
    flagged = loaded.calls.filter(pl.col("split_signal").is_not_null()).select(pl.len()).collect().item()
    left_as_written = 0
    if flagged:
        loaded = just_vcf.rejoin_split(loaded)
        left_as_written = (
            loaded.calls.filter(pl.col("split_signal").is_not_null()).select(pl.len()).collect().item()
        )
    return loaded, flagged, left_as_written, one_person


def _assembly_label(loaded: "just_vcf.Loaded") -> str | None:
    """The assembly just-vcf names for the file. A file of several caller facets must name one."""
    labels = loaded.facets.select(pl.col("assembly_label").unique()).collect().to_series().to_list()
    if len(labels) > 1:
        raise UnsupportedBuildError(
            f"the file's callers are on different assemblies ({', '.join(sorted(str(x) for x in labels))}); "
            "one file is read on one assembly"
        )
    return labels[0] if labels else None


def _fold_absence(statements: list[str | None]) -> str | None:
    """What an absent position means in a file of several caller facets: their one answer, `blocks` when any
    facet moved reference blocks out of its calls (restoration then stays off), else `unknown`."""
    distinct = set(statements)
    if len(distinct) == 1:
        return statements[0]
    return "blocks" if "blocks" in distinct else "unknown"


def _facet(loaded: "just_vcf.Loaded") -> dict:
    """The facet record kept beside the parquet (`_FACET_FIELDS`).

    just-vcf reads one person's file written by two callers and merged (the Personal Genome Project's freeBayes
    and VarScan2 files) as one facet per caller, each holding the records that caller's genotype was kept for.
    The parquet is the file's records, all of them, so the record is the facet with the most calls, with every
    caller named, `absence_means` folded over the facets (`_fold_absence`) and each facet listed under
    `caller_facets`. Reading the first facet alone crashed on such a file (`.item()` on two rows).
    """
    rows = loaded.facets.select("facet_id", *_FACET_FIELDS).collect().rows(named=True)
    clean = [{k: (list(v) if isinstance(v, (list, tuple)) else v) for k, v in row.items()} for row in rows]
    if len(clean) == 1:
        clean[0].pop("facet_id")
        return clean[0]
    counts = dict(loaded.calls.group_by("facet_id").len().collect().iter_rows())
    clean.sort(key=lambda row: (-counts.get(row["facet_id"], 0), str(row["caller"])))
    record = {k: v for k, v in clean[0].items() if k != "facet_id"}
    record["absence_means"] = _fold_absence([row["absence_means"] for row in clean])
    record["caller"] = " + ".join(dict.fromkeys(str(row["caller"]) for row in clean))
    record["caller_facets"] = [
        {"caller": row["caller"], "caller_version": row["caller_version"], "callset_type": row["callset_type"],
         "absence_means": row["absence_means"], "calls": counts.get(row["facet_id"], 0)}
        for row in clean
    ]
    return record


def _only_facets(loaded: "just_vcf.Loaded", facet_ids: list[str]) -> "just_vcf.Loaded":
    """`loaded` with the named facets alone, and their rows."""
    return loaded.model_copy(update={
        "facets": loaded.facets.filter(pl.col("facet_id").is_in(facet_ids)),
        "calls": loaded.calls.filter(pl.col("facet_id").is_in(facet_ids)),
        "blocks": loaded.blocks.filter(pl.col("facet_id").is_in(facet_ids)),
    })


def _genotype_columns(vcf_path: Path) -> int | None:
    """How many genotype columns the file's first record holds, or None where it cannot be read as text.

    Some Harvard Personal Genome Project files name two samples on the header line and write one genotype
    column: the records, not the header, say how many genotypes a record carries.
    """
    try:
        with (gzip.open(vcf_path, "rt", encoding="utf-8", errors="replace") if _is_gzip(vcf_path)
              else vcf_path.open(encoding="utf-8", errors="replace")) as handle:
            for line in handle:
                if line.strip() and not line.startswith("#"):
                    return max(len(line.rstrip("\n").split("\t")) - 9, 0)
    except (OSError, EOFError):
        return None
    return None


def _is_gzip(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(2) == b"\x1f\x8b"


_POSITION = ("chrom", "pos")


def _records(calls: pl.LazyFrame) -> pl.LazyFrame:
    """`calls` with what makes two callers' records of one position the same statement: REF, ALTs, genotype."""
    return calls.with_columns(
        pl.col("alts").cast(pl.List(pl.String)).list.join(",").fill_null("").alias("_alts"),
        pl.col("gt_alleles").cast(pl.List(pl.String)).list.drop_nulls().list.sort().list.join("/").fill_null("").alias("_genotype"),
    )


_STATEMENT = ("chrom", "pos", "ref", "_alts", "_genotype")


def _shared_positions(first: pl.LazyFrame, second: pl.LazyFrame) -> tuple[pl.LazyFrame, pl.LazyFrame]:
    """`(shared, conflicting)` positions of two callers' records (`_records`), each `chrom`, `pos`.

    A shared position is in agreement when each caller's records there are the other's, record for record with
    the same genotype; any other shared position is a conflict: another genotype, or another spelling of the
    change (a second row at the position, neither the other's duplicate).
    """
    shared = first.select(_POSITION).unique().join(second.select(_POSITION).unique(), on=list(_POSITION), how="inner", nulls_equal=True)
    unmatched = pl.concat([
        first.join(second.select(_STATEMENT).unique(), on=list(_STATEMENT), how="anti", nulls_equal=True).select(_POSITION),
        second.join(first.select(_STATEMENT).unique(), on=list(_STATEMENT), how="anti", nulls_equal=True).select(_POSITION),
    ]).unique()
    return shared, unmatched.join(shared, on=list(_POSITION), how="inner", nulls_equal=True)


def _callers_of_one_person(
    loaded: "just_vcf.Loaded", vcf_path: Path, vcf_sample: str | None
) -> tuple["just_vcf.Loaded", dict | None]:
    """`loaded` as the one genome to read with what showed it to be one person's (None for one facet, or one
    column chosen by name), or a refusal.

    just-vcf reads a vcf-merge of a freeBayes and a VarScan2 file as one facet per caller, by the header alone.
    The Harvard Personal Genome Project publishes one person's two callers that way; the same header describes a
    father's freeBayes file merged with a mother's VarScan2 file, which put together would be a person who never
    existed. So:

    * a named sample (`vcf_sample`) is that column alone, never a merge;
    * records that hold one genotype column are one person's by the file's own layout;
    * two columns are one person's when they agree like one person's at the positions both hold
      (`ONE_PERSON_MIN_CONCORDANCE` over at least `ONE_PERSON_MIN_SHARED` positions), and are refused otherwise,
      as are three or more callers and a column pair named as a tumour and its normal.
    """
    facets = loaded.facets.select("facet_id", "sample", "caller").collect().rows(named=True)
    if len(facets) == 1:
        return loaded, None
    names = [str(f["sample"]) for f in facets]
    listed = sample_names(vcf_path) or list(dict.fromkeys(names))
    held = f"{vcf_path.name} holds the columns {', '.join(listed)}, which its header gives to {len(facets)} callers"
    if vcf_sample is not None:
        chosen = [f["facet_id"] for f in facets if f["sample"] == vcf_sample]
        if not chosen:
            raise MultiSampleVcfError(f"{held}, and {vcf_sample!r} is not one of them. {HOW_TO_NAME_A_SAMPLE}")
        if len(chosen) == 1:
            return _only_facets(loaded, chosen), None
    columns = _genotype_columns(vcf_path)
    if len(facets) > 2 or (columns or 0) > 2:
        raise SeveralPeopleError(f"{held}. Only two callers' columns of one person are read together. {HOW_TO_NAME_A_SAMPLE}")
    if len(set(names)) == 1 or columns == 1:
        return loaded, {"basis": "one genotype column"}
    if any(word in name.lower() for name in names for word in _TUMOUR_NORMAL):
        raise SeveralPeopleError(f"{held}, named as a tumour and its normal: never one genome. {HOW_TO_NAME_A_SAMPLE}")
    records = _records(loaded.calls)
    first, second = (records.filter(pl.col("facet_id") == f["facet_id"]) for f in facets)
    shared, conflicting = _shared_positions(first, second)
    n_shared = shared.select(pl.len()).collect().item()
    n_agree = n_shared - conflicting.select(pl.len()).collect().item()
    share = n_agree / n_shared if n_shared else None
    if n_shared < ONE_PERSON_MIN_SHARED:
        raise SeveralPeopleError(
            f"{held}. They hold {n_shared} positions in common, too few to show that the columns are one "
            f"person's (at least {ONE_PERSON_MIN_SHARED}). {HOW_TO_NAME_A_SAMPLE}")
    if share < ONE_PERSON_MIN_CONCORDANCE:
        raise SeveralPeopleError(
            f"{held}. At the {n_shared} positions both hold they state the same record and genotype in "
            f"{share:.1%}: two callers on one person agree in {ONE_PERSON_MIN_CONCORDANCE:.0%} or more, so these are "
            f"read as different people (or different tissues) and are not put together. {HOW_TO_NAME_A_SAMPLE}")
    return loaded, {"basis": "the columns agree", "shared_positions": n_shared, "same_record_and_genotype": n_agree,
                    "share": round(share, 4), "floor": ONE_PERSON_MIN_CONCORDANCE}


def _one_callset(loaded: "just_vcf.Loaded") -> tuple[pl.LazyFrame, pl.LazyFrame | None, dict | None]:
    """`(calls, set aside, record)`: the file's calls with each position's statement once, the records set
    aside because its two callers disagree, and what was counted (the last two None for a file of one facet).

    In the two-column layout each caller's facet holds its own record at a position both found, so the facets
    put together carried it twice: five of the 43 Harvard genomes came out with 9.6 to 9.8 million rows where
    4.9 million records were called, and a module position then matched two rows. Where the two state the same
    record and genotype the facet with the most calls keeps it. Where they do not (another genotype, 7% of the
    shared positions in those files, or another spelling) neither is the person's established genotype: both are
    set aside into the dropped records under `CALLER_CONFLICT_FILTER`, as a DRAGEN `TargetedConflict` is, so
    the position is neither read nor inferred as reference. The rows are put back in position order.
    """
    ids = loaded.facets.select("facet_id").collect().to_series().to_list()
    if len(ids) == 1:
        return loaded.calls, None, None
    counts = dict(loaded.calls.group_by("facet_id").len().collect().iter_rows())
    callers = dict(loaded.facets.select("facet_id", "caller").collect().iter_rows())
    ordered = sorted(ids, key=lambda facet_id: (-counts.get(facet_id, 0), str(callers.get(facet_id))))
    records = _records(loaded.calls)
    first, second = (records.filter(pl.col("facet_id") == facet_id) for facet_id in ordered)
    shared, conflicting = _shared_positions(first, second)
    conflicting = conflicting.collect().lazy()
    n_shared = shared.select(pl.len()).collect().item()
    n_conflicting = conflicting.select(pl.len()).collect().item()
    both = pl.concat([first, second.join(shared, on=list(_POSITION), how="anti", nulls_equal=True)])
    kept = both.join(conflicting, on=list(_POSITION), how="anti", nulls_equal=True)
    set_aside = records.join(conflicting, on=list(_POSITION), how="inner", nulls_equal=True)
    # The file's own order of chromosomes, then position: the facets one after another broke it.
    order = {chrom: rank for rank, chrom in enumerate(
        loaded.calls.select(pl.col("chrom").unique(maintain_order=True)).collect().to_series().to_list())}
    rank = pl.col("chrom").replace_strict(order, default=len(order), return_dtype=pl.Int32)
    total = [rank, "pos", "ref", "_alts", "_genotype", "facet_id"]
    extra = ["_alts", "_genotype"]
    record = {"positions_two_callers_wrote": n_shared, "of_them_set_aside_as_conflicts": n_conflicting,
              "kept_from": callers.get(ordered[0])}
    return kept.sort(total).drop(extra), set_aside.sort(total).drop(extra), record


def _to_rewrite(sample: SpeciesMatch, loaded: "just_vcf.Loaded") -> list[str]:
    if not has_table(sample.species_id):
        return []
    contig_map = loaded.facets.select("contig_map").collect().row(0, named=True)["contig_map"]
    return contigs_to_rewrite(sample.species_id or "", contig_map or [])


def _rename_batch(renames: dict[str, str]) -> Callable[[pl.Series], pl.Series]:
    def rename(names: pl.Series) -> pl.Series:
        return names.cast(pl.String).replace(renames)
    return rename


def _write(
    vcf_path: Path,
    loaded: "just_vcf.Loaded",
    flagged: int,
    left_as_written: int,
    sample: SpeciesMatch,
    rewritten: dict[str, str],
    filters: QualityFilters,
    output_dir: Path,
    run_tag: str,
    compression: str,
    liftover: LiftoverInputs | None,
    stated_build: str | None,
    species_liftover: SpeciesLiftInputs | None,
    build_sites: Path | None,
    one_person: dict | None = None,
) -> NormalizationResult:
    """`normalize_vcf` from the loaded file on: the build, the frame, the filter and the four files."""
    output_path = output_dir / NORMALIZED_PARQUET_NAME

    report_progress(1, PROGRESS_STEPS, "steps", "Checking the genome build")
    input_format, input_kind, chip_table = _input_kind(vcf_path, loaded)
    if chip_table and has_table(sample.species_id):
        raise UnsupportedInputError(
            f"{vcf_path.name} is a genotyping-chip export ({input_format}), and the sample's species is "
            f"{SPECIES_BY_ID[sample.species_id or ''].label}: a chip export is read for a human sample only"
        )
    source_label = _assembly_label(loaded)
    lift: dict | None = None
    chip: dict = {}
    conflicting = pl.DataFrame()
    header = loaded.facets.select("header_contigs", "contig_map").collect().row(0, named=True)
    own_build: dict | None = None
    build_rows: BuildFromRows | None = None
    told_from_rows = False
    renames: dict[str, str] = {}
    unmapped: list[str] = []
    if has_table(sample.species_id):
        own_build = _species_build(sample, source_label, header, stated_build, reference_statements(vcf_path))
        # One analysis build per species: a file on an older one is on the same coordinates already
        # (`same_sequences`), is lifted, or is refused; never analysed on the old build.
        loaded, lift = _to_analysis_build(sample, own_build, loaded, species_liftover)
        source_label = own_build.get("lifted_from")
        chroms = loaded.calls.select(pl.col("chrom").unique()).collect().to_series().drop_nulls().to_list()
        renames = chrom_renames(sample.species_id or "", chroms, own_build["assembly_label"])
        unmapped = unmapped_contigs(sample.species_id or "", chroms, own_build["assembly_label"])
        _refuse_unreadable_contigs(sample, own_build["assembly_label"], chroms, unmapped)
    elif sample.species_id == HUMAN_ID and source_label is None:
        _refuse_another_species_file(sample, header)
    if chip_table:
        loaded, lift, chip, conflicting = _chip_calls(loaded, liftover, vcf_path.name)
        source_label = chip["stated_build"]
    elif own_build is None:
        header_label = source_label
        if sample.species_id == HUMAN_ID:
            source_label, build_rows = _human_build(loaded, header_label, build_sites)
        # A species without a table of assemblies (and without modules) has no check of its own: a file whose
        # header names a human build is treated as before, one that names none is kept as written.
        if source_label is not None and build_action(source_label) == "lift":
            report_progress(1, PROGRESS_STEPS, "steps", f"Converting from {source_label} to {TARGET_BUILD}")
            loaded, lift = _lift(loaded, source_label, liftover, labelled=header_label is not None)
        told_from_rows = header_label is None and source_label is not None
    facet = _facet(loaded)
    facet[INPUT_FORMAT_KEY] = input_format
    facet[INPUT_KIND_KEY] = input_kind
    if chip:
        facet["chip"] = chip
    if build_rows is not None:
        facet["build_from_rows"] = build_rows.model_dump()
    if told_from_rows and lift is None:
        # The header names no build and the rows told this one: the label is ours, and says so.
        facet["assembly_label"] = source_label
        facet["assembly_label_basis"] = "inferred"
        facet["assembly_label_by"] = LABELLED_BY_US
    blocks = loaded.blocks.select(pl.len()).collect().item()
    if lift is not None and own_build is None:
        facet["lifted_from"] = source_label
        facet["liftover"] = lift
    if own_build is not None:
        facet.update(own_build)
        facet["contigs_renamed"] = renames
        facet["contigs_rewritten_before_reading"] = rewritten
        # Scaffolds, and any name that is no chromosome of the species on this assembly: kept as written, on
        # no module's coordinates. The count is whole, the names the first few.
        facet["contigs_unmapped"] = {"count": len(unmapped), "names": unmapped[:UNMAPPED_NAMES_SHOWN]}

    calls, conflicts, caller_overlap = _one_callset(loaded)
    if caller_overlap is not None:
        facet["caller_overlap"] = {**caller_overlap, "one_person": one_person}
    lf = _frame(calls)
    conflicts_lf = (_frame(conflicts).with_columns(pl.lit(CALLER_CONFLICT_FILTER).alias("filter"))
                    if conflicts is not None else lf.head(0))
    spool: tempfile.TemporaryDirectory | None = None
    if conflicts is not None:
        # The two callers' rows are joined and sorted to get here, and what follows reads the frame six times
        # (the counts, the filter, the three files): written once and scanned, not joined and sorted each time.
        # A five-million-record file with both columns filled took 30 to 40 minutes without this.
        spool = tempfile.TemporaryDirectory(prefix=f".callers.{run_tag}.", dir=output_dir)
        lf.sink_parquet(str(Path(spool.name) / "kept.parquet"))
        conflicts_lf.sink_parquet(str(Path(spool.name) / "set_aside.parquet"))
        lf = pl.scan_parquet(str(Path(spool.name) / "kept.parquet"))
        conflicts_lf = pl.scan_parquet(str(Path(spool.name) / "set_aside.parquet"))
    if renames:
        # One batch at a time, as just-vcf maps its own names (`schema.canonical_chrom_expr`): a plain
        # `replace` with a mapping is one in-memory step of a streaming plan.
        lf, conflicts_lf = (frame.with_columns(
            pl.col("chrom").map_batches(_rename_batch(renames), return_dtype=pl.String, is_elementwise=True)
        ) for frame in (lf, conflicts_lf))
    rows_read = lf.select(pl.len()).collect().item()
    if rows_read + conflicts_lf.select(pl.len()).collect().item() == 0:
        raise EmptyCallsetError(
            f"{vcf_path.name}: none of its records could be read as a call"
            + (f" ({'; '.join(str(w) for w in loaded.warnings)[:600]})" if loaded.warnings else "")
            + ". An empty genome is not written: every position would then read as not called, or as reference."
        )
    report_progress(2, PROGRESS_STEPS, "steps", "Applying the quality filter")
    rows_before_filter: int | None = None
    # A chip export states no FILTER at all, so the FILTER list has nothing to judge there (a list without
    # "." would drop every row); the thresholds stay, and judge only what a record states.
    applied = filters.model_copy(update={"pass_filters": None}) if chip_table else filters
    filter_expr = build_quality_filter_expr(applied, lf.collect_schema().names())
    # `filter` keeps only rows where the expression is true, so a null verdict is a drop too.
    dropped_lf = lf.filter(~filter_expr.fill_null(False)) if filter_expr is not None else lf.head(0)
    if conflicting.height:
        # Positions whose probes disagree: read by the chip, and no result to trust. Kept with the dropped
        # records, so coverage says the position was read and not clearly, never that it was not tested.
        set_aside = _frame(conflicting.lazy()).with_columns(pl.lit(CONFLICTING_PROBES_FILTER).alias("filter"))
        dropped_lf = pl.concat([dropped_lf, set_aside], how="vertical_relaxed")
    # Records the file's two callers disagree on are dropped records too: never read, never inferred around.
    dropped_lf = pl.concat([dropped_lf, conflicts_lf], how="vertical_relaxed")
    caller_conflict_sites = conflicts_lf.select("chrom", "start").unique().select(pl.len()).collect().item()
    filtered_out_lf = dropped_lf.select("chrom", "start").unique().sort(["chrom", "start"])
    # The dropped records with the caller's numbers, for pages that say what was set aside. Every column is a
    # sort key, the list ones as text: on `chrom, start, ref, alt` alone two dropped records of one site (a
    # DRAGEN PASS call under the depth floor beside its `TargetedConflict`) came out in another order each run.
    dropped_calls_lf = (
        dropped_lf.with_columns(pl.col("AD").cast(pl.List(pl.String)).list.join(",").alias("_ad"),
                                pl.col("genotype").list.join("/").alias("_genotype"))
        .sort(["chrom", "start", "ref", "alt", "filter", "qual", "GT", "GQ", "DP", "PS", "_ad", "_genotype", "end", "rsid"])
        .drop("_ad", "_genotype")
    )
    if filter_expr is not None:
        rows_before_filter = rows_read
        lf = lf.filter(filter_expr)

    temp_output_path = output_path.with_name(f"{output_path.stem}.{run_tag}.tmp{output_path.suffix}")
    lf.sink_parquet(str(temp_output_path), compression=compression)
    folded = _fold_reference_rows(temp_output_path, compression)
    if rows_before_filter is not None:
        rows_before_filter -= folded  # a site counted once, so what the filter removed stays the difference
    row_count = pl.scan_parquet(str(temp_output_path)).select(pl.len()).collect().item()

    filtered_out_path = output_dir / FILTERED_OUT_SITES_NAME
    filtered_out_temp = filtered_out_path.with_name(
        f"{filtered_out_path.stem}.{run_tag}.tmp{filtered_out_path.suffix}"
    )
    filtered_out_lf.sink_parquet(str(filtered_out_temp), compression=compression)
    filtered_out_count = pl.scan_parquet(str(filtered_out_temp)).select(pl.len()).collect().item()
    filtered_out_calls_path = output_dir / FILTERED_OUT_CALLS_NAME
    filtered_out_calls_temp = filtered_out_calls_path.with_name(
        f"{filtered_out_calls_path.stem}.{run_tag}.tmp{filtered_out_calls_path.suffix}"
    )
    dropped_calls_lf.sink_parquet(str(filtered_out_calls_temp), compression=compression)

    facet_path = output_dir / VCF_FACET_NAME
    facet_temp = facet_path.with_name(f"{facet_path.stem}.{run_tag}.tmp{facet_path.suffix}")
    facet_record = {**facet, "reference_blocks": blocks, "just_vcf_schema": loaded.schema_version}
    facet_temp.write_text(json.dumps(facet_record, indent=1, default=str), encoding="utf-8")

    # The sidecars are replaced right before the parquet, so a sample that never had them gets none
    # until its parquet is complete; a missing sidecar turns restoration off (hf_logic), never on.
    filtered_out_temp.replace(filtered_out_path)
    filtered_out_calls_temp.replace(filtered_out_calls_path)
    facet_temp.replace(facet_path)
    temp_output_path.replace(output_path)
    if spool is not None:
        spool.cleanup()

    return NormalizationResult(
        output_path=output_path,
        filtered_out_path=filtered_out_path,
        filtered_out_calls_path=filtered_out_calls_path,
        facet_path=facet_path,
        row_count=row_count,
        rows_before_filter=rows_before_filter,
        filtered_out_sites=filtered_out_count,
        split_rows_flagged=flagged,
        split_rows_left_as_written=left_as_written,
        reference_rows_folded=folded,
        reference_blocks=blocks,
        input_format=input_format,
        input_kind=input_kind,
        chip=chip,
        lifted_from=source_label if lift is not None else None,
        species_id=sample.species_id if own_build is not None else None,
        assembly_known_from=own_build["assembly_known_from"] if own_build is not None else None,
        contigs_renamed=renames,
        contigs_rewritten=rewritten,
        contigs_unmapped=len(unmapped),
        caller_conflict_sites=caller_conflict_sites,
        rows_lifted=lift["rows_lifted"] if lift is not None else None,
        unlifted_reasons=lift["unlifted_reasons"] if lift is not None else {},
        facet=facet_record,
        build_from_rows=build_rows.model_dump() if build_rows is not None else {},
        warnings=list(loaded.warnings),
    )


def _species_build(
    sample: SpeciesMatch, source_label: str | None, header: dict, stated_build: str | None, reference_said: str
) -> dict:
    """What the facet record says of a non-human file's build (`species`, `assembly_label`, how it is known
    and why); raises where the file cannot be read as that species' on a named assembly.

    Three refusals, each a file that would otherwise be read wrongly: just-vcf named a human assembly for it;
    just-vcf still gives some of its chromosomes another chromosome's name after the rewrite
    (`ContigNamesError`); no assembly of the species can be named for it.
    """
    species_id = sample.species_id or ""
    found = SPECIES_BY_ID[species_id]
    if source_label is not None:
        raise UnsupportedBuildError(
            f"the sample is given as {found.label}, but the file's chromosome lengths are those of the human "
            f"assembly {source_label} (just-vcf); correct the species in the sample's details, or the file"
        )
    conflated = conflated_contigs(species_id, header["contig_map"] or [])
    if conflated:
        said = ", ".join(f"{source} as {chrom}" for source, chrom in sorted(conflated.items()))
        raise ContigNamesError(
            f"this {found.common_name} file names chromosomes in a way just-vcf reads as other chromosomes "
            f"({', '.join(PLINK_CODES)} are PLINK's codes for the sex chromosomes and the mitochondrion): it "
            f"read {said}, and a copy with those names prefixed did not keep them apart either. Write the "
            f"chromosome names with a `chr` prefix (for example `bcftools annotate --rename-chrs`) and add "
            f"the file again"
        )
    decision = decide_build(species_id, header["header_contigs"] or [], stated_build, reference_said)
    if not decision:
        raise UnsupportedBuildError(
            f"no {found.common_name} assembly can be named for this file: {decision.reason}. The app reads "
            f"{', '.join(known_builds(species_id))} for {found.common_name}; state the file's assembly in the "
            f"sample's details if it is one of them. It is not read as another assembly, and never as {TARGET_BUILD}"
        )
    return {
        "species": species_id,
        "assembly_label": decision.label,
        # just-vcf's two words, for readers of its field: `inferred` from the lengths, else `stated`.
        "assembly_label_basis": "inferred" if decision.known_from == "contig_lengths" else "stated",
        "assembly_label_by": LABELLED_BY_US,
        "assembly_known_from": decision.known_from,
        "assembly_known_from_words": KNOWN_FROM_WORDS[decision.known_from or "declared"],
        "assembly_label_reason": decision.reason,
    }


def _to_analysis_build(
    sample: SpeciesMatch, own_build: dict, loaded: "just_vcf.Loaded", inputs: SpeciesLiftInputs | None
) -> tuple["just_vcf.Loaded", dict | None]:
    """The file on its species' analysis build: as it is, relabelled, or lifted; raises where it cannot be.

    `own_build` is `_species_build`'s record, changed in place to say what was done: `assembly_label` becomes
    the analysis build, `assembly_as_file` keeps the build the file is on, and a lift adds `lifted_from`.
    """
    species_id = sample.species_id or ""
    found = SPECIES_BY_ID[species_id]
    file_build = own_build["assembly_label"]
    target = analysis_build(species_id)
    if file_build == target:
        return loaded, None
    own_build["assembly_as_file"] = file_build
    if same_sequences(species_id, file_build):
        own_build["assembly_label"] = target
        own_build["assembly_label_reason"] += (
            f"; every chromosome of {file_build} is the same sequence in {target}, so its positions are {target}'s"
        )
        return loaded, None
    listed = lift_for(species_id, file_build)
    if listed is None:
        raise UnsupportedBuildError(unsupported_build_reason(species_id, file_build))
    inputs = inputs or default_species_lift_inputs(listed)
    problems = species_lift_problems(inputs)
    if problems:
        raise UnsupportedBuildError(
            f"{unsupported_build_reason(species_id, file_build)}, but {'; '.join(problems)}; run "
            f"`{PREPARE_LIFTOVER_COMMAND} --species {found.common_name}` first"
        )
    by_accession = (
        "A file whose rows name their chromosomes by sequence accession cannot be converted yet; one that "
        "names them `chr1` or `1` can"
    )
    try:
        lifted, record = lift_species(loaded, inputs)
    except just_vcf.ReferenceMismatchError as unread:
        # just-vcf found none of the file's contigs in the source assembly, so no REF could be read.
        raise UnsupportedBuildError(
            f"none of this file's rows could be converted from {file_build} to {target}: no contig its rows "
            f"name is one of {file_build}'s chromosomes as just-vcf reads them ({unread}). {by_accession}"
        ) from unread
    if record["rows_in"] and record["rows_lifted"] < MIN_LIFTED_SHARE * record["rows_in"]:
        raise UnsupportedBuildError(
            f"only {record['rows_lifted']:,} of this file's {record['rows_in']:,} rows could be converted from "
            f"{file_build} to {target} (left behind: {record['unlifted_reasons']}). {by_accession}"
        )
    own_build["assembly_label"] = target
    own_build["lifted_from"] = file_build
    own_build["liftover"] = record
    return lifted, record


def _refuse_unreadable_contigs(sample: SpeciesMatch, build: str, chroms: list[str], unmapped: list[str]) -> None:
    """Raise when none of the file's contigs is a chromosome of the species on `build`: every row would lie on
    a name no module uses, and the run would end with nothing found, as if the animal carried nothing."""
    if not chroms or len(unmapped) < len(chroms):
        return
    found = SPECIES_BY_ID[sample.species_id or ""]
    shown = ", ".join(unmapped[:UNMAPPED_NAMES_SHOWN]) + (", …" if len(unmapped) > UNMAPPED_NAMES_SHOWN else "")
    raise ContigNamesError(
        f"none of this file's {len(unmapped)} contig name(s) is a {found.common_name} chromosome on {build} as "
        f"the app can read it ({shown}). It reads a chromosome by its name, with or without `chr`, and by its "
        f"GenBank or RefSeq accession with the version {build} has; with none readable, every result would be "
        f"empty, so the file is not annotated"
    )


def _refuse_another_species_file(sample: SpeciesMatch, header: dict) -> None:
    """Raise when a human sample's unlabelled header names another species' assembly: a dog's file saved
    without a species was read as GRCh38 and matched with the human modules."""
    named = species_of_header(header["header_contigs"] or [])
    if named is None:
        return
    species_id, build = named
    found = SPECIES_BY_ID[species_id]
    given = "human" if sample.status == "recognised" else "not given, which is read as human"
    raise UnsupportedBuildError(
        f"the file's chromosome lengths are those of the {found.common_name} assembly {build}, and the "
        f"sample's species is {given}; set the species to {found.label} in the sample's details. A "
        f"{found.common_name} file is never read as {TARGET_BUILD}"
    )


def _human_build(
    loaded: "just_vcf.Loaded", header_label: str | None, build_sites: Path | None
) -> tuple[str, BuildFromRows]:
    """The build a human file is read on, and what its rows said (`build_from_rows`); raises where the file
    is not read: a header naming a build that is neither read nor lifted (before any count, as ever), rows
    that do not settle an unnamed build, and a header and rows that name different builds."""
    if header_label is not None:
        build_action(header_label)
    rows = count_hits(loaded.calls, read_build_sites(build_sites))
    return settle_build(header_label, rows), rows


def _lift(
    loaded: "just_vcf.Loaded", source_label: str, inputs: LiftoverInputs | None, labelled: bool = True
) -> tuple["just_vcf.Loaded", dict]:
    """`loaded` lifted to `TARGET_BUILD`, and what the lift did, for the facet record.

    REF is read from the source assembly first (`resolve_ref`), as the lift requires; a row whose REF
    disagrees with it is left behind (`source_ref_mismatch`), never lifted on the file's word. A file whose
    header names no build (`labelled` false: the rows told `source_label`) is given it as its stated label
    first, and its REF is read from that collection: just-vcf chooses a collection by the header alone.
    """
    problems = ["no liftover inputs were given"] if inputs is None else liftover_problems(inputs)
    if problems:
        raise UnsupportedBuildError(
            f"the file is on {source_label} and must be lifted to {TARGET_BUILD}, but {'; '.join(problems)}; "
            f"download the conversion data in the app, or run `{PREPARE_LIFTOVER_COMMAND}` first"
        )
    store = just_vcf.ReferenceStore.open(inputs.reference)

    def resolved(part: "just_vcf.Loaded") -> "just_vcf.Loaded":
        if labelled:
            return just_vcf.resolve_ref(part, store)
        named = part.model_copy(update={"facets": part.facets.with_columns(
            pl.lit(source_label).alias("assembly_label"),
            pl.lit("stated").cast(just_vcf_schema.FACETS["assembly_label_basis"]).alias("assembly_label_basis"),
        )})
        return just_vcf.resolve_ref(named, store, collection=store.collection_for(source_label))

    facets = _per_facet(loaded)
    if len(facets) == 1:
        return _lift_resolved(loaded, resolved(loaded), source_label, inputs, store)
    # just-vcf resolves and lifts one facet at a time; a file of several caller facets is lifted facet by facet
    # and its rows put together again.
    lifted = [_lift_resolved(part, resolved(part), source_label, inputs, store) for part in facets]
    parts = [part for part, _ in lifted]
    whole = just_vcf.Loaded(
        facets=pl.concat([p.facets for p in parts]),
        calls=pl.concat([p.calls for p in parts]),
        blocks=pl.concat([p.blocks for p in parts]),
        links=pl.concat([p.links for p in parts]),
        warnings=tuple(w for p in parts for w in p.warnings),
        schema_version=parts[0].schema_version,
    )
    reasons: dict[str, int] = {}
    for _, record in lifted:
        for reason, count in record["unlifted_reasons"].items():
            reasons[reason] = reasons.get(reason, 0) + count
    first = lifted[0][1]
    return whole, {**first, "rows_in": sum(r["rows_in"] for _, r in lifted),
                   "rows_lifted": sum(r["rows_lifted"] for _, r in lifted), "unlifted_reasons": reasons}


def _lift_resolved(
    loaded: "just_vcf.Loaded", resolved: "just_vcf.Loaded", source_label: str, inputs: LiftoverInputs,
    store: "just_vcf.ReferenceStore",
) -> tuple["just_vcf.Loaded", dict]:
    """`_lift` from the file with its REF read (`resolved`) on; `loaded` is the file as read, for the count."""
    chain = just_vcf.read_chain(inputs.chain)
    lifted = just_vcf.liftover(resolved, chain, store)
    target_label = lifted.loaded.facets.select("assembly_label").collect().item()
    if target_label != TARGET_BUILD:
        raise UnsupportedBuildError(
            f"the lift from {source_label} landed on {target_label!r}, not {TARGET_BUILD}: the reference "
            f"store's target collection is not {TARGET_BUILD}"
        )
    rows_in = loaded.calls.select(pl.len()).collect().item()
    rows_lifted = lifted.loaded.calls.select(pl.len()).collect().item()
    record = {
        "chain": chain.name,
        "chain_sha256": chain.sha256,
        "rows_in": rows_in,
        "rows_lifted": rows_lifted,
        "unlifted_reasons": dict(lifted.reasons),
    }
    return lifted.loaded, record


def _input_kind(vcf_path: Path, loaded: "just_vcf.Loaded") -> tuple[str | None, InputKind, bool]:
    """just-vcf's format id of the loaded file, whether its calls are a chip's, and whether it is a chip
    export's own table (read through `_chip_calls`); raises for what is not read.

    **An array callset is a chip whatever its container.** A VCF that just-vcf reads as an array (a chip
    export converted to VCF: its header names the converter) states REF and is normalized as a VCF, but a
    position it does not list was not tested either: its kind is ``chip``, so restoration, scores and
    coverage treat it as one.

    A chip is a table of genotypes at fixed sites whose callset type just-vcf gives as an array. Only the chip
    formats run end to end here are taken (`TESTED_CHIP_FORMATS`); any other table of genotypes (an imputed
    file, an export in a layout not run yet), and a file that holds two exports one after the other, is
    refused with a sentence, never read as a VCF's variants.
    """
    facets = loaded.facets.select("format_id", "family", "callset_type").collect()
    described = facets.row(0, named=True)
    if described["family"] != GENOTYPE_TABLE_FAMILY:
        return described["format_id"], "chip" if described["callset_type"] == ARRAY_CALLSET else "sequencing", False
    if facets.height != 1:
        raise UnsupportedInputError(
            f"{vcf_path.name} holds {facets.height} genotype tables one after the other (just-vcf reads each as "
            f"its own export); add a file that holds one"
        )
    if described["format_id"] not in TESTED_CHIP_FORMATS or described["callset_type"] != ARRAY_CALLSET:
        raise UnsupportedInputError(
            f"{vcf_path.name} is a table of genotypes in the format {described['format_id']!r} (just-vcf), which "
            f"the app has not been run with yet; the chip exports it reads are {', '.join(TESTED_CHIP_FORMATS)}"
        )
    return described["format_id"], "chip", True


def _called() -> pl.Expr:
    """A row the chip gave a genotype at: at least one letter called."""
    return pl.col("gt_alleles").list.drop_nulls().list.len() > 0


def _has_indel_code() -> pl.Expr:
    return pl.col("gt_alleles").list.eval(pl.element().is_in(CHIP_INDEL_CODES)).list.any().fill_null(False)


def _half_called() -> pl.Expr:
    """A row with one letter called and the other not (`G-`): no result, never one copy of the letter. A
    one-copy row (a man's X, written as one letter) has no uncalled letter and is not one."""
    return (_called() & pl.col("gt_alleles").list.eval(pl.element().is_null()).list.any()).fill_null(False)


def _probe_key() -> pl.Expr:
    """A row's identity through the lift, which keeps `ids`: its ids and its letters."""
    return pl.concat_str([pl.col("ids").list.join(";", ignore_nulls=True).fill_null(""), pl.lit("|"),
                          _genotype_key().fill_null("")])


#: A chip file is refused when more of its heterozygous rows than this lack the reference letter, or more of
#: its rows than `MAX_HOM_NON_REFERENCE_SHARE` are two copies of another letter: its positions are then not
#: on the build it states (shifted, another build) or its letters not on the plus strand. Measured on one
#: person's 23andMe v4 and AncestryDNA V2.0 exports (docs/CHIP_FILES.md): 0 of 163,939 and 0 of 193,995
#: heterozygous rows, and 17.9 % and 18.3 % of rows; a file with every position shifted by one reads about
#: 70 % and more. just-vcf's own strand check needs 200 heterozygous rows, so a small file needs this one.
MAX_HET_WITHOUT_REFERENCE_SHARE = 0.05
MAX_HOM_NON_REFERENCE_SHARE = 0.5
#: Under these counts a share says nothing (a file of a few rows), and the file is taken as before.
MIN_HET_ROWS_TO_JUDGE = 10
MIN_ROWS_TO_JUDGE = 20


def _refuse_off_reference(name: str, label: str, rows: int, counted: dict) -> None:
    """Refuse a chip file whose letters do not fit the reference at its positions (the two shares above)."""
    het, het_off = counted["heterozygous"], counted["heterozygous_without_reference_letter"]
    hom_off = counted["homozygous_without_reference_letter"]
    reasons = []
    if het >= MIN_HET_ROWS_TO_JUDGE and het_off / het > MAX_HET_WITHOUT_REFERENCE_SHARE:
        reasons.append(f"{het_off:,} of its {het:,} results with two different letters ({het_off / het:.0%}) "
                       f"hold no copy of the reference genome's letter")
    if rows >= MIN_ROWS_TO_JUDGE and hom_off / rows > MAX_HOM_NON_REFERENCE_SHARE:
        reasons.append(f"{hom_off:,} of its {rows:,} results ({hom_off / rows:.0%}) are two copies of a letter "
                       f"the reference genome does not have there")
    if reasons:
        raise UnsupportedInputError(
            f"{name} does not fit the reference genome it states ({label}): {'; '.join(reasons)}. A real export "
            f"reads under {MAX_HET_WITHOUT_REFERENCE_SHARE:.0%} and about 18%. Its positions are on another "
            f"build or shifted, or its letters are not on the plus strand, so it is not read"
        )


def _genotype_key() -> pl.Expr:
    return pl.col("gt_alleles").list.drop_nulls().list.sort().list.join("/")


def _chip_calls(
    loaded: "just_vcf.Loaded", inputs: LiftoverInputs | None, name: str = "the file"
) -> tuple["just_vcf.Loaded", dict | None, dict, pl.DataFrame]:
    """A chip export on `TARGET_BUILD` with its REF read: `(loaded, the lift's record or None, the chip's
    counts, the rows of positions whose probes disagree)`.

    The rows returned are the genotypes the chip read, one per position, reference genotypes included; see
    the module's docstring for what is left out, each counted in the record. The frames are collected: a chip
    export is under a million rows.
    """
    problems = ["no liftover inputs were given"] if inputs is None else liftover_problems(inputs)
    if problems:
        raise UnsupportedBuildError(
            f"a chip export states no reference allele, so each position's is read from the reference genome "
            f"(and an export on {', '.join(sorted(LIFTABLE_BUILDS))} is then lifted to {TARGET_BUILD}), but "
            f"{'; '.join(problems)}; download the conversion data in the app, or run `{PREPARE_LIFTOVER_COMMAND}` first"
        )
    store = just_vcf.ReferenceStore.open(inputs.reference)
    as_file = loaded.calls.select(
        pl.len().alias("rows"),
        (~_called()).fill_null(False).sum().alias("no_calls"),
        _half_called().sum().alias("half_calls"),
        pl.col("gt_alleles").is_null().sum().alias("unreadable_genotypes"),
        _has_indel_code().sum().alias("indel_codes"),
        (pl.col("gt_alleles").list.len() == 1).sum().alias("one_letter"),
    ).collect().row(0, named=True)
    # One id at several positions: each row is kept where it is (modules are joined by position), and counted,
    # since a module joined by rsID would meet both.
    placed = loaded.calls.select(pl.col("ids").list.first().alias("id"), "chrom", "pos").collect().drop_nulls("id").unique()
    ids_at_several_positions = int(placed.group_by("id").len().filter(pl.col("len") > 1).height)
    described = loaded.facets.select("vendor", "chip", "chip_basis", "assembly_label").collect().row(0, named=True)
    try:
        resolved = just_vcf.resolve_ref(loaded, store)
    except just_vcf.ReferenceMismatchError as unread:
        raise UnsupportedBuildError(
            f"the chip export's positions could not be read against the reference genomes prepared "
            f"({', '.join(STORE_BUILDS)}): {unread}. An export on another build (the oldest 23andMe exports are "
            f"on build 36) is not read"
        ) from unread
    after = resolved.facets.select("assembly_label", "assembly_label_basis", "strand_check").collect().row(0, named=True)
    label = after["assembly_label"]
    read = pl.col("ref").is_not_null() & pl.col("gt").is_not_null()
    unread_rows = resolved.calls.filter(~read).select(
        "chrom", _called().alias("called"), _has_indel_code().alias("code"), pl.col("ref").is_not_null().alias("ref_read")
    ).collect()
    other = unread_rows.filter(pl.col("called") & ~pl.col("code") & ~pl.col("ref_read"))
    # Rows just-vcf withheld on a mixed-strand file (REF read, the call not written): withheld means absent.
    # The lift writes a call for whatever row it is given, so they are taken out before it, with half-calls.
    withheld = (pl.col("ref").is_not_null() & pl.col("gt").is_null() & _called() & ~_has_indel_code()).fill_null(False)
    # A position where one probe reads an insertion or deletion and another reads letters: the letters alone
    # would be a clean result the chip did not give. Those rows are set aside with the conflicting probes.
    coded_sites = resolved.calls.filter(_has_indel_code()).select("chrom", "pos").unique()
    beside_code = sorted(set(
        resolved.calls.filter(~_has_indel_code() & _called()).join(coded_sites, on=["chrom", "pos"], how="semi")
        .select(_probe_key().alias("key")).collect()["key"].to_list()
    ))
    resolved = resolved.model_copy(update={"calls": resolved.calls.filter(~withheld & ~_half_called())})
    lift: dict | None = None
    final = resolved
    if build_action(label) == "lift":
        final, lift = _lift_resolved(loaded, resolved, label, inputs, store)
    rows = final.calls.filter(read & _called()).collect().with_columns(
        # A chip's letters are unphased and its text is the vendor's: the call is written from the indexes.
        pl.col("gt").list.sort(), pl.lit(None, dtype=pl.String).alias("source_gt")
    )
    keyed = rows.with_columns(
        _genotype_key().n_unique().over(["chrom", "pos"]).alias("_readings"),
        pl.len().over(["chrom", "pos"]).alias("_probes"),
        _probe_key().is_in(beside_code).alias("_beside_code"),
    )
    unclear = (pl.col("_readings") > 1) | pl.col("_beside_code")
    conflicting = keyed.filter(unclear).drop("_readings", "_probes", "_beside_code")
    agreeing = keyed.filter(~unclear).drop("_beside_code")
    merged_ids = (
        agreeing.filter(pl.col("_probes") > 1)
        .group_by(["chrom", "pos"], maintain_order=True)
        .agg(pl.col("ids").explode().drop_nulls().unique(maintain_order=True).alias("_ids"))
    )
    kept = agreeing.unique(subset=["chrom", "pos"], keep="first", maintain_order=True)
    if merged_ids.height:
        kept = kept.join(merged_ids, on=["chrom", "pos"], how="left", maintain_order="left").with_columns(
            pl.coalesce(pl.col("_ids"), pl.col("ids")).alias("ids")
        ).drop("_ids")
    kept = kept.drop("_readings", "_probes")
    letters = pl.col("gt_alleles").list.drop_nulls()
    het = letters.list.n_unique() > 1
    without_reference = ~pl.col("gt").list.contains(0)
    counted = kept.select(
        (pl.col("alts").list.len() == 0).sum().alias("reference_genotypes"),
        (pl.col("alts").list.len() > 0).sum().alias("other_genotypes"),
        het.sum().alias("heterozygous"),
        (het & without_reference).sum().alias("heterozygous_without_reference_letter"),
        (~het & without_reference).sum().alias("homozygous_without_reference_letter"),
        (letters.list.len() == 1).sum().alias("one_letter_genotypes"),
    ).row(0, named=True)
    counted = {key: int(value) for key, value in counted.items()}
    _refuse_off_reference(name, label, kept.height, counted)
    record = {
        "vendor": described["vendor"],
        "chip": described["chip"],
        "chip_basis": described["chip_basis"],
        "stated_build": label,
        "build_known_from": "the file's header" if described["assembly_label"] else "its positions (just-vcf)",
        "absent_position": CHIP_ABSENCE_WORDS,
        "rows_in_file": int(as_file["rows"]),
        "no_calls": int(as_file["no_calls"]),
        "half_calls": int(as_file["half_calls"]),
        "unreadable_genotypes": int(as_file["unreadable_genotypes"]),
        "indel_codes": int(as_file["indel_codes"]),
        "one_letter_calls": int(as_file["one_letter"]),
        "ids_at_several_positions": ids_at_several_positions,
        "not_read": {
            "indel_codes": int(unread_rows.filter(pl.col("code")).height),
            "strand_withheld": int(unread_rows.filter(pl.col("ref_read") & pl.col("called") & ~pl.col("code")).height),
            "other_by_chromosome": {
                str(chrom): int(count) for chrom, count in other.group_by("chrom").len().sort("chrom").iter_rows()
            },
        },
        "strand_check": after["strand_check"],
        "probes_merged": int(agreeing.height - kept.height),
        "positions_with_conflicting_probes": int(conflicting.select("chrom", "pos").n_unique()),
        "rows_kept": int(kept.height),
        **counted,
    }
    cleaned = final.model_copy(update={"calls": kept.lazy()})
    return cleaned, lift, record, conflicting


def _per_facet(loaded: "just_vcf.Loaded") -> list["just_vcf.Loaded"]:
    """`loaded` as one `Loaded` per facet, each with its own rows; `loaded` itself when it holds one."""
    ids = loaded.facets.select("facet_id").collect().to_series().to_list()
    if len(ids) == 1:
        return [loaded]
    return [
        loaded.model_copy(update={
            "facets": loaded.facets.filter(pl.col("facet_id") == facet_id),
            "calls": loaded.calls.filter(pl.col("facet_id") == facet_id),
            "blocks": loaded.blocks.filter(pl.col("facet_id") == facet_id),
        })
        for facet_id in sorted(ids)
    ]
