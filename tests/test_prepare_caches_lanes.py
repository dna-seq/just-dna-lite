"""`pipelines prepare-caches` leaves out the enricher's optional lanes (format 0.14 row 17).

The enricher registered `gtex_eqtl` (about 900 MB, RM555) and `gwas_catalog` (RM607) in 0.14; a bare
`prepare-caches` takes every lane it registers, so every deploy downloaded both. Nothing is downloaded here: the
enricher's `prepare_caches` and our mask fetch are replaced by recorders.
"""

from pathlib import Path

import pytest
from just_dna_enricher.caches import CACHE_LANES
from typer.testing import CliRunner

from just_dna_lite import cli


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[list[str] | None]:
    calls: list[list[str] | None] = []

    def record(lanes, declared_use="unstated"):
        calls.append(None if lanes is None else [lane.name for lane in lanes])
        return []

    monkeypatch.setattr(cli, "prepare_caches", record)
    monkeypatch.setattr(cli, "ensure_hard_regions", lambda: Path("mask.bed"))
    return calls


def test_a_bare_prepare_caches_takes_every_lane_but_the_optional_ones(asked: list) -> None:
    result = CliRunner().invoke(cli.app, ["prepare-caches"])
    assert result.exit_code == 0, result.output
    registered = {lane.name for lane in CACHE_LANES}
    assert set(cli.LEFT_OUT_LANES) <= registered, "a lane named here is no longer the enricher's"
    assert asked == [[lane.name for lane in CACHE_LANES if lane.name not in cli.LEFT_OUT_LANES]]
    for name in cli.LEFT_OUT_LANES:
        assert name in result.output


@pytest.mark.parametrize("name", ["gtex_eqtl", "gwas_catalog"])
def test_a_lane_left_out_is_still_taken_when_named(asked: list, name: str) -> None:
    result = CliRunner().invoke(cli.app, ["prepare-caches", "--lane", name])
    assert result.exit_code == 0, result.output
    assert asked == [[name]]
    assert "Left out" not in result.output
