"""The sample list goes out before Dagster is read.

`UploadState.on_load` awaited the Dagster snapshot before returning, so after a server start (pool
workers cold) the list reached the page about 6 s late. Meanwhile "Try a public genome" marked an
imported genome as not imported, and the first click on it started an import instead of showing the
sample. Now `on_load` lists the files and returns `load_dashboard_snapshot`, a background event that
reads Dagster off the state lock and applies what it finds.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from webui import state as webui_state
from webui.dagster_reads import DashboardSnapshot
from webui.state import UploadState

USER = "tester_ü"


class _Live:
    """An UploadState behind the ``async with self`` a background event gets from Reflex."""

    def __init__(self, state: UploadState) -> None:
        object.__setattr__(self, "state", state)

    async def __aenter__(self) -> "_Live":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    def __getattr__(self, name: str) -> object:
        return getattr(self.state, name)

    def __setattr__(self, name: str, value: object) -> None:
        setattr(self.state, name, value)


@pytest.fixture
def two_samples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    user_dir = tmp_path / USER
    user_dir.mkdir()
    names = ["alpha.vcf.gz", "beta.vcf"]
    for name in names:
        (user_dir / name).write_bytes(b"##fileformat=VCFv4.2\n")
    monkeypatch.setattr(webui_state, "get_user_input_dir", lambda: tmp_path)
    monkeypatch.setattr(webui_state, "_is_immutable_mode", lambda: False)
    monkeypatch.setattr(UploadState, "_get_safe_user_id", lambda self, _email: USER)

    async def auth(self: UploadState, _cls: type) -> Any:
        return SimpleNamespace(user_email="someone")

    monkeypatch.setattr(UploadState, "get_state", auth)
    return names


def test_the_list_is_out_before_dagster_is_read(two_samples: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    async def dagster_on_the_way(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("on_load waited for Dagster before the list went out")

    monkeypatch.setattr(webui_state, "run_in_compute", dagster_on_the_way)
    state = UploadState(_reflex_internal_init=True)

    events = asyncio.run(state.on_load())

    assert sorted(state.files) == sorted(two_samples)
    assert "load_dashboard_snapshot" in str(events)


def test_the_snapshot_applies_to_the_list_and_keeps_a_build_read_meanwhile(
    two_samples: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    alpha, beta = (f"{USER}/{name.removesuffix('.vcf.gz').removesuffix('.vcf')}" for name in two_samples)
    snapshot = DashboardSnapshot(
        annotated_partitions=[alpha],
        runs=[{"run_id": "r1", "filename": two_samples[0]}],
        parquet_builds={alpha: {"assembly_label": "GRCh38"}, beta: {"assembly_label": "GRCh38"}},
    )
    asked: list[list[str]] = []

    async def in_process(fn: Any, user: str, keys: list[str], **_kwargs: Any) -> DashboardSnapshot:
        asked.append(keys)
        return snapshot

    monkeypatch.setattr(webui_state, "run_in_compute", in_process)
    state = UploadState(_reflex_internal_init=True)
    asyncio.run(state.on_load())
    # The visitor clicked beta before the snapshot came; its own read found the file lifted from GRCh37.
    state.selected_file = two_samples[1]
    state.parquet_builds = {two_samples[1]: {"assembly_label": "GRCh38", "lifted_from": "GRCh37"}}

    asyncio.run(UploadState.event_handlers["load_dashboard_snapshot"].fn(_Live(state)))

    assert sorted(asked[0]) == sorted([alpha, beta])
    assert state.asset_statuses[alpha]["annotated"] == "completed"
    assert state.asset_statuses[beta]["annotated"] == "uploaded"
    assert state.runs == snapshot.runs
    assert state.parquet_builds == {
        two_samples[0]: {"assembly_label": "GRCh38"},
        two_samples[1]: {"assembly_label": "GRCh38", "lifted_from": "GRCh37"},
    }


def test_a_snapshot_for_another_user_is_dropped(two_samples: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    state = UploadState(_reflex_internal_init=True)
    asyncio.run(state.on_load())

    async def user_changed_meanwhile(fn: Any, user: str, keys: list[str], **_kwargs: Any) -> DashboardSnapshot:
        state.safe_user_id = "someone_else"
        return DashboardSnapshot(runs=[{"run_id": "theirs"}])

    monkeypatch.setattr(webui_state, "run_in_compute", user_changed_meanwhile)
    asyncio.run(UploadState.event_handlers["load_dashboard_snapshot"].fn(_Live(state)))

    assert state.runs == []
