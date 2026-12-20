"""Default modules from the module store (RM21): what gets installed, what is left alone, and the retired source.

The registry is faked at the client boundary (a tarball written on request), so the real unpacking, the install
folder naming and the ledger of declined defaults are exercised.
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pytest

from just_dna_pipelines import module_config, module_store


class _FakeClient:
    calls: list[tuple] = []
    latest = {"coronary": "2.4.2", "lipidmetabolism": "3.0.6"}
    offline = False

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
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for fname, data in (("manifest.json", json.dumps({"name": name, "version": version}).encode()),
                                ("weights.parquet", b"PAR1")):
                info = tarfile.TarInfo(fname)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        dest.write_bytes(buf.getvalue())
        return dest


@pytest.fixture()
def store(monkeypatch, tmp_path):
    _FakeClient.calls = []
    _FakeClient.offline = False
    monkeypatch.setattr(module_store, "RegistryClient", _FakeClient)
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
