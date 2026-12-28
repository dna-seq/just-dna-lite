"""Recompute a sample's stored PRS rows on the installed just-prs, and say what changed.

Two uses:

- **A library review** before a just-prs or prs-ui bump joins ``prs_checkpoint.REVIEWED_LIBRARIES``: every field of
  every stored row against the same score computed now.
- **A repair** of rows an older library got wrong, ``--over-covered --write``: until just-prs 0.12.2 a full coverage
  that summed to 1.0000000000000002 was read as 1 %, so a good score was stored as "Very Low".

``uv run python -m webui.prs_review SAMPLE_DIR [--over-covered | --outdated] [--write]``. It writes only with
``--write``, and never when a score or a percentile moved: that is a new result, to be looked at by a person first.
``--outdated`` is the exception: its rows are the scores just-prs before 0.12.8 computed wrongly (dominant and
recessive rows read as additive), so a moved result is the repair.
"""

from __future__ import annotations

import collections
import math
from pathlib import Path
from typing import Any, Optional

import typer

from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME, SCORED_WITH_FIELD, is_outdated_score
from just_dna_pipelines.runtime import load_env

load_env()  # before webui.state: its imports decide where the caches are

from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME
from webui import state
from webui.dagster_env import get_dagster_instance
from webui.prs_checkpoint import (
    _metadata_text,
    _newest_checkpoint,
    _prs_partition_key,
    _read_prs_checkpoint_file,
    checkpoint_prs_results,
    installed_prs_libraries,
)

Row = dict[str, Any]

#: Where and when a row was computed, not what was computed.
PROVENANCE_FIELDS = frozenset({"computed_at", "_source_file", "_low_match", SCORED_WITH_FIELD})
#: A change in one of these is another result about a person.
RESULT_FIELDS = ("score", "percentile")
ABSENT = "<absent>"


def is_over_covered(row: Row) -> bool:
    """True for a row whose coverage summed to a hair over 1, which just-prs before 0.12.2 read as a percentage."""
    return float(row.get("weight_mass_coverage") or 0.0) > 1.0


def _same(left: Any, right: Any) -> bool:
    if isinstance(left, float) and isinstance(right, float):
        return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-12)
    return left == right


def changed_fields(stored: Row, now: Row) -> dict[str, tuple[Any, Any]]:
    """Every field that differs, as ``(stored, now)``; a field only one side has counts."""
    names = (set(stored) | set(now)) - PROVENANCE_FIELDS
    return {
        name: (stored.get(name, ABSENT), now.get(name, ABSENT))
        for name in sorted(names)
        if not _same(stored.get(name, ABSENT), now.get(name, ABSENT))
    }


def merge_recomputed(stored: list[Row], recomputed: dict[str, Row]) -> list[Row]:
    """*stored* in its order, the recomputed rows in place, each keeping where and when it was first computed."""
    merged: list[Row] = []
    for row in stored:
        now = recomputed.get(str(row.get("pgs_id")))
        if now is None:
            merged.append(row)
            continue
        provenance = {name: row[name] for name in PROVENANCE_FIELDS if name in row}
        merged.append({**now, **provenance, SCORED_WITH_FIELD: installed_prs_libraries()[1]})
    return merged


def _recompute(parquet: Path, rows: list[Row], genome_build: str, sample_type: str) -> dict[str, Row]:
    """The rows' scores through the web UI's own compute path."""
    cache_dir = state._prs_resolve_cache_dir()
    restoration, mode = state._restoration_settings_for_parquet(str(parquet), sample_type or None)
    prepared = state._prepare_prs_compute(str(cache_dir), False, genome_build, restoration)
    if prepared.universe_error:
        raise RuntimeError(f"the reference alleles are unavailable, so no score would match: {prepared.universe_error}")
    recomputed: dict[str, Row] = {}
    for row in rows:
        pgs_id = str(row["pgs_id"])
        recomputed[pgs_id] = state._compute_single_prs_with_cache_repair(
            pgs_id=pgs_id,
            vcf_path=str(parquet),
            genome_build=genome_build,
            cache_dir=cache_dir,
            genotypes_lf=state._scan_prs_genotypes(parquet),
            catalog=prepared.catalog,
            best_perf_df=prepared.best_perf_df,
            ancestry=str(row.get("selected_ancestry") or "EUR"),
            reference_restoration=restoration,
            reference_universe=prepared.reference_universe,
            sample_build=genome_build,
            genotype_input_mode=mode,
        )
        typer.echo(f"  {pgs_id} ({len(recomputed)} of {len(rows)})")
    return recomputed


def main(
    sample_dir: Path = typer.Argument(..., help="The sample's output folder, holding its normalized parquet."),
    over_covered: bool = typer.Option(False, help="Only the rows whose coverage is a hair over 1."),
    outdated: bool = typer.Option(False, help="Only the scores an older just-prs computed wrongly; moved results are saved."),
    write: bool = typer.Option(False, help="Save the recomputed rows, unless a score or a percentile moved."),
) -> None:
    """Recompute a sample's stored PRS rows and say what changed."""
    if outdated and over_covered:
        raise typer.BadParameter("--outdated and --over-covered are two repairs: run one at a time")
    parquet = sample_dir.resolve() / NORMALIZED_PARQUET_NAME
    checkpoint = parquet.parent / PRS_CHECKPOINT_FILENAME
    stored = _read_prs_checkpoint_file(checkpoint)
    if not parquet.is_file() or stored is None:
        typer.echo(f"{sample_dir}: no normalized parquet or no readable {PRS_CHECKPOINT_FILENAME}")
        raise typer.Exit(2)
    instance = get_dagster_instance()
    newest = _newest_checkpoint(instance, _prs_partition_key(str(parquet)))
    metadata = newest.metadata if newest and newest.metadata else {}
    if write and not metadata:
        typer.echo("no checkpoint event for this sample: the web UI would not show what is saved here")
        raise typer.Exit(2)
    genome_build = _metadata_text(metadata, "genome_build") or "GRCh38"
    sample_type = _metadata_text(metadata, "sample_type")

    chosen = stored
    if outdated:
        chosen = [row for row in stored if is_outdated_score(row) and not row.get("sample")]
    elif over_covered:
        chosen = [row for row in stored if is_over_covered(row)]
    typer.echo("prs-ui {}, just-prs {}: ".format(*installed_prs_libraries()) + f"{len(chosen)} of {len(stored)} rows")
    if not chosen:
        return
    recomputed = _recompute(parquet, chosen, genome_build, sample_type)

    counts: collections.Counter[str] = collections.Counter()
    moved: list[str] = []
    for row in chosen:
        pgs_id = str(row["pgs_id"])
        changes = changed_fields(row, recomputed[pgs_id])
        counts.update(changes.keys())
        if any(name in changes for name in RESULT_FIELDS):
            moved.append(pgs_id)
        if "quality_label" in changes or pgs_id in moved:
            shown = {name: changes[name] for name in (*RESULT_FIELDS, "quality_label") if name in changes}
            typer.echo(f"{pgs_id}: " + "; ".join(f"{name} {old!r} -> {new!r}" for name, (old, new) in shown.items()))
    typer.echo("fields changed: " + (", ".join(f"{name} {n}" for name, n in counts.most_common()) or "none"))
    if moved and not outdated:
        typer.echo(f"a score or a percentile moved in {len(moved)} rows; nothing saved")
        raise typer.Exit(1)
    if not write:
        return
    # Read again: a compute in the web UI may have added rows while this ran.
    current: Optional[list[Row]] = _read_prs_checkpoint_file(checkpoint)
    if current is None:
        typer.echo("the saved rows can no longer be read; nothing saved")
        raise typer.Exit(2)
    checkpoint_prs_results(
        instance, str(parquet), merge_recomputed(current, recomputed), genome_build,
        _metadata_text(metadata, "ancestry"), sample_type,
    )
    typer.echo(f"saved: {len(recomputed)} rows replaced, {len(current)} in all; open the genome again to see them")


if __name__ == "__main__":
    typer.run(main)
