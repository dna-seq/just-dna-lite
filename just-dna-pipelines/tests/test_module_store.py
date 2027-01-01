"""Default modules from the module store (RM21): what gets installed, what is left alone, and the retired source.

The registry is faked at the client boundary (a tarball written on request), so the real unpacking, the install
folder naming and the ledger of declined defaults are exercised.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import httpx
import polars as pl
import pytest

from just_dna_pipelines import module_config, module_store
from just_dna_pipelines.annotation import hf_modules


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
                      "declined": ["just-dna-seq/lipidmetabolism"], "failed": [], "behind": []}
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


# --- An install cut short (just-dna-registry's report, 2027-01-01) ---------------------------------------------------

KEY = "just_dna_seq__coronary"
WEIGHTS = {"1.0.0": b"PAR1" + b"old" * 3000 + b"PAR1", "2.0.0": b"PAR1" + os.urandom(20_000) + b"PAR1"}


def _archive(version: str, leave_out: bool = False) -> bytes:
    """A module archive as the store serves it: its manifest first, listing each file with its size."""
    manifest = {"identity": {"version": version},
                "artifact": {"files": [{"name": "weights.parquet", "size": len(WEIGHTS[version])}]}}
    files = [("manifest.json", json.dumps(manifest).encode())] + ([] if leave_out else [("weights.parquet", WEIGHTS[version])])
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for fname, data in files:
            info = tarfile.TarInfo(fname)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _flipped(data: bytes) -> bytes:
    middle = len(data) // 2
    return data[:middle] + bytes([data[middle] ^ 0xFF]) + data[middle + 1:]


def _serve(monkeypatch, content) -> None:
    def get_tarball(self, namespace, name, version, dest: Path):
        if isinstance(content, Exception):
            raise content
        dest.write_bytes(content)
        return dest
    monkeypatch.setattr(_FakeClient, "get_tarball", get_tarball)


def _install(monkeypatch, modules_dir: Path, version: str, content=None) -> module_store.Installed:
    _serve(monkeypatch, _archive(version) if content is None else content)
    return module_store.install_registry_module("just-dna-seq", "coronary", version, "https://store", modules_dir=modules_dir)


def _files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.exists() else {}


def _fail_unpacking(monkeypatch) -> None:
    def extractall(self, path, **_):
        (Path(path) / "manifest.json").write_text("{}", encoding="utf-8")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(module_store.tarfile.TarFile, "extractall", extractall)


@pytest.mark.parametrize("before", [True, False], ids=["an-update", "a-first-install"])
@pytest.mark.parametrize(("fault", "said", "here"), [
    ("cut", "incomplete or damaged", False), ("flipped", "incomplete or damaged", False),
    ("not-an-archive", "incomplete or damaged", False), ("a-file-left-out", "incomplete or damaged", False),
    ("client-says-damaged", "incomplete or damaged", False), ("disk-full-unpacking", "not enough free space", True),
    ("disk-full-downloading", "not enough free space", True), ("files-in-use", "could not be written", True),
])
def test_an_install_cut_short_changes_nothing_and_says_so(store, monkeypatch, before, fault, said, here) -> None:
    """The old folder was deleted before the new archive was unpacked: one cut at two thirds left the new manifest
    beside a third of a table, and the working module was gone."""
    modules_dir, registered = store
    if before:
        _install(monkeypatch, modules_dir, "1.0.0")
    was, registered_before = _files(modules_dir / KEY), list(registered)
    whole = _archive("2.0.0")
    content = {"cut": whole[: len(whole) * 2 // 3], "flipped": _flipped(whole), "not-an-archive": b"<html>busy</html>",
               "a-file-left-out": _archive("2.0.0", leave_out=True),
               "client-says-damaged": module_store.IntegrityError("archive digest differs"),
               "disk-full-downloading": OSError(28, "No space left on device")}.get(fault, whole)
    with monkeypatch.context() as broken:
        if fault == "disk-full-unpacking":
            _fail_unpacking(broken)
        if fault == "files-in-use":
            rename = Path.rename

            def refuse_the_new_one(self, target):
                if self.name == "new":
                    raise PermissionError(13, "Permission denied")
                return rename(self, target)
            broken.setattr(Path, "rename", refuse_the_new_one)
        with pytest.raises(module_store.InstallCutShort, match=said) as caught:
            _install(broken, modules_dir, "2.0.0", content)
    assert caught.value.on_this_computer is here
    assert ("still installed" if before else "Nothing was installed") in str(caught.value)
    assert _files(modules_dir / KEY) == was and (modules_dir / KEY).exists() is before
    assert registered == registered_before and not (modules_dir / module_store.STAGING).exists()
    assert _install(monkeypatch, modules_dir, "2.0.0").version == "2.0.0"      # and the next try goes through
    assert _files(modules_dir / KEY)["weights.parquet"] == WEIGHTS["2.0.0"]


def test_a_store_out_of_reach_keeps_its_own_error_so_it_is_still_tried_again(store, monkeypatch) -> None:
    with pytest.raises(ConnectionError) as caught:
        _install(monkeypatch, store[0], "2.0.0", ConnectionError("connection reset"))
    assert module_store.store_is_away(caught.value)


@pytest.mark.parametrize("damage", ["cut-table", "missing-table", "cut-manifest"])
def test_a_default_an_older_app_left_in_pieces_is_missed_and_installed_again_at_the_next_start(
        store, monkeypatch, damage) -> None:
    modules_dir, _ = store
    monkeypatch.setattr(module_config.MODULES_CONFIG, "default_modules", ["just-dna-seq/coronary@2.0.0"])
    _install(monkeypatch, modules_dir, "2.0.0")
    assert module_store.missing_defaults(modules_dir) == []
    table, manifest = modules_dir / KEY / "weights.parquet", modules_dir / KEY / "manifest.json"
    if damage == "missing-table":
        table.unlink()
    else:
        cut = table if damage == "cut-table" else manifest
        cut.write_bytes(cut.read_bytes()[: cut.stat().st_size // 3])
    assert module_store.missing_defaults(modules_dir) == [("just-dna-seq", "coronary", "2.0.0")]
    report = module_store.install_default_modules(url="https://store", modules_dir=modules_dir)
    assert report["installed"] == ["just-dna-seq/coronary@2.0.0"] and report["present"] == []
    assert table.read_bytes() == WEIGHTS["2.0.0"] and module_store.missing_defaults(modules_dir) == []


def test_a_module_moved_aside_when_the_app_was_killed_comes_back_at_the_next_start(store, monkeypatch) -> None:
    """Killed between the two renames: the old module waits beside the new one, and nothing is in its place."""
    modules_dir, _ = store
    _install(monkeypatch, modules_dir, "1.0.0")
    was = _files(modules_dir / KEY)
    aside = modules_dir / module_store.STAGING / KEY
    (aside / "new").mkdir(parents=True)
    (modules_dir / KEY).rename(aside / "old")
    report = module_store.install_default_modules(["just-dna-seq/coronary"], url="https://store", modules_dir=modules_dir)
    assert report["present"] == ["just-dna-seq/coronary"] and _files(modules_dir / KEY) == was
    assert not (modules_dir / module_store.STAGING).exists()


def test_what_is_being_unpacked_is_never_listed_as_a_module(tmp_path) -> None:
    for folder in (tmp_path / module_store.STAGING / KEY / "new", tmp_path / "whole"):
        folder.mkdir(parents=True)
        pl.DataFrame({"rsid": ["rs1"], "genotype": ["A/A"]}).write_parquet(folder / "weights.parquet")
    found = hf_modules.discover_modules_from_source(module_config.Source(url=str(tmp_path), kind="collection"))
    assert set(found) == {"whole"}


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


REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("report", "said", "warns"), [
    ({"installed": ["a"] * 12, "present": [], "declined": [], "failed": ["b"] * 7}, "12 of 19", True),
    ({"installed": ["a"] * 7, "present": ["b"] * 12, "declined": [], "failed": []}, "19 of 19", False),
    ({"installed": [], "present": ["b"] * 18, "declined": ["c"], "failed": []}, "18 of 18", False),
    (None, "did not say", True),
], ids=["store-away", "repaired", "one-removed", "no-line"])
@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="the Mac trial is a bash script")
def test_the_installer_trial_reports_how_many_defaults_a_start_has(report, said, warns, tmp_path: Path) -> None:
    """Issue 66: 7 of 19 defaults were missing in a trial that passed. The script's own function reads the app's line."""
    line = module_store.count_line(report) if report else "Starting"
    (tmp_path / "start-1.log").write_text(f"some output\n{line}\nmore output\n", encoding="utf-8")
    script = (REPO / "macos" / "try_installer.sh").read_text(encoding="utf-8")
    function = re.search(r"^report_modules\(\) \{.*?^\}", script, re.S | re.M).group(0)
    summary = tmp_path / "summary.md"
    ran = subprocess.run(["bash", "-c", f"set -euo pipefail\n{function}\nreport_modules 1"], capture_output=True, text=True,
                         check=True, env={"PATH": os.environ["PATH"], "LOGS": str(tmp_path), "GITHUB_ACTIONS": "true",
                                          "GITHUB_STEP_SUMMARY": str(summary)})
    assert said in ran.stdout and said in summary.read_text(encoding="utf-8")
    assert ("::warning::" in ran.stdout) is warns
    pattern = re.search(r"-Pattern '([^']+)'", (REPO / "windows" / "try-installer.ps1").read_text(encoding="utf-8")).group(1)
    assert bool(re.search(pattern, line)) is (report is not None)    # the Windows trial reads the same line
