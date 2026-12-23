# /// script
# requires-python = ">=3.11"
# dependencies = ["pgenlib>=0.91", "numpy>=2", "polars>=1.30", "typer>=0.12", "zstandard>=0.23"]
# ///
"""RM23: per-person genotypes of a plink2 reference panel (pgen / pvar.zst / psam) at a list of sites.

The PGS Catalog's reference panels (`pgsc_HGDP+1kGP_v1`, `pgsc_1000G_v1`) are what just-prs builds its
ancestry panels from. The installed panels keep loadings and coordinates only; this script reads the
genotypes back so held-out people can be projected as a user's sample is.

- ``describe``: people, populations, variants and header of a pgen fileset.
- ``extract``: effect-allele (ALT) counts per site and person, -9 where the call is missing, for the
  sites of an installed panel file (`ancestry_model_<panel>_<assembly>.parquet`).

Standalone, because pgenlib is not a dependency of the repository:
``uv run --script scripts/ancestry/panel_genotypes.py --help``.
"""

import io
import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pgenlib
import polars as pl
import typer
import zstandard

app = typer.Typer(add_completion=False, help=__doc__)
MISSING = -9


CHUNK_BYTES = 1 << 28


def pvar_chunks(pvar: Path) -> Iterator[tuple[list[str], int, pl.DataFrame]]:
    """A pvar (plain or zstd-compressed) in pieces: its `##` header lines, the number of the piece's
    first variant, and the piece as `chrom, pos, id, ref, alt` in file order. Never the whole file in
    memory: the GRCh38 panel's is tens of millions of lines."""
    header: list[str] = []
    opener = zstandard.open(pvar, "rb") if pvar.suffix == ".zst" else pvar.open("rb")
    with opener as handle:
        reader = io.BufferedReader(handle, buffer_size=1 << 24)
        while reader.peek(2)[:2] == b"##":
            header.append(reader.readline().decode("utf-8").rstrip("\n"))
        if reader.peek(1)[:1] == b"#":
            reader.readline()
        offset = 0
        while True:
            block = reader.read(CHUNK_BYTES)
            if not block:
                return
            block += reader.readline()
            frame = pl.read_csv(
                block, separator="\t", has_header=False, infer_schema_length=0, quote_char=None, columns=[0, 1, 2, 3, 4],
            )
            frame = frame.rename(dict(zip(frame.columns, ["chrom", "pos", "id", "ref", "alt"], strict=True))).with_columns(pl.col("pos").cast(pl.Int64), pl.col("chrom").str.replace("^chr", ""))
            yield header, offset, frame
            offset += frame.height


def read_psam(psam: Path) -> pl.DataFrame:
    frame = pl.read_csv(psam, separator="\t", infer_schema_length=0, quote_char=None)
    return frame.rename({frame.columns[0]: frame.columns[0].lstrip("#")})


@app.command()
def describe(
    pgen: Path = typer.Argument(..., help="The .pgen file."),
    pvar: Path = typer.Option(..., help="Its .pvar or .pvar.zst."),
    psam: Path = typer.Option(..., help="Its .psam."),
    out: Path = typer.Option(None, help="Write the description JSON here."),
) -> None:
    """People, populations, variants per chromosome, allele classes and the pvar's header."""
    people = read_psam(psam)
    header: list[str] = []
    rows = snv = multi = 0
    per_chromosome: dict[str, int] = {}
    first_ids: list[str] = []
    for header, _, variants in pvar_chunks(pvar):
        rows += variants.height
        snv += variants.select(((pl.col("ref").str.len_chars() == 1) & (pl.col("alt").str.len_chars() == 1)).sum()).item()
        multi += variants.select(pl.col("alt").str.contains(",").sum()).item()
        for chrom, count in variants.group_by("chrom").len().iter_rows():
            per_chromosome[str(chrom)] = per_chromosome.get(str(chrom), 0) + int(count)
        first_ids = first_ids or variants["id"].head(3).to_list()
    with pgenlib.PgenReader(str(pgen).encode()) as reader:
        counts = {"people": reader.get_raw_sample_ct(), "variants": reader.get_variant_ct()}
    by = {
        column: {str(k): int(v) for k, v in people.group_by(column).len().sort(column).iter_rows()}
        for column in people.columns
        if 1 < people[column].n_unique() <= 200
    }
    record = {
        "pgen": counts, "psam_columns": people.columns, "psam_rows": people.height, "psam_by_column": by,
        "pvar_header": header[:60], "pvar_rows": rows, "snv": int(snv), "multiallelic_rows": int(multi),
        "per_chromosome": per_chromosome, "first_ids": first_ids,
    }
    typer.echo(json.dumps(record, indent=1))
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, indent=1), encoding="utf-8")


@app.command()
def extract(
    pgen: Path = typer.Argument(..., help="The .pgen file."),
    pvar: Path = typer.Option(..., help="Its .pvar or .pvar.zst."),
    psam: Path = typer.Option(..., help="Its .psam."),
    sites: Path = typer.Option(..., help="A parquet with chrom, pos, ref, alt (an installed panel's sites file)."),
    out: Path = typer.Option(..., help="The genotype file to write (.npz)."),
) -> None:
    """ALT-allele counts (sites x people, int8, -9 missing) in the order of `sites`; a site the fileset
    does not hold with the same REF and ALT is all -9 and counted."""
    wanted = (
        pl.read_parquet(sites, columns=["chrom", "pos", "ref", "alt"])
        .with_columns(pl.col("chrom").cast(pl.String).str.replace("^chr", ""), pl.col("pos").cast(pl.Int64))
        .with_row_index("site")
    )
    matches = [
        variants.with_row_index("variant", offset=offset).join(wanted, on=["chrom", "pos", "ref", "alt"], how="inner")
        for _, offset, variants in pvar_chunks(pvar)
    ]
    found = pl.concat(matches).sort("variant").unique("site", keep="first", maintain_order=True)
    people = read_psam(psam)
    matrix = np.full((wanted.height, people.height), MISSING, dtype=np.int8)
    buffer = np.empty(people.height, dtype=np.int8)
    with pgenlib.PgenReader(str(pgen).encode()) as reader:
        if reader.get_raw_sample_ct() != people.height:
            raise typer.BadParameter("the psam and the pgen disagree on the number of people")
        for variant, site in zip(found["variant"].to_list(), found["site"].to_list(), strict=True):
            reader.read(variant, buffer, allele_idx=1)
            matrix[site] = buffer
    matrix[matrix < 0] = MISSING
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out, dosage=matrix, **{f"psam_{column}": np.array(people[column].fill_null("").to_list()) for column in people.columns},
        psam_columns=np.array(people.columns),
    )
    typer.echo(json.dumps({
        "sites_wanted": wanted.height, "sites_found": found.height, "people": people.height,
        "missing_share_of_found_cells": round(float((matrix[found["site"].to_numpy()] == MISSING).mean()), 6),
    }, indent=1))


if __name__ == "__main__":
    app()
