"""The PRS checkpoint keeps its rows beside the sample, not in the Dagster event log (#35)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from dagster import (
    AssetKey,
    AssetMaterialization,
    AssetRecordsFilter,
    DagsterInstance,
    MetadataValue,
)
from dagster._serdes import serialize_value
from webui.prs_checkpoint import (
    PRS_CHECKPOINT_FILENAME,
    PRS_RESULTS_ASSET_KEY,
    _prs_partition_key,
    checkpoint_prs_results,
    restore_prs_checkpoint,
)

from webui import prs_checkpoint


def _rows(padding: int = 0) -> list[dict[str, Any]]:
    """Rows shaped like prs-ui's: a dict keyed by data, a list of dicts, nulls, unicode."""
    return [
        {
            "pgs_id": "PGS000001",
            "score": 1.25,
            "variants_matched": 120,
            "reference_panel": None,
            "risk_estimate_methods": ["AUROC model", "h² EUR (pan_ukbb)"],
            "risk_estimates_by_method": {"AUROC model": "0.7%", "h² EUR (pan_ukbb)": "0.9% (h²=0.080)"},
            "heritability_metrics": [{"population": "European", "h2": "0.080"}],
            "summary": "x" * padding,
        },
        {
            "pgs_id": "PGS000002",
            "score": -0.5,
            "variants_matched": 7,
            "reference_panel": "1000G",
            "risk_estimate_methods": ["OR per SD"],
            "risk_estimates_by_method": {"OR per SD": "1.2x"},
            "heritability_metrics": [],
            "summary": "y" * padding,
        },
    ]


@pytest.fixture
def instance() -> Iterator[DagsterInstance]:
    with DagsterInstance.ephemeral() as inst:
        yield inst


@pytest.fixture
def parquet_path(tmp_path: Path) -> str:
    sample_dir = tmp_path / "users" / "public" / "sampleA"
    sample_dir.mkdir(parents=True)
    return str(sample_dir / "user_vcf_normalized.parquet")


def _checkpoint(instance: DagsterInstance, parquet_path: str, rows: list[dict[str, Any]]) -> Path:
    return checkpoint_prs_results(
        instance, parquet_path, rows, genome_build="GRCh38", ancestry="EUR", sample_type="wgs"
    )


def _latest_event_bytes(instance: DagsterInstance, partition_key: str) -> int:
    records = instance.fetch_materializations(
        records_filter=AssetRecordsFilter(
            asset_key=AssetKey(PRS_RESULTS_ASSET_KEY), asset_partitions=[partition_key]
        ),
        limit=1,
    ).records
    return len(serialize_value(records[0].asset_materialization))


def test_round_trip_returns_the_same_rows(instance: DagsterInstance, parquet_path: str) -> None:
    rows = _rows()
    comparison_row = {**rows[0], "sample": "peer (peer.vcf)"}
    written = _checkpoint(instance, parquet_path, [*rows, comparison_row])

    assert written == Path(parquet_path).parent / PRS_CHECKPOINT_FILENAME
    restored = restore_prs_checkpoint(instance, _prs_partition_key(parquet_path))

    assert restored.status == "restored"
    assert restored.rows == rows
    assert restored.sample_type == "wgs"
    assert restored.row_count == 3


def test_a_saved_risk_from_a_studys_case_share_is_not_restored(instance: DagsterInstance, parquet_path: str) -> None:
    """GitHub issue 56: the scores table shows a stored row's fields as they are, so the figure goes on reading."""
    row = {**_rows()[0], "absolute_risk": "39.1% (pop. avg: 9.9%)", "absolute_risk_percent": 39.1,
           "absolute_risk_detail": "Best estimate: 39.1% | Prevalence source: gwas_catalog_cohort"}
    checkpoint_prs_results(instance, parquet_path, [row], "GRCh38", "EUR", "whole_genome")
    restored = restore_prs_checkpoint(instance, _prs_partition_key(parquet_path)).rows[0]
    assert restored["absolute_risk_percent"] is None and "39.1" not in json.dumps(restored)
    assert (restored["pgs_id"], restored["score"]) == (row["pgs_id"], row["score"])


def test_a_score_an_older_library_got_wrong_is_set_aside_and_its_neighbours_stay(
        instance: DagsterInstance, parquet_path: str) -> None:
    """just-prs 0.12.8 scores dominant and recessive rows as such; a result saved before is another number."""
    old, neighbour = {**_rows()[0], "pgs_id": "PGS000319"}, _rows()[1]
    path = _checkpoint(instance, parquet_path, [old, neighbour])
    key = _prs_partition_key(parquet_path)
    restored = restore_prs_checkpoint(instance, key)
    assert (restored.rows, restored.outdated, restored.row_count) == ([neighbour], ["PGS000319"], 1)

    # Another score computed meanwhile neither drops the old row nor the notice.
    other = {**_rows()[0], "just_prs": "0.12.8"}
    _checkpoint(instance, parquet_path, [neighbour, other])
    restored = restore_prs_checkpoint(instance, key)
    assert (restored.rows, restored.outdated) == ([neighbour, other], ["PGS000319"])
    assert old in json.loads(path.read_text(encoding="utf-8"))

    # Computed again, it is shown and the old row is gone.
    now = {**old, "score": 2.0, "just_prs": "0.12.8"}
    _checkpoint(instance, parquet_path, [neighbour, other, now])
    restored = restore_prs_checkpoint(instance, key)
    assert (restored.rows, restored.outdated) == ([neighbour, other, now], [])


def test_the_event_does_not_grow_with_the_rows(instance: DagsterInstance, parquet_path: str) -> None:
    partition_key = _prs_partition_key(parquet_path)
    _checkpoint(instance, parquet_path, _rows(padding=10))
    small = _latest_event_bytes(instance, partition_key)
    _checkpoint(instance, parquet_path, _rows(padding=200_000))
    large = _latest_event_bytes(instance, partition_key)

    assert large == small
    assert small < 4_000

    # Control: the pre-#35 shape, rows in the metadata, does grow, so the measure can see it.
    instance.report_runless_asset_event(
        AssetMaterialization(
            asset_key=PRS_RESULTS_ASSET_KEY,
            partition=partition_key,
            metadata={"results": MetadataValue.json({"rows": _rows(padding=200_000)})},
        )
    )
    assert _latest_event_bytes(instance, partition_key) > 400_000


def test_rewrite_replaces_the_file_and_leaves_no_temp(instance: DagsterInstance, parquet_path: str) -> None:
    _checkpoint(instance, parquet_path, _rows())
    path = _checkpoint(instance, parquet_path, _rows()[:1])

    assert json.loads(path.read_text(encoding="utf-8")) == _rows()[:1]
    assert sorted(p.name for p in path.parent.iterdir()) == [PRS_CHECKPOINT_FILENAME]


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda p: p.unlink(), id="missing"),
        pytest.param(lambda p: p.write_text(p.read_text()[:40], encoding="utf-8"), id="truncated"),
        pytest.param(lambda p: p.write_text("", encoding="utf-8"), id="empty"),
        pytest.param(lambda p: p.write_text('{"rows": []}', encoding="utf-8"), id="not-a-list"),
    ],
)
def test_a_damaged_file_means_recompute(instance: DagsterInstance, parquet_path: str, damage: Any) -> None:
    damage(_checkpoint(instance, parquet_path, _rows()))

    restored = restore_prs_checkpoint(instance, _prs_partition_key(parquet_path))

    assert restored.status == "absent"
    assert restored.rows == []


def test_an_event_from_before_the_fix_is_not_read(instance: DagsterInstance, parquet_path: str) -> None:
    """Rows in a `results` blob are never restored: that branch would keep the bug reachable."""
    instance.report_runless_asset_event(
        AssetMaterialization(
            asset_key=PRS_RESULTS_ASSET_KEY,
            partition=_prs_partition_key(parquet_path),
            metadata={
                "results": MetadataValue.json({"rows": _rows()}),
                "format_version": MetadataValue.text(prs_checkpoint.PRS_ROW_FORMAT),
            },
        )
    )

    assert restore_prs_checkpoint(instance, _prs_partition_key(parquet_path)).status == "absent"


def test_no_event_means_absent(instance: DagsterInstance) -> None:
    assert restore_prs_checkpoint(instance, "public/nobody").status == "absent"


def _tagged(instance: DagsterInstance, parquet_path: str, monkeypatch: pytest.MonkeyPatch, tag: str) -> Path:
    with monkeypatch.context() as patched:
        patched.setattr(prs_checkpoint, "PRS_ROW_FORMAT", tag)
        return _checkpoint(instance, parquet_path, _rows())


def test_a_library_bump_keeps_the_saved_results(
    instance: DagsterInstance, parquet_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An upgrade hid 354 valid scores on the live demo an hour before it was shown (2026-12-16)."""
    _checkpoint(instance, parquet_path, _rows())
    monkeypatch.setattr(prs_checkpoint.importlib.metadata, "version", lambda _name: "99.0.0")

    restored = restore_prs_checkpoint(instance, _prs_partition_key(parquet_path))

    assert (restored.status, restored.rows) == ("restored", _rows())


@pytest.mark.parametrize("tag", sorted(prs_checkpoint.READABLE_FORMATS))
def test_every_readable_format_is_restored(
    instance: DagsterInstance, parquet_path: str, monkeypatch: pytest.MonkeyPatch, tag: str
) -> None:
    _tagged(instance, parquet_path, monkeypatch, tag)
    assert restore_prs_checkpoint(instance, _prs_partition_key(parquet_path)).rows == _rows()


def test_an_unreadable_format_is_stale_and_the_next_compute_sets_it_aside(
    instance: DagsterInstance, parquet_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = _tagged(instance, parquet_path, monkeypatch, "row-format=0")
    restored = restore_prs_checkpoint(instance, _prs_partition_key(parquet_path))
    assert (restored.status, restored.rows) == ("stale", [])

    fresh = _rows()[:1]
    _checkpoint(instance, parquet_path, fresh)
    _checkpoint(instance, parquet_path, fresh)

    assert json.loads((file.parent / "prs_results.row-format=0.json").read_text()) == _rows()
    assert restore_prs_checkpoint(instance, _prs_partition_key(parquet_path)).rows == fresh


def test_the_installed_prs_libraries_were_compared_with_the_stored_rows() -> None:
    """Fails on a prs-ui or just-prs bump, on purpose. Recompute some stored scores on the new versions: if every
    field, score and percentile agrees, add the pair to ``REVIEWED_LIBRARIES``; if not, raise ``PRS_ROW_FORMAT``."""
    assert prs_checkpoint.installed_prs_libraries() in prs_checkpoint.REVIEWED_LIBRARIES


def test_partition_key_is_user_and_sample() -> None:
    assert _prs_partition_key("/data/output/users/public/sampleA/user_vcf_normalized.parquet") == "public/sampleA"
