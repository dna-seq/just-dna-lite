"""Default modules from the module store (RM21): what gets installed, what is left alone, and the retired source.

The registry is faked at the client boundary (a tarball written on request), so the real unpacking, the install
folder naming and the ledger of declined defaults are exercised.
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import httpx
import pytest

from just_dna_pipelines import module_config, module_store


class _FakeClient:
    calls: list[tuple] = []
    latest = {"coronary": "2.4.2", "lipidmetabolism": "3.0.6"}
    offline = False
    outages: list[Exception] = []          # raised one per download, in order, before the store answers again

    def __init__(self, url, token=None):
        self.url = url

    def __enter__(self):
        if _FakeClient.offline:
            raise ConnectionError("network unreachable")
        return self

    def __exit__(self, *exc):
        return False

    def assert_compatible(self):
        return None

    def get_module(self, namespace, name):
        return {"latest_version": _FakeClient.latest.get(name)}

    def get_tarball(self, namespace, name, version, dest: Path):
        _FakeClient.calls.append((namespace, name, version))
        if _FakeClient.outages:
            raise _FakeClient.outages.pop(0)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for fname, data in (("manifest.json", json.dumps({"name": name, "version": version}).encode()),
                                ("weights.parquet", b"PAR1")):
                info = tarfile.TarInfo(fname)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        dest.write_bytes(buf.getvalue())
        return dest


_PAUSES: list[float] = []


@pytest.fixture()
def store(monkeypatch, tmp_path):
    _FakeClient.calls = []
    _FakeClient.offline = False
    _FakeClient.outages = []
    monkeypatch.setattr(module_store, "RegistryClient", _FakeClient)
    monkeypatch.setattr(module_store.time, "sleep", lambda seconds: _PAUSES.append(seconds))
    _PAUSES.clear()
    registered: list[Path] = []
    monkeypatch.setattr(module_store, "register_downloaded_module", lambda d: registered.append(d) or d.name)
    return tmp_path / "registered", registered


def test_a_missing_default_is_installed_at_its_latest_version_under_its_namespaced_key(store) -> None:
    modules_dir, registered = store
    report = module_store.install_default_modules(["just-dna-seq/coronary", "just-dna-seq/lipidmetabolism@3.0.5"],
                                                  url="https://store", modules_dir=modules_dir)
    assert report["installed"] == ["just-dna-seq/coronary@2.4.2", "just-dna-seq/lipidmetabolism@3.0.5"]
    assert _FakeClient.calls == [("just-dna-seq", "coronary", "2.4.2"), ("just-dna-seq", "lipidmetabolism", "3.0.5")]
    assert (modules_dir / "just_dna_seq__coronary" / "manifest.json").exists()
    assert [p.name for p in registered] == ["just_dna_seq__coronary", "just_dna_seq__lipidmetabolism"]


def test_an_installed_default_is_never_replaced_and_a_declined_one_never_returns(store) -> None:
    modules_dir, _ = store
    module_store.install_default_modules(["just-dna-seq/coronary"], url="https://store", modules_dir=modules_dir)
    _FakeClient.calls = []
    module_store.decline_default("just-dna-seq", "lipidmetabolism", modules_dir)
    report = module_store.install_default_modules(["just-dna-seq/coronary", "just-dna-seq/lipidmetabolism"],
                                                  url="https://store", modules_dir=modules_dir)
    assert report == {"installed": [], "present": ["just-dna-seq/coronary"],
                      "declined": ["just-dna-seq/lipidmetabolism"], "failed": []}
    assert _FakeClient.calls == []                      # nothing fetched: no network when every default is settled


def test_offline_every_default_fails_with_its_reason_and_none_is_half_installed(store) -> None:
    modules_dir, _ = store
    _FakeClient.offline = True
    report = module_store.install_default_modules(["just-dna-seq/coronary"], url="https://store", modules_dir=modules_dir)
    assert report["installed"] == [] and report["failed"] == ["just-dna-seq/coronary: network unreachable"]
    assert not (modules_dir / "just_dna_seq__coronary").exists()


@pytest.mark.parametrize("fault", [
    module_store.RegistryError(502, "bad gateway"), module_store.RegistryError(503, "unavailable"),
    module_store.RegistryError(504, "gateway timeout"), httpx.ReadError("connection dropped"),
    ConnectionError("connection reset"),
])
def test_a_default_is_tried_again_when_the_store_is_briefly_away(store, fault) -> None:
    """Issue 66: the store restarted for a release during a first start, and 7 of 19 defaults failed with HTTP 502
    and stayed missing until the app was started again. Nothing was tried twice."""
    modules_dir, _ = store
    _FakeClient.outages = [fault, fault]
    report = module_store.install_default_modules(["just-dna-seq/coronary", "just-dna-seq/lipidmetabolism@3.0.5"],
                                                  url="https://store", modules_dir=modules_dir)
    assert report["failed"] == []
    assert report["installed"] == ["just-dna-seq/coronary@2.4.2", "just-dna-seq/lipidmetabolism@3.0.5"]
    assert [c[1] for c in _FakeClient.calls] == ["coronary"] * 3 + ["lipidmetabolism"]
    assert _PAUSES == list(module_store.RETRY_PAUSES_S[:2]) and _PAUSES == sorted(_PAUSES)   # a growing pause
    assert (modules_dir / "just_dna_seq__coronary" / "manifest.json").exists()


def test_a_refusal_that_waiting_cannot_change_is_not_tried_again(store) -> None:
    modules_dir, _ = store
    _FakeClient.outages = [module_store.RegistryError(404, "no such version"), module_store.RegistryError(403, "no")]
    report = module_store.install_default_modules(["just-dna-seq/coronary", "just-dna-seq/lipidmetabolism@3.0.5"],
                                                  url="https://store", modules_dir=modules_dir)
    assert report["installed"] == [] and len(report["failed"]) == 2
    assert [c[1] for c in _FakeClient.calls] == ["coronary", "lipidmetabolism"] and _PAUSES == []


def test_a_store_that_stays_away_costs_one_round_of_waiting_not_one_per_module(store) -> None:
    """Offline, or a long outage: the first module waits through every pause, the others are tried once each, so
    19 defaults do not hold the first start for 19 rounds. Each still fails with its own reason."""
    modules_dir, _ = store
    names = ["just-dna-seq/coronary@1.0.0", "just-dna-seq/lipidmetabolism@3.0.5", "just-dna-seq/skin@1.0.0"]
    _FakeClient.outages = [module_store.RegistryError(502, "bad gateway")] * 20
    report = module_store.install_default_modules(names, url="https://store", modules_dir=modules_dir)
    assert report["installed"] == [] and [f.split("@")[0].split(":")[0] for f in report["failed"]] == [
        "just-dna-seq/coronary", "just-dna-seq/lipidmetabolism", "just-dna-seq/skin"]
    assert all("502" in f or "bad gateway" in f for f in report["failed"])
    assert _PAUSES == list(module_store.RETRY_PAUSES_S)
    assert [c[1] for c in _FakeClient.calls] == ["coronary"] * (len(module_store.RETRY_PAUSES_S) + 1) + [
        "lipidmetabolism", "skin"]
    assert not any((modules_dir / module_store.local_key("just-dna-seq", n)).exists()
                   for n in ("coronary", "lipidmetabolism", "skin"))


def test_removing_an_installed_default_declines_it(store, monkeypatch) -> None:
    modules_dir, _ = store
    monkeypatch.setattr(module_config.MODULES_CONFIG, "default_modules", ["just-dna-seq/coronary"])
    assert module_store.decline_if_default("just_dna_seq__coronary", modules_dir) is True
    assert module_store.decline_if_default("my_own_module", modules_dir) is False
    report = module_store.install_default_modules(url="https://store", modules_dir=modules_dir)
    assert report["declined"] == ["just-dna-seq/coronary"]


@pytest.mark.parametrize("entry", ["coronary", "/coronary", "just-dna-seq/", ""])
def test_a_malformed_default_is_refused(entry) -> None:
    with pytest.raises(ValueError):
        module_store.parse_default(entry)


def test_the_legacy_huggingface_source_is_retired_wherever_it_is_listed() -> None:
    raw = {"sources": [{"url": "just-dna-seq/annotators", "kind": "collection"}, {"url": "data/output/modules"},
                       {"url": "hf://datasets/just-dna-seq/annotators/"}]}
    assert [s["url"] for s in module_config._drop_retired_sources(raw)["sources"]] == ["data/output/modules"]


def test_the_shipped_defaults_list_production_modules_and_no_huggingface_source() -> None:
    assert len(module_config.MODULES_CONFIG.default_modules) >= 19
    assert all(module_store.parse_default(e)[0] == "just-dna-seq" for e in module_config.MODULES_CONFIG.default_modules)
    assert not any(s.url.rstrip("/") in module_config.RETIRED_SOURCES for s in module_config.MODULES_CONFIG.sources)


def test_a_default_with_no_published_version_fails_with_that_reason(store) -> None:
    modules_dir, _ = store
    report = module_store.install_default_modules(["just-dna-seq/not_published"], url="https://store", modules_dir=modules_dir)
    assert report["failed"] == ["just-dna-seq/not_published: just-dna-seq/not_published has no published version"]
