"""The PRS checkpoint: a sample's PRS rows in a file beside it, indexed by a small Dagster event.

Lives apart from `webui.state` so a spawned `webui.compute` worker can import it without Reflex:
the web UI writes and reads checkpoints through `checkpoint_in_worker` / `restore_in_worker`,
never on the event loop (Dagster calls are never made from a thread of the ASGI process either).
"""

from __future__ import annotations

import importlib.metadata
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal

from dagster import AssetKey, AssetMaterialization, AssetRecordsFilter, DagsterInstance, MetadataValue
from pydantic import BaseModel

from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME, is_outdated_score, readable_rows
from webui.dagster_env import get_dagster_instance

logger = logging.getLogger(__name__)


#: The version of a stored row: what its fields mean and how its score and percentile were computed.
#: Raise it, and empty ``READABLE_FORMATS``, when a prs-ui or just-prs release changes either.
PRS_ROW_FORMAT = "row-format=1"

#: Tags whose rows are still right to show. Checkpoints were once tagged with both package versions, so every
#: library bump hid every saved result (the demo, 2026-12-16, an hour before it was shown).
READABLE_FORMATS = frozenset({
    PRS_ROW_FORMAT,
    "prs-ui=0.4.0;just-prs=0.11.0",
    "prs-ui=0.5.0;just-prs=0.12.0",
})

#: The library versions someone compared against the stored rows. A test holds the installed ones to this, so a
#: bump is reviewed when it is made: does a stored row lose or change a field, a score, a percentile?
#: 0.12.0 against 0.11.0: same row builder, scoring and percentiles; 21 recomputed scores equal in every one.
#: 0.12.1 against 0.12.0 and against the demo's stored rows: all 354 recomputed, every score and percentile equal.
#: The quality label alone moves, between runs of one version too: just-prs reads a coverage of 1.0000000000000002 as
#: a percentage. 0.12.1's new reference scoring is not in the published distributions the percentiles are read from.
#: 0.12.2 / 0.5.2 against 0.12.1 on 89 rows (every row 0.12.1 read as over-covered, every sixth other): scores and percentiles
#: equal, reference mean and spread within 2e-14; the 16 rows labelled "Very Low" by the coverage rounding error now read right.
#: prs-ui 0.5.2 changes only its grids, not the row builder.
#: 0.12.5 / 0.5.4 against 0.12.2 / 0.5.2, library against library on one cache (no stored rows on the machine that ran it):
#: 137 scores on each of the two public genomes through the web UI's row builder, every field of all 274 rows equal.
#: 0.12.3 to 0.12.5 change how the catalog list is refreshed and the labels of a score with no calibrated percentile, not scoring.
#: 0.12.6 / 0.5.4 against 0.12.5 / 0.5.4, library against library on two copies of one cache (EBI refused downloads that
#: day, so the 61 scores already cached; GitHub issue 58): 47 rows on Anton's genome and 56 on Livia's, every score and
#: percentile equal; one summary sentence reworded ("from the scoring file's allele frequencies of the variants scored").
#: 0.12.7 / 0.5.6 against 0.12.6 / 0.5.4, library against library on two copies of one cache: 137 scores on each of the
#: two public genomes, every percentile equal, one score of 274 different by one in its sixth decimal. The absolute risk
#: changed on purpose: every figure the old pair gave there was measured against a study's share of cases, and the new
#: pair gives none (GitHub issue 56). Rows saved earlier lose the same figures as they are read
#: (`prs_files.withhold_study_share_risk`), so the row format stays 1.
#: 0.12.8 / 0.5.6 against 0.12.7 / 0.5.6, library against library, the second run on a copy of the first one's cache: 131
#: scores on each of the two public genomes. Dominant and recessive rows are now computed as PLINK2 does, which moved
#: PGS000802 on both genomes and PGS000318 and PGS000319 on Anton's (83.8 to 81.3 at most); two more scores differ by one in
#: the sixth decimal. Those three are the only GRCh38 files of our mirror (5,337) with such rows, so the row format stays 1
#: and only their older saved rows are set aside. The published curves of PGS000318 and PGS000319 still add the rows up.
#: 0.12.10 / 0.5.6 against 0.12.8 / 0.5.6: no genome was scored again, because the scoring code is identical. The published
#: packages differ in the reader of modules' prediction models, the tables just-prs publishes and the retry of a broken download.
#: 0.12.11 / 0.5.6 against 0.12.10 / 0.5.6: no genome was scored again. The published packages differ in two files, the
#: ancestry call and the command line's words about it; a file that leaves out its reference calls now gets no group.
#: 0.12.12 / 0.5.6 against 0.12.11 / 0.5.6: no genome was scored again, because the scoring code is identical. The published
#: packages differ in the table of ready-made scores of public genomes, whose rows by an older engine are no longer served;
#: this app never read that table.
REVIEWED_LIBRARIES = frozenset({
    ("0.5.0", "0.12.0"), ("0.5.1", "0.12.1"), ("0.5.2", "0.12.2"), ("0.5.4", "0.12.5"), ("0.5.4", "0.12.6"),
    ("0.5.6", "0.12.7"), ("0.5.6", "0.12.8"), ("0.5.6", "0.12.10"), ("0.5.6", "0.12.11"),
    ("0.5.6", "0.12.12"),
})


def installed_prs_libraries() -> tuple[str, str]:
    """The installed (prs-ui, just-prs) versions, the two that shape a stored row."""
    return importlib.metadata.version("prs-ui"), importlib.metadata.version("just-prs")


# The PRS checkpoint keeps its rows in a file beside the sample and only an index entry in
# Dagster. Rows used to ride in the materialization metadata (~10 MB per compute), and
# runless events can never be deleted, so the event log grew to 30 GB (issue #35). JSON,
# not parquet: `risk_estimates_by_method` is a dict keyed by method name, which a struct
# column would widen to every key seen in any row.
PRS_RESULTS_ASSET_KEY = "prs_results"


class PrsCheckpoint(BaseModel):
    """What the restore path found for one sample's partition."""

    status: Literal["restored", "stale", "absent"]
    rows: list[dict[str, Any]] = []
    sample_type: str = ""
    row_count: int = 0
    #: Saved scores left out because an older just-prs computed them wrongly (`prs_files.is_outdated_score`).
    outdated: list[str] = []


def _prs_partition_key(parquet_path: str) -> str:
    """``{user}/{sample}`` for a sample's normalized parquet."""
    p = Path(parquet_path)
    return f"{p.parent.parent.name}/{p.parent.name}"


def _write_prs_checkpoint_file(sample_dir: Path, rows: list[dict[str, Any]]) -> Path:
    """Write *rows* to the sample's checkpoint file, replacing it atomically.

    A per-write temp name in the same directory, then ``os.replace``: two tabs on one
    sample must not read each other's half-written file.
    """
    payload = json.dumps(rows)
    sample_dir.mkdir(parents=True, exist_ok=True)
    final_path = sample_dir / PRS_CHECKPOINT_FILENAME
    fd, tmp_name = tempfile.mkstemp(dir=sample_dir, prefix=f".{PRS_CHECKPOINT_FILENAME}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(payload)
    tmp_path.chmod(0o644)  # mkstemp creates 0600; match the sample's other outputs
    os.replace(tmp_path, final_path)
    return final_path


def _read_prs_checkpoint_file(path: Path) -> list[dict[str, Any]] | None:
    """Rows from a checkpoint file, or ``None`` when it is missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("PRS checkpoint %s unreadable, recomputing: %s", path, exc)
        return None
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        logger.warning("PRS checkpoint %s is not a list of rows, recomputing", path)
        return None
    return data


def _outdated_rows_kept(path: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The file's outdated rows not computed again in *rows*: they are not shown, so a compute of other scores must
    not drop them, or the notice asking to compute them again would go with them."""
    if not path.is_file():
        return []
    now = {row.get("pgs_id") for row in rows}
    return [row for row in _read_prs_checkpoint_file(path) or []
            if is_outdated_score(row) and not str(row.get("sample") or "") and row.get("pgs_id") not in now]


def checkpoint_prs_results(
    instance: DagsterInstance,
    parquet_path: str,
    rows: list[dict[str, Any]],
    genome_build: str,
    ancestry: str,
    sample_type: str,
) -> Path:
    """Write *rows* beside the sample and index them with a small Dagster event.

    Results in a format no longer shown are set aside first, never overwritten: a compute after such a change
    starts from an empty list, and its first checkpoint would replace hours of scores.
    """
    _set_unreadable_rows_aside(instance, parquet_path)
    rows = [*rows, *_outdated_rows_kept(Path(parquet_path).parent / PRS_CHECKPOINT_FILENAME, rows)]
    final_path = _write_prs_checkpoint_file(Path(parquet_path).parent, rows)
    pgs_ids = [r.get("pgs_id", "") for r in rows]
    instance.report_runless_asset_event(
        AssetMaterialization(
            asset_key=PRS_RESULTS_ASSET_KEY,
            partition=_prs_partition_key(parquet_path),
            metadata={
                "path": MetadataValue.path(str(final_path)),
                "pgs_ids": MetadataValue.text(json.dumps(pgs_ids)),
                "genome_build": MetadataValue.text(genome_build),
                "ancestry": MetadataValue.text(ancestry),
                "sample_type": MetadataValue.text(sample_type),
                "row_count": MetadataValue.int(len(rows)),
                "format_version": MetadataValue.text(PRS_ROW_FORMAT),
                "libraries": MetadataValue.text("prs-ui={};just-prs={}".format(*installed_prs_libraries())),
            },
        )
    )
    return final_path


def _metadata_text(metadata: dict[str, Any], key: str) -> str:
    entry = metadata.get(key)
    return str(entry.value) if entry is not None and hasattr(entry, "value") else ""


def _newest_checkpoint(instance: DagsterInstance, partition_key: str) -> AssetMaterialization | None:
    result = instance.fetch_materializations(
        records_filter=AssetRecordsFilter(
            asset_key=AssetKey(PRS_RESULTS_ASSET_KEY),
            asset_partitions=[partition_key],
        ),
        limit=1,
    )
    return result.records[0].asset_materialization if result.records else None


def _set_unreadable_rows_aside(instance: DagsterInstance, parquet_path: str) -> None:
    current = Path(parquet_path).parent / PRS_CHECKPOINT_FILENAME
    if not current.is_file():
        return
    newest = _newest_checkpoint(instance, _prs_partition_key(parquet_path))
    tag = _metadata_text(newest.metadata, "format_version") if newest and newest.metadata else ""
    if not tag or tag in READABLE_FORMATS:
        return
    name = re.sub(r"[^A-Za-z0-9.=-]+", "_", tag)
    os.replace(current, current.with_name(f"{current.stem}.{name}{current.suffix}"))


def restore_prs_checkpoint(instance: DagsterInstance, partition_key: str) -> PrsCheckpoint:
    """Read the newest checkpoint for *partition_key*.

    An event without a ``path`` (written before issue #35) or a missing or unreadable
    file counts as no checkpoint, so the caller recomputes.
    """
    mat = _newest_checkpoint(instance, partition_key)
    if not mat or not mat.metadata:
        return PrsCheckpoint(status="absent")
    if _metadata_text(mat.metadata, "format_version") not in READABLE_FORMATS:
        return PrsCheckpoint(status="stale")
    path_text = _metadata_text(mat.metadata, "path")
    if not path_text:
        return PrsCheckpoint(status="absent")
    rows = _read_prs_checkpoint_file(Path(path_text))
    if rows is None:
        return PrsCheckpoint(status="absent")
    own = [row for row in rows if not str(row.get("sample") or "")]
    outdated = [str(row["pgs_id"]) for row in own if is_outdated_score(row)]
    rows = readable_rows(own)
    count_text = _metadata_text(mat.metadata, "row_count")
    return PrsCheckpoint(
        status="restored",
        rows=rows,
        sample_type=_metadata_text(mat.metadata, "sample_type"),
        row_count=(int(count_text) if count_text else len(own)) - len(outdated),
        outdated=outdated,
    )




def checkpoint_in_worker(
    parquet_path: str,
    rows: list[dict[str, Any]],
    genome_build: str,
    ancestry: str,
    sample_type: str,
) -> str:
    """`checkpoint_prs_results` on this process's instance; run through `webui.compute.pool`."""
    return str(checkpoint_prs_results(get_dagster_instance(), parquet_path, rows, genome_build, ancestry, sample_type))


def restore_in_worker(partition_key: str) -> PrsCheckpoint:
    """`restore_prs_checkpoint` on this process's instance; run through `webui.compute.pool`."""
    return restore_prs_checkpoint(get_dagster_instance(), partition_key)
