"""`pipelines build-check`: the table a file's human reference build is told from, and what a file reads on it.

`build-table` rebuilds `annotation/build_sites/build_sites.parquet` (`build_from_rows.build_sites`: the
sources and the rules are in that module's docstring); `count` says how many of a file's rows hit the table
under each build, which is the measurement behind the thresholds in `docs/LIFTOVER.md`.
"""

import json
from pathlib import Path
from typing import Annotated, Optional

import just_vcf
import polars as pl
import typer
from just_dna_enricher.locations import default_ensembl_cache_dir
from rich.console import Console

from just_dna_pipelines.annotation.build_from_rows import (
    BUILD_SITES_PATH,
    CODING_SITES,
    TABLE_SITES,
    build_sites,
    count_hits,
    read_build_sites,
)
from just_dna_pipelines.annotation.liftover import default_liftover_inputs, ensure_just_vcf_cache_dir
from just_dna_pipelines.annotation.normalization import sample_names
from just_dna_pipelines.runtime import load_env

app = typer.Typer(
    name="build-check", help="The human reference build of a file, told from its rows.", no_args_is_help=True
)
console = Console()


@app.command("build-table")
def build_table(
    out: Annotated[Path, typer.Option("--out", help="Where to write the table (default: the packaged file)")] = BUILD_SITES_PATH,
    ensembl_cache: Annotated[Optional[Path], typer.Option("--ensembl-cache", help="The Ensembl variation snapshot (default: the enricher's ensembl lane)")] = None,
    chain: Annotated[Optional[Path], typer.Option("--chain", help="The GRCh37 to GRCh38 chain (default: prepare-liftover's)")] = None,
    reference: Annotated[Optional[Path], typer.Option("--reference", help="The just-vcf reference store holding both assemblies (default: prepare-liftover's)")] = None,
    sites: Annotated[int, typer.Option("--sites", help="Sites in the table")] = TABLE_SITES,
    coding_sites: Annotated[int, typer.Option("--coding-sites", help="Of them, sites inside coding sequence")] = CODING_SITES,
) -> None:
    """Rebuild the table of common variants with their place on GRCh38 and GRCh37.

    Reads the Ensembl variation snapshot (core, frequency and consequence groups), the pinned chain and the
    reference store; downloads nothing. Run `pipelines prepare-liftover` and
    `pipelines enrich cache pull --only ensembl` first.
    """
    load_env()
    inputs = default_liftover_inputs()
    if chain is not None:
        inputs = inputs.model_copy(update={"chain": chain, "chain_sha256": None})
    if reference is not None:
        inputs = inputs.model_copy(update={"reference": reference})
    cache = ensembl_cache or default_ensembl_cache_dir(load_dotenv_file=False)
    built = build_sites(cache, inputs, out, sites=sites, coding_sites=coding_sites)
    console.print(
        f"{built.sites:,} sites ({built.coding_sites:,} in coding sequence), {built.bytes:,} bytes, "
        f"SHA-256 {built.sha256}: {built.path}"
    )


@app.command("count")
def count(
    files: Annotated[list[Path], typer.Argument(help="Genotype files to count (VCF, or any format just-vcf loads)")],
    sites: Annotated[Optional[Path], typer.Option("--sites", help="Another table than the packaged one")] = None,
    sample: Annotated[Optional[str], typer.Option("--sample", help="The sample column of a several-sample file")] = None,
    shift: Annotated[int, typer.Option("--shift", help="Move every position by this many bases first: how a file of another build meets the table, by chance")] = 0,
) -> None:
    """Print, per file, just-vcf's build label and how many rows hit the table under each build (JSON lines)."""
    load_env()
    ensure_just_vcf_cache_dir()
    table = read_build_sites(sites)
    for path in files:
        # A file of several samples is counted by its first unless one is named: the rows are the file's
        # sites whichever column is read, and this command measures, it analyses nobody.
        names = [] if sample else sample_names(path)
        read = sample or (names[0] if len(names) > 1 else None)
        loaded = just_vcf.load(path, sample=read)
        # A file two callers' results were merged into loads as one facet per caller; their rows are counted
        # together, and the label is the one they share (null where they differ or name none).
        labels = loaded.facets.select("assembly_label").collect().to_series().to_list()
        label = labels[0] if len(set(labels)) == 1 else None
        rows = loaded.calls.select(pl.len()).collect().item()
        calls = loaded.calls.with_columns((pl.col("pos") + shift).cast(pl.UInt32)) if shift else loaded.calls
        counted = count_hits(calls, table)
        typer.echo(json.dumps({
            "file": path.name, "shift": shift, "samples": max(len(names), 1), "facets": len(labels), "rows": rows,
            "assembly_label": label, **counted.model_dump(),
        }))
