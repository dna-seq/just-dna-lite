"""Stored PRS rows recomputed on a new library: what changed is said, and a moved result is never saved."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from dagster import DagsterInstance
from typer.testing import CliRunner
import typer

from webui import prs_review
from webui.prs_checkpoint import checkpoint_prs_results, restore_prs_checkpoint

OVER = 1.0000000000000002


def _row(pgs_id: str, coverage: float | None, label: str, **more: Any) -> dict[str, Any]:
    return {"pgs_id": pgs_id, "score": 0.5, "percentile": "62.0", "weight_mass_coverage": coverage,
            "quality_label": label, "selected_ancestry": "EUR", "computed_at": "2026-12-15 22:04:39", **more}


STORED = [
    _row("PGS000033", OVER, "Very Low"),
    _row("PGS000001", 1.0, "Moderate"),
    _row("PGS000002", None, "Low"),
    _row("PGS000871", OVER, "Very Low"),
]


@pytest.fixture
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[DagsterInstance]:
    with DagsterInstance.ephemeral() as inst:
        monkeypatch.setattr(prs_review, "get_dagster_instance", lambda: inst)
        yield inst


@pytest.fixture
def sample(tmp_path: Path, instance: DagsterInstance) -> Path:
    folder = tmp_path / "public" / "sampleA"
    folder.mkdir(parents=True)
    parquet = folder / "user_vcf_normalized.parquet"
    parquet.write_bytes(b"not read here: the compute is replaced")
    checkpoint_prs_results(instance, str(parquet), STORED, "GRCh38", "EUR", "wgs")
    return folder


def _invoke(sample: Path, *options: str) -> Any:
    app = typer.Typer()
    app.command()(prs_review.main)
    return CliRunner().invoke(app, [str(sample), *options])


def _recompute_as(monkeypatch: pytest.MonkeyPatch, **changes: Any) -> list[str]:
    """Replace the scoring: each asked row comes back with full coverage, a right label, and *changes*."""
    asked: list[str] = []

    def fake(_parquet: Path, rows: list[dict], _build: str, _sample_type: str) -> dict[str, dict]:
        asked.extend(row["pgs_id"] for row in rows)
        return {
            row["pgs_id"]: {k: v for k, v in row.items() if k != "computed_at"}
            | {"weight_mass_coverage": 1.0, "quality_label": "Moderate"} | changes
            for row in rows
        }

    monkeypatch.setattr(prs_review, "_recompute", fake)
    return asked


def _restored(instance: DagsterInstance) -> list[dict[str, Any]]:
    found = restore_prs_checkpoint(instance, "public/sampleA")
    assert found.status == "restored" and found.sample_type == "wgs"
    return found.rows


def test_the_repair_replaces_only_the_over_covered_rows(monkeypatch, instance, sample) -> None:
    asked = _recompute_as(monkeypatch)
    result = _invoke(sample, "--over-covered", "--write")
    assert result.exit_code == 0, result.output
    assert asked == ["PGS000033", "PGS000871"]

    rows = _restored(instance)
    assert [row["pgs_id"] for row in rows] == [row["pgs_id"] for row in STORED]
    assert [row["quality_label"] for row in rows] == ["Moderate", "Moderate", "Low", "Moderate"]
    assert {row["computed_at"] for row in rows} == {STORED[0]["computed_at"]}
    assert rows[1:3] == STORED[1:3]
    assert _invoke(sample, "--over-covered").output.startswith("prs-ui") and not asked[2:], "nothing is left to repair"


@pytest.mark.parametrize("moved", [{"percentile": "63.0"}, {"score": 0.6}])
def test_a_moved_result_is_said_and_not_saved(monkeypatch, instance, sample, moved) -> None:
    _recompute_as(monkeypatch, **moved)
    result = _invoke(sample, "--over-covered", "--write")
    assert result.exit_code == 1
    assert "nothing saved" in result.output and "PGS000033" in result.output
    assert _restored(instance) == STORED


def test_the_outdated_repair_saves_moved_results_of_those_scores_alone(monkeypatch, instance, sample) -> None:
    rows = [_row("PGS000319", 1.0, "Moderate"), _row("PGS000001", 1.0, "Moderate"),
            _row("PGS000318", 1.0, "Moderate", just_prs="0.12.8")]
    checkpoint_prs_results(instance, str(sample / "user_vcf_normalized.parquet"), rows, "GRCh38", "EUR", "wgs")
    asked = _recompute_as(monkeypatch, percentile="81.3")
    monkeypatch.setattr(prs_review, "installed_prs_libraries", lambda: ("0.5.6", "0.12.8"))
    result = _invoke(sample, "--outdated", "--write")
    assert result.exit_code == 0, result.output
    assert asked == ["PGS000319"] and "62.0" in result.output and "81.3" in result.output
    shown = _restored(instance)
    assert [(r["pgs_id"], r["percentile"]) for r in shown] == [
        ("PGS000319", "81.3"), ("PGS000001", "62.0"), ("PGS000318", "62.0")]


def test_without_write_nothing_is_saved(monkeypatch, instance, sample) -> None:
    asked = _recompute_as(monkeypatch)
    result = _invoke(sample)
    assert result.exit_code == 0 and asked == [row["pgs_id"] for row in STORED]
    assert "quality_label 3" in result.output
    assert _restored(instance) == STORED


def test_rows_added_while_it_ran_are_kept(monkeypatch, instance, sample) -> None:
    _recompute_as(monkeypatch)
    replaced = prs_review._recompute

    def slow(parquet: Path, rows: list[dict], build: str, sample_type: str) -> dict[str, dict]:
        added = [*STORED, _row("PGS009999", 1.0, "High")]
        checkpoint_prs_results(instance, str(parquet), added, "GRCh38", "EUR", "wgs")
        return replaced(parquet, rows, build, sample_type)

    monkeypatch.setattr(prs_review, "_recompute", slow)
    assert _invoke(sample, "--over-covered", "--write").exit_code == 0
    assert [row["pgs_id"] for row in _restored(instance)] == [*(row["pgs_id"] for row in STORED), "PGS009999"]


def test_a_field_only_one_side_has_is_a_change_and_rounding_is_not() -> None:
    stored = {"pgs_id": "P", "score": 0.1 + 0.2, "old": 1, "computed_at": "then"}
    now = {"pgs_id": "P", "score": 0.3, "new": None, "_low_match": False}
    assert prs_review.changed_fields(stored, now) == {"old": (1, "<absent>"), "new": ("<absent>", None)}


def test_a_sample_without_saved_rows_is_refused(tmp_path: Path, instance) -> None:
    assert _invoke(tmp_path, "--write").exit_code == 2
